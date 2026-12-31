#!/usr/bin/env python3
"""End-to-end test for lab 5 (Filter). Standard library only; needs Docker and `patch`.

    python3 labs/filter/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-filter-t9105 on an
internal network ctf-team-9105), checks it, runs solve.py, checks every fix option, prints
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
    lab = labtest.LabInstance(LAB, team_id=9105, port=20105)
    flag = lab.flags["main"]

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stage = meta["stages"][0]

    t.section("image")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("newsroom/views.py" in files and "manage.py" in files, "lab source is in the image")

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
        t.check(base["index_status"] == 200 and base["cards"] == 7, "list shows all 7 releases")
        t.check(base["finance"] == [200, 2] and base["search"] == [200, 1],
                "team and title filters work", f"{base['finance']} {base['search']}")
        t.check(base["bad_field"] == [200, 0] and base["bad_lookup"] == [200, 0]
                and base["bad_regex"] == [200, 0], "invalid filters give a normal page, no 500",
                str([base["bad_field"], base["bad_lookup"], base["bad_regex"]]))
        t.check(base["list_hides_code"] and base["no_code_in_any_page"],
                "the embargo code is not shown on any page")
        t.check(base["briefing_says_alphabet"], "the briefing page states the alphabet")
        t.check(base["wrong_code_rejected"], "a wrong code is rejected")
        t.check(base["post_without_csrf"] == 403, "POST without CSRF token is refused")
        t.check(all(s in (404, 405) for s in base["other_paths"].values()),
                "no admin, static, media, debug or file paths", str(base["other_paths"]))
        t.check(base["debug_markers"] == [], "no debug output on any page")
        t.check(set(base["cookies_after"]) <= {"filter_session", "filter_csrf"}
                and "filter_csrf" in base["cookies_after"],
                "only lab-named cookies are set", str(base["cookies_after"]))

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
        t.check(after == {"flag_on_wrong_code": False}, "the briefing still refuses a wrong code")

        t.section("guiding question answers")
        view = lab.django("from django.urls import resolve;"
                          "print(resolve('/').func.__name__)").stdout.strip()
        hidden = lab.django(
            "from newsroom.models import Release;"
            "print(' '.join(f.name for f in Release._meta.fields"
            " if f.name not in ('id','title','team','summary','published')))").stdout.split()
        t.check(hidden == ["embargo_code"], "embargo_code is the only unlisted Release field",
                str(hidden))
        labtest.check_answers(stage, {0: view, 1: hidden[0] if hidden else None,
                                      2: base["embargoed_id"]}, t)

        time.sleep(5)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}
    original = labtest.patched_copy(LAB)
    res = json.loads(labtest.run_in_image(lab.image, original, TESTS / "fixcheck.py", env=env,
                                          name="ctf-filter-fixcheck").stdout)
    shutil.rmtree(original.parent)
    t.check(res["flag_obtained"]["startswith"], "control: unpatched source is exploitable")
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = json.loads(labtest.run_in_image(lab.image, app, TESTS / "fixcheck.py", env=env,
                                              name="ctf-filter-fixcheck").stdout)
        shutil.rmtree(app.parent)
        got = [k for k, v in res["flag_obtained"].items() if v]
        works = (res["list_status"] == 200 and res["cards"] == 7 and res["finance_cards"] == 2
                 and res["search_cards"] == 1 and res["unknown_param_status"] == 200
                 and res["briefing_with_real_code"] and res["briefing_wrong_code"])
        if option["correct"]:
            t.check(got == [] and works,
                    f"option {i} (correct) blocks every attempt and the app still works",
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
