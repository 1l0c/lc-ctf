#!/usr/bin/env python3
"""End-to-end test for lab 11 (Dependency). Standard library only; needs Docker and `patch`.

    python3 labs/dependency/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-dependency-t9111 on an
internal network ctf-team-9111), checks it, runs solve.py, checks every fix option, prints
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
    lab = labtest.LabInstance(LAB, team_id=9111, port=20111)
    flag = lab.flags["main"]

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stage = meta["stages"][0]
    advisories = meta.get("advisories", [])
    t.check(len(advisories) >= 1, "an advisory is present for the advisory viewer", str(len(advisories)))
    t.check(any(a.get("package") == "acme-auth" for a in advisories),
            "the advisory is for acme-auth")

    t.section("image")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("billing/views.py" in files and "manage.py" in files, "lab source is in the image")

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
        t.check(base["login_redirect_path"] == "/dashboard/",
                "signing in as the viewer reaches the dashboard", base["login_redirect_path"])
        t.check(base["flag_seen_on"] == [] and base["viewer_dashboard_shows_flag"] is False,
                "flag not visible to the viewer or on any normal page", str(base["flag_seen_on"]))
        t.check(base["viewer_sees_locked"], "the viewer sees the secrets section locked")
        t.check(base["debug_markers"] == [], "no debug output on any page", str(base["debug_markers"]))
        t.check(base["post_without_csrf"] == 403, "POST without CSRF token is refused")
        t.check(all(s in (404, 405) for s in base["other_paths"].values()),
                "no admin, static, media or file paths", str(base["other_paths"]))
        t.check(set(base["cookies_after_login"]) <= {"dependency_session", "dependency_csrf",
                                                     "dependency_token"}
                and "dependency_token" in base["cookies_after_login"],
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
                "solve.py forges an unsigned token and prints the exact flag",
                f"exit {code}: {raw.stdout} {raw.stderr}")

        t.section("guiding question answers")
        version = lab.django("import acme_auth;print(acme_auth.__version__)").stdout.strip()
        t.check(version == "1.4.0", "the running lab installs acme-auth 1.4.0", version)
        labtest.check_answers(stage, {0: "verify", 1: version, 2: base["viewer_role"]}, t)

        time.sleep(5)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}
    original = labtest.patched_copy(LAB)
    res = json.loads(labtest.run_in_image(lab.image, original, TESTS / "fixcheck.py", env=env,
                                          name="ctf-dependency-fixcheck").stdout)
    shutil.rmtree(original.parent)
    t.check(res["flag_obtained"]["forged admin (empty signature)"],
            "control: unpatched source is exploitable", json.dumps(res))
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = json.loads(labtest.run_in_image(lab.image, app, TESTS / "fixcheck.py", env=env,
                                              name="ctf-dependency-fixcheck").stdout)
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
