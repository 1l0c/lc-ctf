#!/usr/bin/env python3
"""End-to-end test for lab 8 (Leaky config). Standard library only; needs Docker and `patch`.

    python3 labs/leaky-config/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-leaky-config-t9108 on an
internal network ctf-team-9108), checks it, runs solve.py, checks every fix option, prints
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
    lab = labtest.LabInstance(LAB, team_id=9108, port=20108)
    flag = lab.flags["main"]

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stage = meta["stages"][0]
    commits = meta.get("commits", [])
    t.check(len(commits) >= 2, "commit history is present for the commit viewer", str(len(commits)))
    t.check(any("django-insecure-" in c.get("diff", "") for c in commits),
            "the signing key appears in the commit history")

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
        t.check(base["index_status"] == 200, "the sign-in page loads")
        t.check(base["login_redirect_path"] == "/console/",
                "signing in as the analyst reaches the console", base["login_redirect_path"])
        t.check(base["flag_seen_on"] == [] and base["analyst_console_shows_flag"] is False,
                "flag not visible to the analyst or on any normal page", str(base["flag_seen_on"]))
        t.check(base["analyst_sees_locked"], "the analyst sees the secrets section locked")
        t.check(base["debug_on"], "DEBUG is on (the debug error page is shown)")
        t.check(base["leaked_key_seen_on"] == [],
                "the signing key is masked everywhere at runtime", str(base["leaked_key_seen_on"]))
        t.check(base["post_without_csrf"] == 403, "POST without CSRF token is refused")
        t.check(all(s in (404, 405) for s in base["other_paths"].values()),
                "no admin, static, media or file paths", str(base["other_paths"]))
        t.check(set(base["cookies_after_login"]) <= {"leaky-config_session", "leaky-config_csrf",
                                                     "leaky-config_token"}
                and "leaky-config_token" in base["cookies_after_login"],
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
        t.check(code == 0 and result == {"main": flag},
                "solve.py forges an admin token and prints the exact flag",
                f"exit {code}: {raw.stdout} {raw.stderr}")

        t.section("guiding question answers")
        view = lab.django("from django.urls import resolve;"
                          "print(resolve('/console/').func.__name__)").stdout.strip()
        t.check(view == "console", "the console view handles /console/", view)
        labtest.check_answers(stage, {0: "loads", 1: "role", 2: base["analyst_role"]}, t)

        time.sleep(5)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}
    original = labtest.patched_copy(LAB)
    res = json.loads(labtest.run_in_image(lab.image, original, TESTS / "fixcheck.py", env=env,
                                          name="ctf-leaky-config-fixcheck").stdout)
    shutil.rmtree(original.parent)
    t.check(res["flag_obtained"]["forged admin (leaked key)"],
            "control: unpatched source is exploitable")
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = json.loads(labtest.run_in_image(lab.image, app, TESTS / "fixcheck.py", env=env,
                                              name="ctf-leaky-config-fixcheck").stdout)
        shutil.rmtree(app.parent)
        got = [k for k, v in res["flag_obtained"].items() if v]
        works = res["normal_login_works"] and not res["analyst_sees_flag"]
        if option["correct"]:
            t.check(got == [] and works,
                    f"option {i} (correct) blocks every attempt and the portal still works",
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
