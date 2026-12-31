#!/usr/bin/env python3
"""End-to-end test for lab 2 (Notes). Standard library only; needs Docker and `patch`.

    python3 labs/notes/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-notes-t9102 on an
internal network ctf-team-9102), checks it, runs solve.py, checks every fix option, prints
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
TEAM_ID, PORT = 9102, 20102


class _Only:
    """Forwards checks to a Checker, dropping labels that start with `skip`."""

    def __init__(self, checker, skip):
        self.checker, self.skip = checker, skip

    def check(self, condition, label, detail=""):
        if not label.startswith(self.skip):
            return self.checker.check(condition, label, detail)
        return True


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
    t.check("notes/views.py" in files and "manage.py" in files, "lab source is in the image")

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
        t.check(all(p == "/login/" for p in base["anonymous"].values()),
                "anonymous visitors are sent to the login page", str(base["anonymous"]))
        t.check(base["demo_hint_on_login"], "the demo account is shown on the login page")
        t.check(base["wrong_password_refused"] and base["admin_guess_refused"],
                "wrong passwords are refused")
        t.check(base["demo_login"] == "/", "the demo account signs in", base["demo_login"])
        t.check(sorted(base["list_titles"]) == ["Groceries", "Welcome to Notes"],
                "the list shows only the demo user's notes", str(base["list_titles"]))
        t.check(base["own_notes"] and all(v == [200, "demo"] for v in base["own_notes"].values()),
                "the demo user's own notes open", str(base["own_notes"]))
        t.check(base["create"]["shown"] and base["create"]["final_path"].startswith("/notes/"),
                "creating a note works", str(base["create"]))
        t.check(base["post_without_csrf"] == 403, "POST without CSRF token is refused")
        t.check(all(s == 404 for s in base["other_paths"].values()),
                "no admin, static, media, debug or file paths", str(base["other_paths"]))
        t.check(base["debug_markers"] == [], "no debug output on any page")
        t.check(set(base["cookies"]) <= {"notes_session", "notes_csrf"}
                and "notes_session" in base["cookies"],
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
        t.check(code == 0 and result == {"main": flag}, "solve.py prints the exact flag",
                f"exit {code}: {raw.stdout} {raw.stderr}")

        t.section("guiding question answers")
        scan = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "scan").stdout)
        owners = {v["owner"] for v in scan.values()}
        t.check({"admin", "alice", "bob"} <= owners,
                "as demo, every user's notes open by id (the bug)", str(scan))
        flagged = [int(pk) for pk, v in scan.items() if v["flag"]]
        t.check(len(flagged) == 1 and scan[str(flagged[0])]["owner"] == "admin"
                and scan[str(flagged[0])]["flag"] == flag,
                "exactly one note holds the flag and it is the admin's", str(flagged))
        admin_notes = lab.django("from notes.models import Note;"
                                 "print(*Note.objects.filter(owner__username='admin')"
                                 ".values_list('pk', flat=True))").stdout.split()
        t.check(admin_notes == [str(pk) for pk in flagged], "the admin has exactly that one note",
                str(admin_notes))
        view = lab.django("from django.urls import resolve;"
                          "print(resolve('/notes/5/').func.__name__)").stdout.strip()
        labtest.check_answers(stage, {0: view, 2: flagged[0] if flagged else None},
                              _Only(t, skip=("Q2 ", "question 2 ")))
        # Q2 accepts `owner` and `owner_id`: each must be a lookup that, added to the pk,
        # keeps the demo user's own note and hides the admin's note.
        for answer in stage["questions"][1]["answers"]:
            r = lab.django("from django.contrib.auth.models import User;"
                           "from notes.models import Note;"
                           "demo = User.objects.get(username='demo');"
                           f"key = {answer!r};"
                           "value = demo if key == 'owner' else demo.pk;"
                           f"print(Note.objects.filter(pk={flagged[0] if flagged else 0},"
                           " **{key: value}).exists(),"
                           " Note.objects.filter(owner=demo).filter(**{key: value}).count()"
                           " == Note.objects.filter(owner=demo).count())")
            t.check(r.stdout.split() == ["False", "True"],
                    f"Q2 accepted answer {answer!r} is a Note lookup that hides the admin's note",
                    r.stdout + r.stderr)

        time.sleep(5)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}
    original = labtest.patched_copy(LAB)
    res = json.loads(labtest.run_in_image(lab.image, original, TESTS / "fixcheck.py", env=env,
                                          name="ctf-notes-fixcheck").stdout)
    shutil.rmtree(original.parent)
    t.check(res["flag_obtained"]["admin's note by id"]
            and not res["flag_obtained"]["own note (honest)"],
            "control: unpatched source is exploitable", json.dumps(res))
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = json.loads(labtest.run_in_image(lab.image, app, TESTS / "fixcheck.py", env=env,
                                              name="ctf-notes-fixcheck").stdout)
        shutil.rmtree(app.parent)
        got = [k for k, v in res["flag_obtained"].items() if v]
        works = res["list_only_own"] and res["list_links_open"] and res["create_works"]
        if option["correct"]:
            t.check(got == [] and works,
                    f"option {i} (correct) blocks every attempt and the app still works",
                    json.dumps(res))
        else:
            t.check(bool(got) and "own note (honest)" not in got and works,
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
