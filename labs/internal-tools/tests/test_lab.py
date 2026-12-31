#!/usr/bin/env python3
"""End-to-end test for lab 24 (Internal tools), a two-stage chain. Standard library only;
needs Docker and `patch`.

    python3 labs/internal-tools/tests/test_lab.py

Builds both images, starts the lab the way the spawner does (project ctf-internal-tools-t9124 on
an internal team network ctf-team-9124 with the host address inhibited, plus the lab's own private
network), checks it, checks that the provisioning service and the Docker host are out of reach
except through the app, runs solve.py for both stages, checks every fix option of every fix on the
lab's private network, and removes everything it created.
"""
import json
import shutil
import subprocess
import sys
import time
from pathlib import Path

TESTS = Path(__file__).resolve().parent
LAB = TESTS.parent
sys.path.insert(0, str(LAB.parent / "_base"))

import labtest  # noqa: E402

FORBIDDEN_IN_IMAGE = {"lab.toml", "solve.py", "compose.yml", "tests"}
INHIBIT = "com.docker.network.bridge.inhibit_ipv4"
PROVISIONING_IMAGE = "ctf-lab-internal-tools-provisioning:latest"

_ENV_SCAN = r"""
import json, os, sys
needles = [n.encode() for n in sys.argv[1:]]
me = str(os.getpid())
found = []
for pid in os.listdir('/proc'):
    if not pid.isdigit() or pid == me:
        continue
    try:
        cmdline = open(f'/proc/{pid}/cmdline', 'rb').read()
        environ = open(f'/proc/{pid}/environ', 'rb').read()
    except OSError:
        continue
    if b'service.py' not in cmdline:
        continue
    found.append({'pid': int(pid),
                  'leaks': b'CTF_FLAGS' in environ or any(n in environ for n in needles)})
print(json.dumps(found))
"""


def host_ipv4_addresses():
    out = subprocess.run(["ip", "-4", "-o", "addr", "show"], capture_output=True, text=True).stdout
    addrs = [line.split()[3].split("/")[0] for line in out.splitlines()]
    return [a for a in addrs if not a.startswith("127.")]


def reach_from(container, targets):
    r = labtest.run(["docker", "exec", "-i", container, "python", "-", *targets],
                    input=(TESTS / "reach.py").read_text(), check=False)
    return json.loads(r.stdout) if r.returncode == 0 else {"error": r.stderr}


