#!/usr/bin/env python3
"""End-to-end test for lab 10 (Fail open). Standard library only; needs Docker and `patch`.

    python3 labs/fail-open/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-fail-open-t9203 on an
internal network ctf-team-9203), checks it, runs solve.py, checks every fix option, prints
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

# The function that calls signing.loads, and the exception class its handler catches.
TOKEN_CHECK = r"""
import ast
tree = ast.parse(open('dashboard/access.py').read())
for fn in tree.body:
    if isinstance(fn, ast.FunctionDef) and 'signing.loads' in ast.unparse(fn):
        handlers = [h for h in ast.walk(fn) if isinstance(h, ast.ExceptHandler)]
        print(fn.name, ' '.join(ast.unparse(h.type) for h in handlers))
"""


def main():
    t = labtest.Checker()
    lab = labtest.LabInstance(LAB, team_id=9203, port=20123)
    flag = lab.flags["main"]

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stage = meta["stages"][0]

    t.section("image")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("dashboard/access.py" in files and "manage.py" in files, "lab source is in the image")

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
        t.check(base["first_visit"] == 200 and base["overview_with_token"] == 200
                and base["services"] == 5, "the overview loads with the issued token")
        t.check(base["set_cookie_names"] == ["fail-open_access"]
                and not base["reissued_when_present"],
                "only the lab-named access cookie is set, once", str(base["set_cookie_names"]))
        t.check(not base["cookie_httponly"], "the access cookie is not HttpOnly (editable)")
        t.check(base["token_claims"] == {"sub": "visitor", "role": "user"},
                "visitors get a user token", str(base["token_claims"]))
        t.check(base["manage_with_user_token"] == 403 and base["manage_no cookie"] == 403
                and base["manage_empty cookie"] == 403,
                "the administration page refuses user, missing and empty tokens")
        t.check(all(s in (404, 405) for s in base["other_paths"].values()),
                "no admin, static, media, debug or file paths", str(base["other_paths"]))
        t.check(base["debug_markers"] == [], "no debug output on any page")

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
        found = lab.exec("python", "-c", TOKEN_CHECK).stdout.split()
        t.check(len(found) == 2, "one function parses the token, with one except clause",
                str(found))
        labtest.check_answers(stage, {0: found[0] if len(found) == 2 else None,
                                      1: found[1] if len(found) == 2 else None,
                                      2: base["manage_with_user_token"]}, t)

        time.sleep(5)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}
    original = labtest.patched_copy(LAB)
    res = json.loads(labtest.run_in_image(lab.image, original, TESTS / "fixcheck.py", env=env,
                                          name="ctf-fail-open-fixcheck").stdout)
    shutil.rmtree(original.parent)
    t.check(res["flag_obtained"]["one character appended"],
            "control: unpatched source is exploitable", json.dumps(res))
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = json.loads(labtest.run_in_image(lab.image, app, TESTS / "fixcheck.py", env=env,
                                              name="ctf-fail-open-fixcheck").stdout)
        shutil.rmtree(app.parent)
        got = [k for k, v in res["flag_obtained"].items() if v]
        works = (res["visitor_gets_token"] and res["overview_with_user_token"] == 200
                 and res["manage_with_user_token"] == 403 and res["admin_token_sees_flag"])
        if option["correct"]:
            t.check(got == [] and works and set(res["status"].values()) == {403},
                    f"option {i} (correct) answers 403 to every attempt, blocks every attempt and the dashboard still works",
                    json.dumps(res))
        else:
            t.check(bool(got) and "valid user token (honest)" not in got and works,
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
