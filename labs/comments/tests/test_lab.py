#!/usr/bin/env python3
"""End-to-end test for lab 14 (Comments, stored XSS). Standard library only; needs Docker + patch.

    python3 labs/comments/tests/test_lab.py

Builds the image (Nuxt SPA + Django API) and the admin bot, starts them the way the spawner does
(project ctf-comments-t9114 on ctf-team-9114), checks normal use, runs the real exploit through the
admin bot via solve.py, then checks every fix option by REBUILDING the image with the diff applied
(the fixes change the Nuxt frontend, so they only take effect after a rebuild) and re-running the
exploit. Removes every container, network and image it created. This is slow (~15-20 min) because
each fix option is a full image build plus a browser visit.
"""
import json
import os
import shutil
import sys
import time
from pathlib import Path

TESTS = Path(__file__).resolve().parent
LAB = TESTS.parent
sys.path.insert(0, str(LAB.parent / "_base"))

import labtest  # noqa: E402

FORBIDDEN_IN_IMAGE = {"lab.toml", "solve.py", "compose.yml", "tests"}


def start_and_exploit(lab):
    """Start the instance, confirm normal use, run the exploit; return (got_flag, app_works)."""
    lab.down()
    lab.up()
    base = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "baseline").stdout)
    app_works = (base["comments_count"] == 3 and base["post_appears"]
                 and base["flag_seen_on"] == [])
    code, result, _ = lab.solve()
    got_flag = code == 0 and bool(result) and bool(result.get("main"))
    return got_flag, app_works, base


def main():
    t = labtest.Checker()
    lab = labtest.LabInstance(LAB, team_id=9114, port=20114)
    flag = lab.flags["main"]

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stage = meta["stages"][0]

    t.section("image")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("board/views.py" in files and "manage.py" in files, "backend source is in the image")
    t.check(any(f.startswith("spa/") for f in files), "the built SPA is in the image")

    measurements = {"image_size_mb": round(lab.image_size_mb(), 1)}
    try:
        t.section("start like the spawner (app + admin bot)")
        lab.down()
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

        t.section("normal use, before the exploit")
        base = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "baseline").stdout)
        t.check(base["healthz"] == [200, "ok"], "GET /healthz returns 200 ok")
        t.check(base["index_status"] == 200 and base["login_status"] == 200,
                "the thread SPA and the moderator login page are served")
        t.check(base["comments_count"] == 3, "the thread shows 3 comments at start",
                str(base["comments_count"]))
        t.check(base["me_status"] == 401, "the visitor is not a moderator (/api/me is 401)")
        t.check(base["admin_secret_status"] == 403,
                "the moderators-only secret is 403 without an admin session")
        t.check(base["post_appears"] and base["comments_count_after_post"] == 4,
                "a normal comment posts and appears")
        t.check(base["html_body_stored_verbatim"],
                "the server stores a comment body verbatim (rendering happens in the browser)")
        t.check(base["flag_seen_on"] == [], "flag not visible anywhere without the exploit",
                str(base["flag_seen_on"]))
        t.check(base["leak_seen_on"] == [], "no settings/source/traceback leak",
                str(base["leak_seen_on"]))
        t.check(set(base["cookies"]) <= {"comments_session", "comments_csrf"},
                "only lab-named cookies are set", str(base["cookies"]))

        t.section("flag not in the server environment or on disk")
        procs = lab.server_environ_leaks()
        t.check(len(procs) == 3, "Gunicorn master and 2 workers found", str(procs))
        t.check(procs and not any(p["leaks"] for p in procs),
                "CTF_FLAGS and the flag are absent from /proc/<pid>/environ of every server process")
        on_disk = lab.files_containing(flag)
        t.check(on_disk == [], "flag in no file outside /tmp", str(on_disk))

        t.section("exploit (stored XSS runs in the moderator's browser via the admin bot)")
        code, result, raw = lab.solve()
        t.check(code == 0 and result == {"main": flag},
                "solve.py drives the XSS through the bot and prints the exact flag",
                f"exit {code}: {raw.stdout} {raw.stderr}")

        t.section("guiding question answers")
        labtest.check_answers(stage, {0: "/api/comments", 1: "/api/admin/secret",
                                      2: base["comments_count"]}, t)

        time.sleep(3)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each rebuilds the image with the diff, then re-runs the exploit)")
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        tag = f"ctf-comments-fix{i}:latest"
        work = labtest.patched_copy(LAB, option["diff"])
        labtest.run(["docker", "build", "-q", "-t", tag, "-f", str(work / "Dockerfile"),
                     str(work)], timeout=1200)
        shutil.rmtree(work.parent)
        os.environ["COMMENTS_IMAGE"] = tag
        fx = labtest.LabInstance(LAB, team_id=9114, port=20114, flags={"main": flag})
        try:
            got_flag, app_works, _ = start_and_exploit(fx)
        finally:
            fx.down()
            os.environ.pop("COMMENTS_IMAGE", None)
            labtest.run(["docker", "rmi", "-f", tag], check=False)
        if option["correct"]:
            t.check(not got_flag and app_works,
                    f"option {i} (correct) blocks the exploit and the thread still works",
                    f"got_flag={got_flag} app_works={app_works}")
        else:
            t.check(got_flag and app_works,
                    f"option {i} (wrong) is still exploitable",
                    f"got_flag={got_flag} app_works={app_works}")

    leftovers = labtest.list_ctf_resources(lab.project) + labtest.list_ctf_resources(lab.network)
    t.check(leftovers == [], "no test containers or networks left", str(leftovers))

    print("\nMeasurements:")
    for key, value in measurements.items():
        print(f"  {key}: {value}")
    return t.summary()


if __name__ == "__main__":
    sys.exit(main())
