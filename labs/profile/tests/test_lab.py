#!/usr/bin/env python3
"""End-to-end test for lab 15 (Profile). Standard library only; needs Docker and `patch`.

    python3 labs/profile/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-profile-t9115 on an
internal network ctf-team-9115, with the admin bot sidecar), checks it, runs solve.py (which
drives the bot end to end), checks the flag is not reachable without the exploit nor in the
server environment or on disk, checks the guiding answers and every fix option, and removes
every container and network it created.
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
    lab = labtest.LabInstance(LAB, team_id=9115, port=20115)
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
    t.check("accounts/credentials.py" in files, "the admin credentials helper is in the image")

    measurements = {"image_size_mb": round(lab.image_size_mb(), 1)}
    try:
        t.section("start like the spawner")
        lab.down()  # leftovers from an interrupted run
        measurements["up_to_healthy_s"] = round(lab.up(), 2)
        t.check(bool(lab.container()), "app container is running and healthy")
        t.check(bool(lab.container("bot")), "admin bot container is running and healthy")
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
        # The bot must not be on the team network, and must not carry the flag.
        bot_cfg = json.loads(labtest.run(["docker", "inspect", lab.container("bot")]).stdout)[0]
        t.check(lab.network not in bot_cfg["NetworkSettings"]["Networks"],
                "the bot is not on the team network")
        bot_env = [e.split("=", 1)[0] for e in bot_cfg["Config"]["Env"]]
        t.check("CTF_FLAGS" not in bot_env, "the bot has no flag in its environment")

        t.section("normal use as an ordinary member (no exploit)")
        base = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "baseline").stdout)
        t.check(base["healthz"] == [200, "ok"], "GET /healthz returns 200 ok")
        t.check(base["flag_seen_on"] == [], "flag not visible on any page without the exploit",
                str(base["flag_seen_on"]))
        t.check(base["register"]["final_path"] == "/share/", "registration logs the member in")
        t.check(base["share_status"] == 200, "a member can open the share page")
        t.check(base["dashboard_status"] == 403, "the staff dashboard is forbidden for a member",
                str(base["dashboard_status"]))
        t.check(base["self_promote_status"] == 403 and base["dashboard_after_self_promote"] == 403,
                "a member cannot promote their own account directly")
        t.check(base["api_me_staff"] is False, "the member is not staff")
        t.check(base["share_post_without_csrf"] == 403, "share POST without CSRF token is refused")
        t.check(all(s in (404, 405) for s in base["other_paths"].values()),
                "no admin, static, media, debug or file paths", str(base["other_paths"]))
        t.check(base["debug_markers"] == [], "no debug output on any page")
        t.check(set(base["cookies"]) <= {"profile_session", "profile_csrf"}
                and "profile_session" in base["cookies"],
                "only lab-named cookies are set", str(base["cookies"]))

        t.section("flag not in the server environment or on disk")
        procs = lab.server_environ_leaks()
        t.check(len(procs) == 3, "Gunicorn master and 2 workers found", str(procs))
        t.check(procs and not any(p["leaks"] for p in procs),
                "CTF_FLAGS and the flag are absent from /proc/<pid>/environ of every server process")
        on_disk = lab.files_containing(flag)
        t.check(on_disk == [], "flag in no file outside /tmp", str(on_disk))

        t.section("exploit (solve.py drives the admin bot end to end)")
        code, result, raw = lab.solve()
        t.check(code == 0 and result == {"main": flag}, "solve.py prints the exact flag",
                f"exit {code}: {raw.stdout} {raw.stderr}")
        # The exploit stayed inside the lab: a fresh member still cannot reach the dashboard.
        after = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "baseline").stdout)
        t.check(after["dashboard_status"] == 403 and after["flag_seen_on"] == [],
                "a different member still cannot reach the flag after the exploit")

        t.section("guiding question answers")
        view = lab.django("from django.urls import resolve;"
                          "print(resolve('/promote/').func.__name__)").stdout.strip()
        method_status = lab.django(
            "from django.test import Client; from django.contrib.auth import get_user_model;"
            "U=get_user_model(); c=Client(); c.force_login(U.objects.get(username='admin'));"
            "print(c.get('/promote/?user=jordan').status_code)").stdout.strip()
        method = "GET" if method_status in ("200", "302") else None
        labtest.check_answers(stage, {0: view, 1: method, 2: base["dashboard_status"]}, t)

        time.sleep(3)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}
    original = labtest.patched_copy(LAB)
    res = json.loads(labtest.run_in_image(lab.image, original, TESTS / "fixcheck.py", env=env,
                                          name="ctf-profile-fixcheck").stdout)
    shutil.rmtree(original.parent)
    t.check(res["flag_obtained"]["csrf get"], "control: unpatched source is exploitable")
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = json.loads(labtest.run_in_image(lab.image, app, TESTS / "fixcheck.py", env=env,
                                              name="ctf-profile-fixcheck").stdout)
        shutil.rmtree(app.parent)
        obtained = res["flag_obtained"]["csrf get"]
        if option["correct"]:
            t.check(not obtained and res["admin_panel_works"] and res["admin_can_promote"],
                    f"option {i} (correct) blocks the exploit and admin use still works",
                    json.dumps(res))
        else:
            t.check(obtained and res["admin_panel_works"],
                    f"option {i} (wrong) is still exploitable", json.dumps(res))

    leftovers = labtest.list_ctf_resources(lab.project) + \
        labtest.list_ctf_resources(lab.network)
    t.check(leftovers == [], "no test containers or networks left", str(leftovers))

    print("\nMeasurements:")
    for key, value in measurements.items():
        print(f"  {key}: {value}")
    return t.summary()


if __name__ == "__main__":
    sys.exit(main())
