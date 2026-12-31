#!/usr/bin/env python3
"""End-to-end test for lab 13 (PIN). Standard library only; needs Docker and `patch`.

    python3 labs/pin/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-pin-t9113 on an internal
network ctf-team-9113), checks it, runs solve.py, checks every fix option, prints measurements
and removes every container and network it created.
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


def main():
    t = labtest.Checker()
    lab = labtest.LabInstance(LAB, team_id=9113, port=20113)
    flag = lab.flags["main"]

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stage = meta["stages"][0]

    t.section("image")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("vault/schema.py" in files and "manage.py" in files, "lab source is in the image")
    t.check("vendor/graphiql/graphiql.min.js" in files, "vendored GraphiQL assets are in the image")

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

        t.section("normal use, before the exploit")
        base = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "baseline").stdout)
        t.check(base["healthz"] == [200, "ok"], "GET /healthz returns 200 ok")
        t.check(base["index_status"] == 200, "the landing page loads")
        t.check(base["graphiql_status"] == 200 and base["graphiql_is_console"],
                "the GraphiQL console is served")
        t.check(base["introspection_enabled"] and base["has_login_mutation"],
                "introspection is on and the login mutation is visible")
        t.check(base["account_username"] == "admin" and base["pin_length"] == 4,
                "the account query shows a 4-digit admin PIN",
                f"{base['account_username']} / {base['pin_length']}")
        t.check(base["wrong_login"] == {"ok": False, "flag": None},
                "a single wrong PIN returns ok false and no flag", str(base["wrong_login"]))
        t.check(base["flag_seen_on"] == [], "flag not visible without the exploit",
                str(base["flag_seen_on"]))
        t.check(set(base["cookies"]) <= {"pin_session", "pin_csrf"},
                "only lab-named cookies are set", str(base["cookies"]))

        t.section("flag not in the server environment or on disk")
        procs = lab.server_environ_leaks()
        t.check(len(procs) == 3, "Gunicorn master and 2 workers found", str(procs))
        t.check(procs and not any(p["leaks"] for p in procs),
                "CTF_FLAGS and the flag are absent from /proc/<pid>/environ of every server process")
        on_disk = lab.files_containing(flag)
        t.check(on_disk == [], "flag in no file outside /tmp", str(on_disk))

        t.section("exploit")
        code, result, raw = lab.solve()
        t.check(code == 0 and result == {"main": flag},
                "solve.py brute-forces the PIN with aliases and prints the exact flag",
                f"exit {code}: {raw.stdout} {raw.stderr}")

        t.section("guiding question answers")
        labtest.check_answers(stage, {0: "login", 1: "flag", 2: base["pin_length"]}, t)

        time.sleep(5)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}
    original = labtest.patched_copy(LAB)
    res = json.loads(labtest.run_in_image(lab.image, original, TESTS / "fixcheck.py", env=env,
                                          name="ctf-pin-fixcheck").stdout)
    shutil.rmtree(original.parent)
    t.check(res["flag_obtained"]["aliased brute (one request)"],
            "control: unpatched source is exploitable", json.dumps(res))
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = json.loads(labtest.run_in_image(lab.image, app, TESTS / "fixcheck.py", env=env,
                                              name="ctf-pin-fixcheck").stdout)
        shutil.rmtree(app.parent)
        got = [k for k, v in res["flag_obtained"].items() if v]
        works = res["normal_login_works"] and not res["analyst_sees_flag"]
        if option["correct"]:
            t.check(got == [] and works,
                    f"option {i} (correct) blocks every attempt and the API still works",
                    json.dumps(res))
        else:
            t.check(bool(got) and works,
                    f"option {i} (wrong) is still exploitable: {', '.join(got)}", json.dumps(res))

    leftovers = labtest.list_ctf_resources(lab.project) + labtest.list_ctf_resources(lab.network)
    t.check(leftovers == [], "no test containers or networks left", str(leftovers))

    print("\nMeasurements:")
    for key, value in measurements.items():
        print(f"  {key}: {value}")
    return t.summary()


if __name__ == "__main__":
    sys.exit(main())
