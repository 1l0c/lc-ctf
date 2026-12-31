#!/usr/bin/env python3
"""End-to-end test for lab 22 (Audit log). Standard library only; needs Docker and `patch`.

    python3 labs/audit-log/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-audit-log-t9201 on an
internal network ctf-team-9201), checks it, runs solve.py, checks every fix option, prints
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

# Names of the local variables passed to the log call that writes the reset link.
LOGGED_NAMES = r"""
import ast
tree = ast.parse(open('accounts/views.py').read())
view = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == 'forgot_password')
names = []
for node in ast.walk(view):
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and getattr(node.func.value, 'id', None) == 'audit'
            and isinstance(node.args[0], ast.Constant) and 'link=' in node.args[0].value):
        names += [a.id for a in node.args[1:] if isinstance(a, ast.Name)]
print(' '.join(names))
"""


def main():
    t = labtest.Checker()
    lab = labtest.LabInstance(LAB, team_id=9201, port=20121)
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
        base = json.loads(r.stdout or "{}") if r.returncode == 0 else {}
        t.check(bool(base), "probe ran", r.stderr[-2000:])
        t.check(base.get("healthz") == [200, "ok"], "GET /healthz returns 200 ok")
        t.check(base.get("flag_seen_on") == [], "flag not visible on any page without the exploit",
                str(base.get("flag_seen_on")))
        t.check(base.get("index") == [200, "/"], "home page loads")
        t.check(not any(link.startswith("/ops") for link in
                        base.get("links_on_home", []) + base["visitor_login"]["links"]),
                "the log viewer is not linked from the UI")
        t.check(base.get("account_anonymous") == "/login/", "account page needs a sign-in")
        t.check(base["visitor_login"]["final_path"] == "/account/"
                and base["visitor_login"]["own_note"],
                "the guest account signs in and sees its own note")
        t.check(base["admin_wrong_password"]["refused"], "a wrong admin password is refused")
        t.check(base["reset_replies"] == {"visitor": ["/login/", True],
                                          "nobody-here": ["/login/", True]},
                "reset requests get the same answer for existing and unknown accounts",
                str(base["reset_replies"]))
        t.check(base["bad_token"] == {"final_path": "/password-reset/", "refused": True}
                and base["no_token"] == "/password-reset/", "an invalid or missing token is refused")
        t.check(base.get("old_priya_link") == "/password-reset/",
                "the used reset link in the seeded log no longer works")
        t.check(base.get("visitor_link", {}) == {"final_path": "/account/",
                                                 "signed_in_as": "visitor"}
                and base.get("visitor_link_reused") == "/password-reset/",
                "a fresh reset link signs its owner in, once", str(base.get("visitor_link")))
        t.check(base["log_status"] == 200 and not base["log_has_admin_link"]
                and base["log_has_priya_link"] and not base["log_mentions_nobody"],
                "log page is open; it has no admin link before the exploit")
        t.check(base["post_without_csrf"] == 403, "POST without CSRF token is refused")
        t.check(all(s in (404, 405) for s in base["other_paths"].values()),
                "no admin, static, media, debug or file paths", str(base["other_paths"]))
        t.check(base["debug_markers"] == [], "no debug output on any page")
        t.check(set(base["cookies"]) <= {"audit-log_session", "audit-log_csrf"}
                and "audit-log_csrf" in base["cookies"],
                "only lab-named cookies are set", str(base["cookies"]))

        t.section("flag not in the server environment, on disk or in the log")
        procs = lab.server_environ_leaks()
        t.check(len(procs) == 3, "Gunicorn master and 2 workers found", str(procs))
        t.check(procs and not any(p["leaks"] for p in procs),
                "CTF_FLAGS and the flag are absent from /proc/<pid>/environ of every server process")
        on_disk = lab.files_containing(flag)
        t.check(on_disk == [], "flag in no file outside /tmp", str(on_disk))
        in_tmp = lab.exec("grep", "-rlsF", flag, "/tmp").stdout.split()
        t.check(in_tmp == ["/tmp/accounts.sqlite3"], "under /tmp the flag is only in the database",
                str(in_tmp))

        t.section("exploit")
        code, result, raw = lab.solve()
        t.check(code == 0 and result == {"main": flag}, "solve.py prints the exact flag",
                f"exit {code}: {raw.stdout} {raw.stderr}")
        after = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "after").stdout)
        t.check(after == {"admin_link_logged": True, "admin_link_used": True, "flag_in_log": False},
                "the admin link came from the log and was used", str(after))

        t.section("guiding question answers")
        view = lab.django("from django.urls import resolve;"
                          "print(resolve('/ops/logs/').func.__name__)").stdout.strip()
        logged = lab.exec("python", "-c", LOGGED_NAMES).stdout.split()
        t.check(logged == ["reset_url"] and after["admin_link_logged"],
                "the log call writes one variable, and the link really is in the log", str(logged))
        lengths = set(base.get("visitor_token_lengths") or [])
        t.check(len(lengths) == 1, "visitor token length measured from the log", str(lengths))
        labtest.check_answers(stage, {0: view, 1: logged[0] if len(logged) == 1 else None,
                                      2: lengths.pop() if len(lengths) == 1 else None}, t)

        time.sleep(5)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}
    original = labtest.patched_copy(LAB)
    res = json.loads(labtest.run_in_image(lab.image, original, TESTS / "fixcheck.py", env=env,
                                          name="ctf-audit-log-fixcheck").stdout)
    shutil.rmtree(original.parent)
    t.check(res["flag_obtained"]["anonymous reads the log"],
            "control: unpatched source is exploitable", json.dumps(res))
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = json.loads(labtest.run_in_image(lab.image, app, TESTS / "fixcheck.py", env=env,
                                              name="ctf-audit-log-fixcheck").stdout)
        shutil.rmtree(app.parent)
        got = [k for k, v in res["flag_obtained"].items() if v]
        works = (res["email_sent"] and res["emailed_link_works"] and res["emailed_link_single_use"]
                 and res["guest_login"] and res["staff_log_status"] == 200
                 and res["staff_log_records_reset"])
        if option["correct"]:
            t.check(got == [] and works,
                    f"option {i} (correct) blocks every attempt and the portal still works",
                    json.dumps(res))
        else:
            t.check(bool(got) and "guessed token (honest)" not in got and works,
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