def main():
    t = labtest.Checker()
    lab = labtest.LabInstance(LAB, team_id=9124, port=20124,
                              flags={"stage1": labtest.random_flag(),
                                     "stage2": labtest.random_flag()})
    flag1, flag2 = lab.flags["stage1"], lab.flags["stage2"]
    private_net = f"{lab.project}_internal"

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stages = {s["key"]: s for s in meta["stages"]}
    t.check(meta["format"] == "chained" and set(stages) == {"stage1", "stage2"},
            "chained lab with stages stage1 and stage2", str(list(stages)))
    t.check(meta["lifetime_minutes"] == 30, "chain lifetime is 30 minutes")
    t.check(len(stages["stage1"].get("fixes", [])) == 2
            and not stages["stage2"].get("fixes"),
            "stage1 has two fixes (redirect following, open redirect), stage2 has none")

    t.section("images")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the app image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("tools/fetchers.py" in files and "manage.py" in files, "lab source is in the image")
    prov_files = labtest.run(["docker", "run", "--rm", "--name", "ctf-internal-tools-ls",
                              "--network", "none", "--entrypoint", "ls", PROVISIONING_IMAGE,
                              "/srv"]).stdout.split()
    t.check(sorted(prov_files) == ["entrypoint.sh", "service.py"],
            "provisioning image holds only its service", str(prov_files))

    measurements = {"image_size_mb": round(lab.image_size_mb(), 1)}

    try:
        t.section("start like the spawner")
        lab.down()  # leftovers from an interrupted run
        measurements["up_to_healthy_s"] = round(lab.up(), 2)
        app = lab.container("app")
        prov = lab.container("provisioning")
        t.check(bool(app) and bool(prov), "app and provisioning are running and healthy")
        for name, cid in [("app", app), ("provisioning", prov)]:
            cfg = json.loads(labtest.run(["docker", "inspect", cid]).stdout)[0]
            host = cfg["HostConfig"]
            t.check(host["ReadonlyRootfs"] and "/tmp" in (host.get("Tmpfs") or {})
                    and host["CapDrop"] == ["ALL"] and host["Memory"] == 256 * 1024 * 1024
                    and host["NanoCpus"] == 500_000_000 and host["PidsLimit"] == 128
                    and "no-new-privileges:true" in (host.get("SecurityOpt") or [])
                    and host["RestartPolicy"]["Name"] in ("", "no")
                    and cfg["Config"]["User"] == "10001:10001" and not host.get("PortBindings"),
                    f"{name}: read-only, tmpfs /tmp, caps dropped, limits, user 10001, no ports")
            nets = sorted(cfg["NetworkSettings"]["Networks"])
            expected = sorted([lab.network, private_net]) if name == "app" else [private_net]
            t.check(nets == expected, f"{name} is on {expected} only", str(nets))
            if name == "app":
                aliases = cfg["NetworkSettings"]["Networks"][lab.network]["Aliases"] or []
                t.check(lab.alias in aliases, f"reachable as {lab.alias} on {lab.network}")
        net = json.loads(labtest.run(["docker", "network", "inspect", private_net]).stdout)[0]
        t.check(net["Internal"] and net["Options"].get(INHIBIT) == "true"
                and not any(c.get("Gateway") for c in net["IPAM"]["Config"]),
                "private network is internal, host address inhibited, no gateway",
                str(net["Options"]))

        t.section("normal use, before the exploit")
        base = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "baseline").stdout)
        t.check(base["healthz"] == [200, "ok"], "GET /healthz returns 200 ok")
        t.check(base["index_status"] == 200 and base["form_fields"] == ["url"],
                "the dashboard loads with the status-check form", str(base["form_fields"]))
        t.check(base["legit_check"]["kind"] == "result" and base["legit_check"]["text"] == "ok",
                "a legitimate intranet.corp status check works (no internet needed)",
                str(base["legit_check"]))
        t.check(all(p["kind"] in ("error", "form_error") for p in base["refused"].values()),
                "file, ftp, data, external and direct-provisioning links are refused",
                str(base["refused"]))
        t.check(base["console_status"] == 200 and not base["console_is_admin"]
                and not base["console_flag"],
                "the admin console shows nothing without a valid token", str(base["console_status"]))
        t.check(base["flag_seen_on"] == [], "no flag visible without the exploit",
                str(base["flag_seen_on"]))
        t.check(all(s in (404, 405) for s in base["other_paths"].values()),
                "no admin, static, debug or file paths", str(base["other_paths"]))
        t.check(base["debug_markers"] == [], "no debug output on any page")
        t.check(set(base["cookies"]) <= {"internal-tools_session", "internal-tools_csrf"},
                "only lab-named cookies are set", str(base["cookies"]))

        t.section("isolation: the provisioning service is reachable only through the app")
        t.check(all(v != "open" for v in base["direct_from_team_network"].values()),
                "provisioning.internal and intranet.corp do not resolve on the team network",
                str(base["direct_from_team_network"]))
        prov_ip = net["Containers"][prov]["IPv4Address"].split("/")[0] \
            if prov in net["Containers"] else \
            next(c["IPv4Address"].split("/")[0] for k, c in net["Containers"].items()
                 if k.startswith(prov[:12]))
        r = lab.run_helper(TESTS / "reach.py", f"{prov_ip}:9000")
        t.check(json.loads(r.stdout).get(f"{prov_ip}:9000") not in (None, "open"),
                f"provisioning's address {prov_ip}:9000 is unreachable from the team network",
                r.stdout + r.stderr)
        t.check(reach_from(app, ["provisioning.internal:9000"])
                == {"provisioning.internal:9000": "open"},
                "app reaches provisioning.internal:9000")

        t.section("isolation: no route to the Docker host or the internet")
        host_ips = host_ipv4_addresses()
        targets = [f"{ip}:22" for ip in host_ips] + ["1.1.1.1:443", "8.8.8.8:53"]
        for name, cid in [("app", app), ("provisioning", prov)]:
            seen = reach_from(cid, targets)
            t.check(len(seen) == len(targets) and all(v != "open" for v in seen.values()),
                    f"{name}: host addresses ({len(host_ips)}) and the "
                    "internet are unreachable", str(seen))

        t.section("flag not in the server environment or on disk")
        procs = lab.server_environ_leaks()
        t.check(len(procs) == 3 and not any(p["leaks"] for p in procs),
                "app: Gunicorn master and 2 workers have no CTF_FLAGS or flag", str(procs))
        r = labtest.run(["docker", "exec", prov, "python", "-c", _ENV_SCAN, flag1, flag2])
        procs = json.loads(r.stdout)
        t.check(len(procs) == 1 and not procs[0]["leaks"],
                "provisioning: the serving process has no CTF_FLAGS or flag", str(procs))
        t.check(lab.files_containing(flag1) == [] and lab.files_containing(flag2) == [],
                "app: neither flag in any file outside /tmp")
        prov_files = labtest.run(["docker", "exec", prov, "grep", "-rlsF", "--exclude-dir=proc",
                                  "--exclude-dir=sys", "--exclude-dir=dev", flag1, "/"],
                                 check=False).stdout.split()
        t.check(prov_files == ["/tmp/provisioning.json"],
                "provisioning: stage1 flag only in /tmp/provisioning.json", str(prov_files))
        prov_flag2 = labtest.run(["docker", "exec", prov, "grep", "-rlsF", "--exclude-dir=proc",
                                  "--exclude-dir=sys", "--exclude-dir=dev", flag2, "/"],
                                 check=False).stdout.split()
        t.check(prov_flag2 == [], "provisioning: stage2 flag is never stored", str(prov_flag2))
        logs = labtest.run(lab.compose + ["logs"], env=lab.env()).stdout
        t.check(flag1 not in logs and flag2 not in logs, "neither flag in the container logs")

        t.section("exploit (both stages)")
        code, result, raw = lab.solve()
        t.check(code == 0 and result == {"stage1": flag1, "stage2": flag2},
                "solve.py chains SSRF then token forgery and prints both flags",
                f"exit {code}: {raw.stdout} {raw.stderr}")

        time.sleep(5)
        measurements["idle_memory_app"] = lab.memory_usage()

        t.section("fix options (patched app served on the private network next to provisioning)")
        labtest.run(lab.compose + ["stop", "app"], env=lab.env())  # frees the intranet.corp alias
        env = {"CTF_FLAGS": json.dumps(lab.flags), "DJANGO_SECRET_KEY": "test"}

        def fixcheck(diff):
            app_dir = labtest.patched_copy(LAB, diff)
            try:
                cmd = ["docker", "run", "--rm", "--name", "ctf-internal-tools-fixcheck",
                       "--network", private_net, "--network-alias", "intranet.corp",
                       "--read-only", "--tmpfs", "/tmp", "--cap-drop", "ALL",
                       "--security-opt", "no-new-privileges:true", "--user", labtest.LAB_UID,
                       "-w", "/app", "-v", f"{app_dir}:/app:ro", "-v", f"{TESTS}:/check:ro",
                       "--entrypoint", "python"]
                for k, v in env.items():
                    cmd += ["-e", f"{k}={v}"]
                r = labtest.run(cmd + [lab.image, "/check/fixcheck.py"], timeout=180)
                return json.loads(r.stdout)
            finally:
                shutil.rmtree(app_dir.parent)

        res = fixcheck(None)
        got = [k for k, v in res["flag_obtained"].items() if v]
        works = (res["status_check_works"] and res["continue_relative_works"]
                 and res["file_refused"])
        t.check(got == ["ssrf via open redirect"] and works,
                "control: unpatched source is exploitable and the app works", json.dumps(res))

        for fi, fix in enumerate(stages["stage1"]["fixes"], 1):
            for oi, option in enumerate(fix["options"], 1):
                res = fixcheck(option["diff"])
                got = [k for k, v in res["flag_obtained"].items() if v]
                works = (res["status_check_works"] and res["continue_relative_works"]
                         and res["file_refused"])
                if option["correct"]:
                    t.check(got == [] and works,
                            f"fix {fi} option {oi} (correct) blocks the chain and the app works",
                            json.dumps(res))
                else:
                    t.check(got == ["ssrf via open redirect"] and works,
                            f"fix {fi} option {oi} (wrong) is still exploitable", json.dumps(res))
    finally:
        t.section("teardown")
        lab.down()

    leftovers = labtest.list_ctf_resources(lab.project) + \
        labtest.list_ctf_resources(lab.network)
    t.check(leftovers == [], "no test containers or networks left", str(leftovers))

    print("\nMeasurements:")
    for key, value in measurements.items():
        print(f"  {key}: {value}")
    return t.summary()


if __name__ == "__main__":
    sys.exit(main())
