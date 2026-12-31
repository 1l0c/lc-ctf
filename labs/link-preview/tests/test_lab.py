#!/usr/bin/env python3
"""End-to-end test for lab 3 (Link preview). Standard library only; needs Docker and `patch`.

    python3 labs/link-preview/tests/test_lab.py

Builds both images, starts the lab the way the spawner does (project ctf-link-preview-t9302 on an
internal team network ctf-team-9302 with the host address inhibited), checks it, checks that the
internal service and the Docker host are out of reach except through the app, runs solve.py,
checks every fix option on the lab's private network, and removes everything it created.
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
INVENTORY_IMAGE = "ctf-lab-link-preview-inventory:latest"

_ENV_SCAN = r"""
import json, os, sys
needle = sys.argv[1].encode()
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
    found.append({'pid': int(pid), 'leaks': b'CTF_FLAGS' in environ or needle in environ})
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
    lab = labtest.LabInstance(LAB, team_id=9302, port=20132)
    flag = lab.flags["main"]
    private_net = f"{lab.project}_internal"

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stage = meta["stages"][0]

    t.section("images")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the app image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("newsroom/previews.py" in files and "manage.py" in files, "lab source is in the image")
    inv_files = labtest.run(["docker", "run", "--rm", "--name", "ctf-link-preview-ls",
                             "--network", "none", "--entrypoint", "ls", INVENTORY_IMAGE,
                             "/srv"]).stdout.split()
    t.check(sorted(inv_files) == ["entrypoint.sh", "service.py"],
            "inventory image holds only its service", str(inv_files))

    measurements = {"image_size_mb": round(lab.image_size_mb(), 1)}

    # Control for the host-reachability checks: a plain internal network (no inhibit option)
    # does reach the host, which shows the probe can see a port when one is open.
    labtest.run(["docker", "network", "create", "--internal", "ctf-link-preview-control"])
    try:
        gw = labtest.run(["docker", "network", "inspect", "ctf-link-preview-control", "-f",
                          "{{range .IPAM.Config}}{{.Gateway}}{{end}}"]).stdout.strip()
        r = labtest.run(["docker", "run", "--rm", "-i", "--name", "ctf-link-preview-control-probe",
                         "--network", "ctf-link-preview-control", "--entrypoint", "python",
                         INVENTORY_IMAGE, "-", f"{gw}:22"],
                        input=(TESTS / "reach.py").read_text(), check=False)
        measurements["control_plain_internal_host"] = r.stdout.strip()
    finally:
        labtest.run(["docker", "network", "rm", "ctf-link-preview-control"], check=False)

    try:
        t.section("start like the spawner")
        lab.down()  # leftovers from an interrupted run
        # The spawner creates team networks internal and with the host address inhibited.
        labtest.run(["docker", "network", "create", "--internal", "-o", f"{INHIBIT}=true",
                     lab.network])
        start = time.monotonic()
        labtest.run(lab.compose + ["up", "-d", "--no-build", "--pull", "never", "--wait"],
                    env=lab.env(), timeout=180)
        measurements["up_to_healthy_s"] = round(time.monotonic() - start, 2)
        app = lab.container("app")
        inv = lab.container("inventory")
        t.check(bool(app) and bool(inv), "app and inventory are running and healthy")
        for name, cid in [("app", app), ("inventory", inv)]:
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
            env_names = [e.split("=", 1)[0] for e in cfg["Config"]["Env"]]
            if name == "app":
                t.check("CTF_FLAGS" not in env_names, "app container is not given the flag at all")
                aliases = cfg["NetworkSettings"]["Networks"][lab.network]["Aliases"] or []
                t.check(lab.alias in aliases, f"reachable as {lab.alias} on {lab.network}")
        net = json.loads(labtest.run(["docker", "network", "inspect", private_net]).stdout)[0]
        t.check(net["Internal"] and net["Options"].get(INHIBIT) == "true"
                and not any(c.get("Gateway") for c in net["IPAM"]["Config"]),
                "private network is internal, host address inhibited, no gateway", str(net["Options"]))

        t.section("normal use, before the exploit")
        base = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "baseline").stdout)
        t.check(base["healthz"] == [200, "ok"], "GET /healthz returns 200 ok")
        t.check(base["index_status"] == 200 and len(base["samples"]) == 3,
                "the page offers 3 sample links", str(base["samples"]))
        t.check(all(p["kind"] == "preview" and p["status"] == 200
                    for p in base["sample_previews"]),
                "every sample link previews (works with no internet)", str(base["sample_previews"]))
        t.check(base["status /equipment/"] == 200 and base["equipment_rows"] == 5,
                "equipment page lists the stock from the inventory service")
        t.check(all(p["kind"] in ("error", "form_error") for p in base["refused"].values()),
                "file, ftp, gopher, data and unreachable links are refused", str(base["refused"]))
        t.check(base["flag_seen_on"] == [], "flag not visible without the exploit",
                str(base["flag_seen_on"]))
        t.check(all(s in (404, 405) for s in base["other_paths"].values()),
                "no admin, static, debug or file paths", str(base["other_paths"]))
        t.check(base["debug_markers"] == [], "no debug output on any page")
        t.check(set(base["cookies"]) <= {"link-preview_session", "link-preview_csrf"},
                "only lab-named cookies are set", str(base["cookies"]))

        t.section("isolation: the internal service is reachable only through the app")
        t.check(all(v != "open" for v in base["direct_from_team_network"].values()),
                "inventory.internal and news.internal do not resolve on the team network",
                str(base["direct_from_team_network"]))
        inv_ip = net["Containers"][inv]["IPv4Address"].split("/")[0] \
            if inv in net["Containers"] else \
            next(c["IPv4Address"].split("/")[0] for k, c in net["Containers"].items()
                 if k.startswith(inv[:12]))
        r = lab.run_helper(TESTS / "reach.py", f"{inv_ip}:8080")
        t.check(json.loads(r.stdout).get(f"{inv_ip}:8080") not in (None, "open"),
                f"inventory's address {inv_ip}:8080 is unreachable from the team network",
                r.stdout + r.stderr)
        t.check(reach_from(app, ["inventory.internal:8080"]) == {"inventory.internal:8080": "open"},
                "app reaches inventory.internal:8080")

        t.section("isolation: no route to the Docker host or the internet")
        host_ips = host_ipv4_addresses()
        targets = [f"{ip}:22" for ip in host_ips] + ["1.1.1.1:443", "8.8.8.8:53"]
        for name, cid in [("app", app), ("inventory", inv)]:
            seen = reach_from(cid, targets)
            t.check(len(seen) == len(targets) and all(v != "open" for v in seen.values()),
                    f"{name}: host addresses ({len(host_ips)}) and the "
                    "internet are unreachable", str(seen))
        ssrf = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "ssrf",
                                         *[f"http://{ip}:22/" for ip in host_ips]).stdout)
        t.check(all(p["kind"] == "error" for p in ssrf.values()),
                "the preview itself cannot reach the Docker host", str(ssrf))

        t.section("flag not in the server environment or on disk")
        procs = lab.server_environ_leaks()
        t.check(len(procs) == 3 and not any(p["leaks"] for p in procs),
                "app: Gunicorn master and 2 workers have no CTF_FLAGS or flag", str(procs))
        r = labtest.run(["docker", "exec", inv, "python", "-c", _ENV_SCAN, flag])
        procs = json.loads(r.stdout)
        t.check(len(procs) == 1 and not procs[0]["leaks"],
                "inventory: the serving process has no CTF_FLAGS or flag", str(procs))
        t.check(lab.files_containing(flag) == [], "app: flag in no file on disk")
        inv_files = labtest.run(["docker", "exec", inv, "grep", "-rlsF", "--exclude-dir=proc",
                                 "--exclude-dir=sys", "--exclude-dir=dev", flag, "/"],
                                check=False).stdout.split()
        t.check(inv_files == ["/tmp/inventory.json"], "inventory: flag only in /tmp/inventory.json",
                str(inv_files))
        logs = labtest.run(lab.compose + ["logs"], env=lab.env()).stdout
        t.check(flag not in logs, "flag not in the container logs")

        t.section("exploit")
        code, result, raw = lab.solve()
        t.check(code == 0 and result == {"main": flag}, "solve.py prints the exact flag",
                f"exit {code}: {raw.stdout} {raw.stderr}")

        t.section("guiding question answers")
        form_fields = lab.django("from newsroom.forms import PreviewForm;"
                                 "print(' '.join(PreviewForm.base_fields))").stdout.split()
        param = "url" if form_fields == ["url"] and "url" in base["form_fields"] else None
        port = lab.django("from urllib.parse import urlsplit; from django.conf import settings;"
                          "print(urlsplit(settings.INVENTORY_API_URL).port)").stdout.strip()
        port = port if reach_from(app, [f"inventory.internal:{port}"]).get(
            f"inventory.internal:{port}") == "open" else None
        labtest.check_answers(stage, {0: param, 1: port, 2: base["inventory_endpoints"]}, t)

        time.sleep(5)
        measurements["idle_memory_app"] = lab.memory_usage()

        t.section("fix options (patched app served on the private network next to inventory)")
        labtest.run(lab.compose + ["stop", "app"], env=lab.env())  # frees the news.internal alias
        env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}

        def fixcheck(diff):
            app_dir = labtest.patched_copy(LAB, diff)
            try:
                cmd = ["docker", "run", "--rm", "--name", "ctf-link-preview-fixcheck",
                       "--network", private_net, "--network-alias", "news.internal",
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
        # The self-proxy attempt is kept for the fixes: on the unpatched app the inner card lies
        # beyond the outer 300-character snippet, so it does not show the flag there.
        t.check(set(got) == {"host name", "IP address", "upper-case host"},
                "control: unpatched source is exploitable by every path", json.dumps(res))
        for i, option in enumerate(stage["fixes"][0]["options"], 1):
            res = fixcheck(option["diff"])
            got = [k for k, v in res["flag_obtained"].items() if v]
            works = res["sample_preview_works"] and res["equipment_works"] and res["file_refused"]
            if option["correct"]:
                t.check(got == [] and works,
                        f"option {i} (correct) blocks every attempt and the app still works",
                        json.dumps(res))
            else:
                t.check(bool(got) and "honest sample post" not in got and works,
                        f"option {i} (wrong) is still exploitable: {', '.join(got)}",
                        json.dumps(res))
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
