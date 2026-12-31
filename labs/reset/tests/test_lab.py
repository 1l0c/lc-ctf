#!/usr/bin/env python3
"""End-to-end test for lab 9 (Reset). Standard library only; needs Docker and `patch`.

    python3 labs/reset/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-reset-t9109 on an
internal network ctf-team-9109), checks it, runs solve.py, checks every fix option, prints
measurements and removes every container and network it created.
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
    lab = labtest.LabInstance(LAB, team_id=9109, port=20109)
    flag = lab.flags["main"]

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stage = meta["stages"][0]

    t.section("image")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("accounts/views.py" in files and "manage.py" in files, "lab source is in the image")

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
        r = lab.run_helper(TESTS / "probe.py", lab.url, "baseline")
        base = json.loads(r.stdout)
        t.check(base["healthz"] == [200, "ok"], "GET /healthz returns 200 ok")
        t.check(base["flag_seen_on"] == [], "flag not visible on any page without the exploit",
                str(base["flag_seen_on"]))
        t.check(all(s == 200 for s in base["statuses"].values()), "portal pages load",
                str(base["statuses"]))
        t.check(base["wrong_token_rejected"] and base["plain_guess_rejected"],
                "a wrong token is refused")
        t.check(not base["unknown_user_reference"], "unknown user gets no reference number")
        t.check(bool(base["requested_at"]) and base["unix_time"] is not None,
                "confirmation page shows the request time and its Unix time to the second",
                str(base))
        t.check(not base["token_on_page"], "the token itself is not on the confirmation page")
        t.check(base["post_without_csrf"] == 403, "POST without CSRF token is refused")
        t.check(all(s in (404, 405) for s in base["other_paths"].values()),
                "no admin, static, media, debug, mail, log or file paths",
                str(base["other_paths"]))
        t.check(base["debug_markers"] == [], "no debug output on any page")
        t.check(set(base["cookies"]) == {"reset_csrf"}, "only lab-named cookies are set",
                str(base["cookies"]))

        t.section("flag not in the server environment or on disk")
        procs = lab.server_environ_leaks()
        t.check(len(procs) == 3, "Gunicorn master and 2 workers found", str(procs))
        t.check(procs and not any(p["leaks"] for p in procs),
                "CTF_FLAGS and the flag are absent from /proc/<pid>/environ of every server process")
        on_disk = lab.files_containing(flag)
        t.check(on_disk == [], "flag in no file outside /tmp", str(on_disk))

        t.section("exploit")
        code, result, raw = lab.solve()
        t.check(code == 0 and result == {"main": flag}, "solve.py prints the exact flag",
                f"exit {code}: {raw.stdout} {raw.stderr}")
        after = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "after").stdout)
        t.check(not any(after.values()), "the flag is still not on any public page", str(after))

        t.section("guiding question answers")
        func = lab.django("from accounts import views;"
                          "print(views.make_reset_token.__name__)").stdout.strip()
        algo = lab.django("import hashlib, inspect; from accounts import views;"
                          "print('md5' if 'hashlib.md5(' in inspect.getsource(views.make_reset_token)"
                          " else 'other')").stdout.strip()
        labtest.check_answers(stage, {0: func, 1: algo, 2: base["reference"]}, t)

        time.sleep(5)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}
    original = labtest.patched_copy(LAB)
    res = json.loads(labtest.run_in_image(lab.image, original, TESTS / "fixcheck.py", env=env,
                                          name="ctf-reset-fixcheck").stdout)
    shutil.rmtree(original.parent)
    t.check(res["flag_obtained"]["md5(username+time)"], "control: unpatched source is exploitable")
    t.check(res["normal_reset_works"] and res["email_sent_to_owner"],
            "control: the owner can reset with the emailed token")
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = json.loads(labtest.run_in_image(lab.image, app, TESTS / "fixcheck.py", env=env,
                                              name="ctf-reset-fixcheck").stdout)
        shutil.rmtree(app.parent)
        got = [k for k, v in res["flag_obtained"].items() if v]
        works = (res["normal_reset_works"] and res["email_sent_to_owner"]
                 and res["wrong_token_rejected"] and res["other_users_token_rejected"]
                 and res["pages_status"] == [200, 200, 200])
        if option["correct"]:
            t.check(got == [] and works,
                    f"option {i} (correct) blocks every attempt and the reset still works",
                    json.dumps(res))
        else:
            t.check(bool(got) and works,
                    f"option {i} (wrong) is still exploitable: {', '.join(got)}", json.dumps(res))

    leftovers = labtest.list_ctf_resources(lab.project) + \
        labtest.list_ctf_resources(lab.network)
    t.check(leftovers == [], "no test containers or networks left", str(leftovers))

    print("\nMeasurements:")
    for key, value in measurements.items():
        print(f"  {key}: {value}")
    return t.summary()


if __name__ == "__main__":
    sys.exit(main())
