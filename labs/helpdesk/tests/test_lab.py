#!/usr/bin/env python3
"""End-to-end test for lab 23 (Helpdesk), a three-stage chain. Standard library only; needs
Docker and `patch`.

    python3 labs/helpdesk/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-helpdesk-t9123 on an
internal network ctf-team-9123), checks normal use, runs solve.py for all three stages,
verifies the chain gates each stage behind the previous one, checks every fix option of every
fix, prints measurements and removes every container and network it created.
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
TEAM_ID, PORT = 9123, 20123


def main():
    t = labtest.Checker()
    flags = {"stage1": labtest.random_flag(), "stage2": labtest.random_flag(),
             "stage3": labtest.random_flag()}
    lab = labtest.LabInstance(LAB, team_id=TEAM_ID, port=PORT, flags=flags)

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stages = {s["key"]: s for s in meta["stages"]}
    t.check(list(stages) == ["stage1", "stage2", "stage3"], "three stages in order",
            str(list(stages)))
    t.check(meta["format"] == "chained" and meta["lifetime_minutes"] == 30,
            "chained lab with a 30-minute lifetime")
    t.check(all(len(s.get("questions", [])) == 0 for s in meta["stages"]),
            "a chained lab has no guiding questions")
    t.check(all(len(s.get("fixes", [])) == 1 for s in meta["stages"]),
            "one fix per stage (one per vulnerability)")

    t.section("image")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("helpdesk/views.py" in files and "manage.py" in files, "lab source is in the image")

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
        apps = lab.django("from django.conf import settings;"
                          "print(' '.join(settings.INSTALLED_APPS))").stdout.split()
        t.check("django.contrib.admin" not in apps, "Django admin is not installed", str(apps))

        t.section("normal use, before any stage")
        r = lab.run_helper(TESTS / "probe.py", lab.url, "baseline")
        base = json.loads(r.stdout or "{}") if r.returncode == 0 else {}
        t.check(bool(base), "probe ran", r.stderr[-2000:])
        t.check(base.get("healthz") == [200, "ok"], "GET /healthz returns 200 ok")
        t.check(base.get("index", [None])[0] == 200, "home page loads")
        t.check(base.get("flag_seen_on") == [], "no flag is visible before any stage",
                str(base.get("flag_seen_on")))
        t.check(all(v[0] == 302 and v[1].startswith("/login/")
                    for v in base["anonymous"].values()),
                "every private page sends an anonymous visitor to sign in", str(base["anonymous"]))
        t.check(base["log_status"] == 200 and base["log_has_reset_token"]
                and base["log_reset_user"] == "mwillis",
                "the request log is open and leaks a customer's reset link", str(base["log_status"]))
        t.check(not any(link.startswith("/ops") for link in base["links_on_home"]),
                "the log viewer is not linked from the UI")
        t.check(base["post_without_csrf"] == 403, "POST without CSRF token is refused")
        t.check(all(s in (404, 405) for s in base["other_paths"].values()),
                "no admin, static, media, debug or file paths", str(base["other_paths"]))
        t.check(base["debug_markers"] == [], "no debug output on any page")
        t.check(set(base["cookies"]) <= {"helpdesk_session", "helpdesk_csrf"},
                "only lab-named cookies are set", str(base["cookies"]))

        t.section("flags not in the server environment or on disk")
        procs = lab.server_environ_leaks()
        t.check(len(procs) == 3, "Gunicorn master and 2 workers found", str(procs))
        t.check(procs and not any(p["leaks"] for p in procs),
                "CTF_FLAGS and the stage-1 flag are absent from every server process environ")
        for key, flag in flags.items():
            on_disk = lab.files_containing(flag)
            t.check(on_disk == [], f"{key} flag in no file outside /tmp", str(on_disk))
            in_tmp = lab.exec("grep", "-rlsF", flag, "/tmp").stdout.split()
            t.check(in_tmp == ["/tmp/helpdesk.sqlite3"],
                    f"under /tmp the {key} flag is only in the database", str(in_tmp))

        t.section("exploit: solve.py runs the whole chain")
        code, result, raw = lab.solve()
        t.check(code == 0 and result == flags, "solve.py prints the exact flag for all 3 stages",
                f"exit {code}: {raw.stdout} {raw.stderr}")

        t.section("the chain cannot be skipped")
        # Re-seed in place (fresh reset token, customer account restored) for a clean walk.
        reseed = lab.exec("python", "manage.py", "seed",
                          env={"CTF_FLAGS": json.dumps(flags), "DJANGO_SECRET_KEY": "test"})
        t.check(reseed.returncode == 0, "re-seeded the instance for the gating walk", reseed.stderr)
        g = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "gating").stdout)
        t.check(g["stage1_flag_on_dashboard"] == flags["stage1"],
                "stage 1: the reset link from the log reveals the dashboard flag", str(g))
        t.check(g["stage2_flag_via_idor"] == flags["stage2"],
                "stage 2: only the signed-in customer can IDOR the staff ticket", str(g))
        t.check(g["console_before_escalation"] == 403 and not g["console_flag_before"],
                "stage 3 is gated: a plain customer cannot open the console", str(g))
        t.check(g["console_after_escalation"] == 200
                and g["stage3_flag_on_console"] == flags["stage3"],
                "stage 3: mass assignment opens the console and its flag", str(g))

        time.sleep(5)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, that stage's exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps(flags), "DJANGO_SECRET_KEY": "test"}
    counter = 0

    def run_fixcheck(app_dir):
        nonlocal counter
        counter += 1
        out = labtest.run_in_image(lab.image, app_dir, TESTS / "fixcheck.py", env=env,
                                   name=f"ctf-helpdesk-fixcheck-{counter}").stdout
        return json.loads(out)

    original = labtest.patched_copy(LAB)
    control = run_fixcheck(original)
    shutil.rmtree(original.parent)
    for key in ("stage1", "stage2", "stage3"):
        exploitable = [k for k, v in control[key]["exploits"].items() if v and "honest" not in k]
        t.check(bool(exploitable) and control[key]["works"],
                f"control: unpatched {key} is exploitable", json.dumps(control[key]))

    for key in ("stage1", "stage2", "stage3"):
        options = stages[key]["fixes"][0]["options"]
        for i, option in enumerate(options, 1):
            app = labtest.patched_copy(LAB, option["diff"])
            res = run_fixcheck(app)
            shutil.rmtree(app.parent)
            sub = res[key]
            got = [k for k, v in sub["exploits"].items() if v and "honest" not in k]
            leaked_honest = [k for k, v in sub["exploits"].items() if v and "honest" in k]
            if option["correct"]:
                t.check(got == [] and sub["works"] and not leaked_honest,
                        f"{key} option {i} (correct) blocks every attempt and the app still works",
                        json.dumps(sub))
            else:
                t.check(bool(got) and sub["works"] and not leaked_honest,
                        f"{key} option {i} (wrong) is still exploitable: {', '.join(got)}",
                        json.dumps(sub))

    leftovers = labtest.list_ctf_resources(lab.project) + \
        labtest.list_ctf_resources(lab.network)
    t.check(leftovers == [], "no test containers or networks left", str(leftovers))

    print("\nMeasurements:")
    for key, value in measurements.items():
        print(f"  {key}: {value}")
    return t.summary()


if __name__ == "__main__":
    sys.exit(main())
