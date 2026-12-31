#!/usr/bin/env python3
"""End-to-end test for lab 21 (Remember me). Standard library only; needs Docker and `patch`.

    python3 labs/remember-me/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-remember-me-t9101 on an
internal network ctf-team-9101), checks it, runs solve.py, checks every fix option, prints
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
TEAM_ID, PORT = 9101, 20101


def main():
    t = labtest.Checker()
    lab = labtest.LabInstance(LAB, team_id=TEAM_ID, port=PORT)
    flag = lab.flags["main"]

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stage = meta["stages"][0]

    t.section("image")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("portal/views.py" in files and "manage.py" in files, "lab source is in the image")

    measurements = {"image_size_mb": round(lab.image_size_mb(), 1)}
    try:
        t.section("start like the spawner")
        lab.down()  # leftovers from an interrupted run
        measurements["up_to_healthy_s"] = round(lab.up(), 2)
        t.check(bool(lab.container()), "app container is running and healthy")
        cfg = json.loads(labtest.run(["docker", "inspect", lab.container()]).stdout)[0]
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
        t.check(base["guest_home"] == 200 and base["guest_console"] == 403,
                "a guest sees the portal and is refused the console")
        t.check(base["wrong_password"] == {"refused": True, "remembered": False}
                and base["admin_guess_refused"], "wrong passwords are refused and set no cookie")
        t.check(base["demo_login"] == {"final_path": "/", "welcome": True},
                "the demo account signs in", str(base["demo_login"]))
        cookie = base["remember_cookie"]
        t.check(cookie["value"] and not cookie["quoted"] and not cookie["httponly"]
                and cookie["path"] == "/",
                "remember-me cookie is plain base64, readable from the console", str(cookie))
        t.check(base.get("demo_profile", {}).get("role") == "member",
                "the demo cookie holds role `member`", str(base.get("demo_profile")))
        t.check(base["demo_console"] == 403, "the demo account is refused the console")
        t.check(all(s == 403 for s in base["malformed"].values()),
                "malformed cookies fail closed (403, no server error)", str(base["malformed"]))
        t.check(base["logout"] == {"guest_again": True, "cookie_gone": True},
                "signing out forgets the visitor", str(base["logout"]))
        t.check(base["post_without_csrf"] == 403, "POST without CSRF token is refused")
        t.check(all(s in (404, 405) for p, s in base["other_paths"].items() if p != "/console")
                and base["other_paths"]["/console"] in (301, 403),
                "no admin, static, media, debug or file paths", str(base["other_paths"]))
        t.check(base["debug_markers"] == [], "no debug output on any page")
        t.check(set(base["cookies_after_login"])
                <= {"remember-me_session", "remember-me_csrf", "remember-me_user"},
                "only lab-named cookies are set", str(base["cookies_after_login"]))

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

        t.section("guiding question answers")
        demo_id = lab.django("from django.contrib.auth.models import User;"
                             "print(User.objects.get(username='demo').pk)").stdout.strip()
        cookie_id = base.get("demo_profile", {}).get("id")
        t.check(str(cookie_id) == demo_id, f"cookie id {cookie_id} is the demo user's pk {demo_id}")
        # solve.py changes only `role`, so a captured flag proves that is the key checked.
        role_key = "role" if result == {"main": flag} else None
        labtest.check_answers(stage, {0: role_key, 1: cookie_id}, t)

        time.sleep(5)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}
    original = labtest.patched_copy(LAB)
    res = json.loads(labtest.run_in_image(lab.image, original, TESTS / "fixcheck.py", env=env,
                                          name="ctf-remember-me-fixcheck").stdout)
    shutil.rmtree(original.parent)
    t.check(res["flag_obtained"]["role admin (btoa, padded)"]
            and res["flag_obtained"]["role admin (unpadded)"]
            and not res["flag_obtained"]["honest demo cookie"],
            "control: unpatched source is exploitable", json.dumps(res))
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = json.loads(labtest.run_in_image(lab.image, app, TESTS / "fixcheck.py", env=env,
                                              name="ctf-remember-me-fixcheck").stdout)
        shutil.rmtree(app.parent)
        got = [k for k, v in res["flag_obtained"].items() if v]
        works = (res["demo_login_works"] and res["demo_console_status"] == 403
                 and res["admin_console_works"])
        if option["correct"]:
            t.check(got == [] and works,
                    f"option {i} (correct) blocks every attempt and the portal still works",
                    json.dumps(res))
        else:
            t.check(bool(got) and "honest demo cookie" not in got and works,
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
