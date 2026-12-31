#!/usr/bin/env python3
"""End-to-end test for lab 4 (Sign up). Standard library only; needs Docker and `patch`.

    python3 labs/sign-up/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-sign-up-t9202 on an
internal network ctf-team-9202), checks it, runs solve.py, checks every fix option, prints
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

# Attributes of request.user tested by the `if` in the staff_area view.
STAFF_CHECK = r"""
import ast
tree = ast.parse(open('members/views.py').read())
view = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'staff_area')
attrs = [n.attr for i in ast.walk(view) if isinstance(i, ast.If) for n in ast.walk(i.test)
         if isinstance(n, ast.Attribute) and ast.unparse(n.value) == 'request.user']
print(' '.join(attrs))
"""


def main():
    t = labtest.Checker()
    lab = labtest.LabInstance(LAB, team_id=9202, port=20122)
    flag = lab.flags["main"]

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stage = meta["stages"][0]

    t.section("image")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("members/forms.py" in files and "manage.py" in files, "lab source is in the image")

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
        apps = lab.django("from django.conf import settings;"
                          "print(' '.join(settings.INSTALLED_APPS))").stdout.split()
        t.check("django.contrib.admin" not in apps, "Django admin is not installed", str(apps))

        t.section("normal use, before the exploit")
        r = lab.run_helper(TESTS / "probe.py", lab.url, "baseline")
        base = json.loads(r.stdout or "{}") if r.returncode == 0 else {}
        t.check(bool(base), "probe ran", r.stderr[-2000:])
        t.check(base.get("healthz") == [200, "ok"], "GET /healthz returns 200 ok")
        t.check(base.get("flag_seen_on") == [], "flag not visible on any page without the exploit",
                str(base.get("flag_seen_on")))
        t.check(base.get("index") == [200, "/"], "home page loads")
        t.check(base["signup_inputs"] == ["csrfmiddlewaretoken", "username", "password"],
                "the sign-up page renders only username and password", str(base["signup_inputs"]))
        t.check(base["staff_anonymous"] == "/login/" and base["talks_anonymous"] == "/login/",
                "staff area and programme need a sign-in")
        t.check(base["weak_password"]["refused"] and base["taken_username"],
                "weak passwords and taken usernames are refused")
        t.check(base["honest_signup"] == {"final_path": "/talks/", "signed_in": True, "talks": 4,
                                          "staff_link": False},
                "an honest sign-up signs in and shows the programme", str(base["honest_signup"]))
        t.check(base["staff_status_for_member"] == 403, "the staff area returns 403 to a member")
        t.check(base["login_again"] == "/talks/", "the new account can sign in again")
        t.check(base["admin_wrong_password"], "a wrong admin password is refused")
        t.check(base["post_without_csrf"] == 403, "POST without CSRF token is refused")
        t.check(all(s in (404, 405) for s in base["other_paths"].values()),
                "no admin, static, media, debug or file paths", str(base["other_paths"]))
        t.check(base["debug_markers"] == [], "no debug output on any page")
        t.check(set(base["cookies"]) <= {"sign-up_session", "sign-up_csrf"}
                and "sign-up_csrf" in base["cookies"],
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
        made = lab.django("from members.models import User;"
                          "u = User.objects.filter(username__startswith='solver-').get();"
                          "print(u.is_staff, u.is_superuser, u.password.startswith('pbkdf2_'))")
        t.check(made.stdout.split() == ["True", "False", "True"],
                "solve.py's account is staff (not superuser) with a hashed password",
                made.stdout + made.stderr)

        t.section("guiding question answers")
        checked = lab.exec("python", "-c", STAFF_CHECK).stdout.split()
        fields = lab.django("from members.forms import SignUpForm;"
                            "print(SignUpForm.Meta.fields)").stdout.strip()
        labtest.check_answers(stage, {0: checked[0] if checked == ["is_staff"] else None,
                                      1: fields, 2: base["honest_signup"]["talks"]}, t)

        time.sleep(5)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}
    original = labtest.patched_copy(LAB)
    res = json.loads(labtest.run_in_image(lab.image, original, TESTS / "fixcheck.py", env=env,
                                          name="ctf-sign-up-fixcheck").stdout)
    shutil.rmtree(original.parent)
    t.check(res["flag_obtained"]["is_staff=on"], "control: unpatched source is exploitable",
            json.dumps(res))
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = json.loads(labtest.run_in_image(lab.image, app, TESTS / "fixcheck.py", env=env,
                                              name="ctf-sign-up-fixcheck").stdout)
        shutil.rmtree(app.parent)
        got = [k for k, v in res["flag_obtained"].items() if v]
        works = (res["signup_works"] and res["password_hashed"]
                 and res["member_staff_status"] == 403 and res["admin_sees_flag"])
        if option["correct"]:
            t.check(got == [] and works,
                    f"option {i} (correct) blocks every attempt and sign-up still works",
                    json.dumps(res))
        else:
            t.check(bool(got) and "only shown fields (honest)" not in got and works,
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
