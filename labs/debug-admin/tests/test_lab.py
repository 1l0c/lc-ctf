#!/usr/bin/env python3
"""End-to-end test for lab 25 (Debug to admin), a three-stage chain.

    python3 labs/debug-admin/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-debug-admin-t9125 on an
internal network ctf-team-9125), checks normal use and the debug-page leak, runs solve.py through
all three stages, verifies each flag is unreachable without the prior stage and that no
unintended secret leaks, checks every fix option, and removes everything it created.
"""
import json
import shutil
import sys
import time
from pathlib import Path

TESTS = Path(__file__).resolve().parent
LAB = TESTS.parent
sys.path.insert(0, str(LAB.parent / "_base"))

import labtest  # noqa: E402

FORBIDDEN_IN_IMAGE = {"lab.toml", "solve.py", "compose.yml", "tests"}

TEAM_ID = 9125
PORT = 20125
FLAGS = {
    "stage1": labtest.random_flag(),
    "stage2": labtest.random_flag(),
    "stage3": labtest.random_flag(),
}

# Read the server's live Django secret key out of the Gunicorn process environment, to prove it
# never appears on a debug page (the key is generated inside the container, not in compose env).
_SECRET_SCAN = r"""
import os
for pid in os.listdir('/proc'):
    if not pid.isdigit():
        continue
    try:
        cmd = open(f'/proc/{pid}/cmdline', 'rb').read()
        env = open(f'/proc/{pid}/environ', 'rb').read()
    except OSError:
        continue
    if b'gunicorn' not in cmd:
        continue
    for kv in env.split(b'\x00'):
        if kv.startswith(b'DJANGO_SECRET_KEY='):
            print(kv.split(b'=', 1)[1].decode())
            raise SystemExit
"""


def main():
    t = labtest.Checker()
    lab = labtest.LabInstance(LAB, team_id=TEAM_ID, port=PORT, flags=FLAGS)
    f1, f2, f3 = FLAGS["stage1"], FLAGS["stage2"], FLAGS["stage3"]

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    t.check(meta["format"] == "chained", "lab is chained")
    t.check([s["key"] for s in meta["stages"]] == ["stage1", "stage2", "stage3"],
            "three stages stage1/stage2/stage3", str([s["key"] for s in meta["stages"]]))
    t.check(all(not s.get("questions") for s in meta["stages"]), "no guiding questions")
    fix_stages = [s for s in meta["stages"] if s.get("fixes")]
    t.check(len(fix_stages) == 1 and len(fix_stages[0]["fixes"]) == 1,
            "exactly one fix question across the chain")
    fix_stage = fix_stages[0]

    t.section("image")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("ops/views.py" in files and "manage.py" in files, "lab source is in the image")

    measurements = {"image_size_mb": round(lab.image_size_mb(), 1)}
    try:
        t.section("start like the spawner")
        lab.down()  # leftovers from an interrupted run
        measurements["up_to_healthy_s"] = round(lab.up(), 2)
        t.check(bool(lab.container()), "app container is running and healthy")
        inspect = labtest.run(["docker", "inspect", lab.container()]).stdout
        cfg = json.loads(inspect)[0]
        host = cfg["HostConfig"]
        t.check(host["ReadonlyRootfs"] and "/tmp" in (host.get("Tmpfs") or {}),
                "read-only root filesystem with tmpfs /tmp")
        t.check(host["CapDrop"] == ["ALL"] and host["Memory"] == 256 * 1024 * 1024
                and host["NanoCpus"] == 500_000_000 and host["PidsLimit"] == 128,
                "cap_drop ALL, 256m memory, 0.5 CPU, 128 pids")
        t.check(cfg["Config"]["User"] == "10001:10001", "runs as non-root user 10001")
        t.check(not host.get("PortBindings"), "no published ports")
        aliases = cfg["NetworkSettings"]["Networks"][lab.network]["Aliases"] or []
        t.check(lab.alias in aliases, f"reachable as {lab.alias} on {lab.network}")

        secret_key = lab.exec("python", "-c", _SECRET_SCAN).stdout.strip()
        t.check(bool(secret_key), "read the server's live Django secret key from its process")

        t.section("normal use, before the exploit")
        base = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "baseline", secret_key).stdout)
        t.check(base["healthz"] == [200, "ok"], "GET /healthz returns 200 ok")
        t.check(base["home"]["status"] == 200 and base["home"]["flags"] == []
                and not base["home"]["links_operations"],
                "public home page loads, shows no flag and does not link the ops route",
                str(base["home"]))
        t.check(base["notfound"]["urlconf_listed"] and base["notfound"]["operations_listed"],
                "the debug 404 page lists the URLconf including the operations route",
                str(base["notfound"]))
        t.check(base["export_normal"]["status"] == 200 and base["export_normal"]["flags"] == []
                and base["export_normal"]["has_link"],
                "the export page works and shows no flag", str(base["export_normal"]))
        t.check(set(base["cookies"]) <= {"debug-admin_session", "debug-admin_csrf",
                                         "debug-admin_console"},
                "only lab-named cookies are set", str(base["cookies"]))
        t.check(all(s in (404, 405, 400) for s in base["other_paths"].values()),
                "no admin, static, media or stray file paths", str(base["other_paths"]))

        t.section("no unintended secret leaks on the debug pages")
        for name in ("export_error_500", "dataset_error_500"):
            page = base[name]
            t.check(page["status"] == 500 and page["flags"] == [f2],
                    f"{name}: only the signing key (stage2 flag) is exposed", str(page))
            t.check(not page["secret_key_leaked"] and page["secret_key_masked"],
                    f"{name}: Django SECRET_KEY is masked, not leaked", str(page))
            t.check(not page["ctf_flags_present"], f"{name}: CTF_FLAGS does not appear", str(page))
            t.check(f1 not in page["flags"] and f3 not in page["flags"],
                    f"{name}: the stage1 and stage3 flags do not leak here", str(page))

        t.section("flag not in the server environment or on disk")
        procs = lab.server_environ_leaks()
        t.check(len(procs) == 3, "Gunicorn master and 2 workers found", str(procs))
        t.check(procs and not any(p["leaks"] for p in procs),
                "CTF_FLAGS and the flag are absent from /proc/<pid>/environ of every server process")
        for key, flag in FLAGS.items():
            on_disk = lab.files_containing(flag)
            t.check(on_disk == [], f"{key} flag in no file outside /tmp", str(on_disk))

        t.section("stage gating")
        t.check(base["home"]["flags"] == [] and not base["home"]["links_operations"]
                and base["notfound"]["operations_listed"] and f1 in base["landing"]["flags"],
                "stage1 is only reachable by finding the hidden route on the debug 404 page")
        t.check(base["export_normal"]["flags"] == [] and f2 in base["export_error_500"]["flags"],
                "stage2 (the key) is only reachable by triggering the debug 500 page")
        t.check(base["console_no_token"]["flags"] == [] and base["console_wrong_key"]["flags"] == [],
                "stage3 console shows nothing without a token signed by the stage2 key",
                str([base["console_no_token"], base["console_wrong_key"]]))

        t.section("exploit (all three stages)")
        code, result, raw = lab.solve()
        t.check(code == 0 and result == FLAGS,
                "solve.py chains all three stages and prints the exact flags",
                f"exit {code}: {raw.stdout} {raw.stderr}")

        time.sleep(5)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps(FLAGS), "DJANGO_SECRET_KEY": "test"}
    original = labtest.patched_copy(LAB)
    res = json.loads(labtest.run_in_image(lab.image, original, TESTS / "fixcheck.py", env=env,
                                          name="ctf-debug-admin-fixcheck").stdout)
    shutil.rmtree(original.parent)
    t.check(res["key_leaked"] and res["flag_via_leak"], "control: unpatched source is exploitable",
            json.dumps(res))

    for i, option in enumerate(fix_stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = json.loads(labtest.run_in_image(lab.image, app, TESTS / "fixcheck.py", env=env,
                                              name="ctf-debug-admin-fixcheck").stdout)
        shutil.rmtree(app.parent)
        works = res["landing_works"] and res["export_page_works"] and res["console_works_legit"]
        if option["correct"]:
            t.check(not res["flag_via_leak"] and works,
                    f"option {i} (correct) closes the key leak and the app still works",
                    json.dumps(res))
        else:
            t.check(res["flag_via_leak"] and works,
                    f"option {i} (wrong) leaves the chain exploitable", json.dumps(res))

    leftovers = labtest.list_ctf_resources(lab.project) + \
        labtest.list_ctf_resources(lab.network)
    t.check(leftovers == [], "no test containers or networks left", str(leftovers))

    print("\nMeasurements:")
    for key, value in measurements.items():
        print(f"  {key}: {value}")
    return t.summary()


if __name__ == "__main__":
    sys.exit(main())
