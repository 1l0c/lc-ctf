#!/usr/bin/env python3
"""End-to-end test for lab 7 (Downloads). Standard library only; needs Docker and `patch`.

    python3 labs/downloads/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-downloads-t9103 on an
internal network ctf-team-9103), checks it, runs solve.py, checks every fix option, prints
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
TEAM_ID, PORT = 9103, 20103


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
    t.check("documents/views.py" in files and "manage.py" in files, "lab source is in the image")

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
        t.check(base["index_status"] == 200 and len(base["links"]) == 4,
                "the documents page lists 4 documents", str(base["links"]))
        t.check(all(d[0] == 200 and d[1] > 0 for d in base["downloads"].values()),
                "every listed document downloads", str(base["downloads"]))
        t.check(all(s in (404, 500) for s in base["errors"].values())
                and list(base["errors"].values()).count(500) <= 1,
                "missing files, folders and bad names are refused", str(base["errors"]))
        t.check(all(s == 404 for s in base["other_paths"].values()),
                "no admin, static, media, debug or file paths", str(base["other_paths"]))
        t.check(base["debug_markers"] == [], "no debug output on any page")
        t.check(base["cookies"] == [], "no cookies are set", str(base["cookies"]))

        t.section("flag not in the server environment or on disk")
        procs = lab.server_environ_leaks()
        t.check(len(procs) == 3, "Gunicorn master and 2 workers found", str(procs))
        t.check(procs and not any(p["leaks"] for p in procs),
                "CTF_FLAGS and the flag are absent from /proc/<pid>/environ of every server process")
        on_disk = lab.files_containing(flag)
        t.check(on_disk == [], "flag in no file outside /tmp", str(on_disk))
        in_tmp = lab.exec("grep", "-rlsF", flag, "/tmp").stdout.split()
        t.check(in_tmp == ["/tmp/storage/internal/flag.txt"],
                "under /tmp the flag is only in /tmp/storage/internal/flag.txt", str(in_tmp))

        t.section("what the bug can reach besides the flag file")
        leaks = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "leaks").stdout)
        t.check("/proc/self/environ" in leaks["read"] and "/etc/passwd" in leaks["read"],
                "the bug reads arbitrary files (control)", str(sorted(leaks["read"]))[:300])
        t.check(leaks["flag_in"] == [] and leaks["ctf_flags_in"] == [],
                "no /proc environ, cmdline, database or source file holds the flag or CTF_FLAGS",
                str(leaks["flag_in"] + leaks["ctf_flags_in"]))
        # Body length per readable /proc/<pid>/environ. Procfs reports size 0, so Django sends
        # Content-Length: 0 and Gunicorn truncates the body: these come back empty.
        measurements["proc_environ_bytes_over_http"] = {
            n: size for n, size in sorted(leaks["read"].items()) if n.endswith("/environ")}
        measurements["secret_key_visible_in"] = leaks["secret_key_in"]
        hc = cfg["Config"]["Healthcheck"]
        t.check(hc["Test"][:4] == ["CMD", "/usr/bin/env", "-u", "CTF_FLAGS"]
                and hc["Interval"] == 3600 * 10**9,
                "healthcheck drops CTF_FLAGS and runs hourly once healthy", str(hc))
        plain = lab.exec("python", "-c", "import os; print('CTF_FLAGS' in os.environ)").stdout
        stripped = lab.exec(*hc["Test"][1:5], "-c",
                            "import os; print('CTF_FLAGS' in os.environ)").stdout
        t.check(plain.strip() == "True" and stripped.strip() == "False",
                "a docker exec process has CTF_FLAGS, the healthcheck command does not",
                f"plain={plain!r} healthcheck={stripped!r}")
        before = len(json.loads(labtest.run(["docker", "inspect", lab.container()]).stdout)[0]
                     ["State"]["Health"]["Log"])
        time.sleep(4)
        after = len(json.loads(labtest.run(["docker", "inspect", lab.container()]).stdout)[0]
                    ["State"]["Health"]["Log"])
        t.check(after == before, "no further healthcheck processes once healthy",
                f"{before} -> {after}")

        t.section("exploit")
        code, result, raw = lab.solve()
        t.check(code == 0 and result == {"main": flag}, "solve.py prints the exact flag",
                f"exit {code}: {raw.stdout} {raw.stderr}")

        t.section("guiding question answers")
        t.check(leaks["flag_relative"] == flag and leaks["flag_absolute"] == flag,
                "both ../ and an absolute path reach the flag")
        view = lab.django("from django.urls import resolve;"
                          "print(resolve('/download/').func.__name__)").stdout.strip()
        joined = lab.django("import os; from django.conf import settings;"
                            "print(os.path.join(settings.DOCUMENTS_DIR, '../internal/flag.txt'),"
                            " os.path.join(settings.DOCUMENTS_DIR, '/etc/passwd'))").stdout.split()
        t.check(joined == ["/tmp/storage/documents/../internal/flag.txt", "/etc/passwd"],
                "os.path.join keeps ../ and drops the base for an absolute name", str(joined))
        uses_join = "os.path.join(settings.DOCUMENTS_DIR, name)" in \
            (LAB / "documents/views.py").read_text()
        labtest.check_answers(stage, {0: view, 1: "os.path.join" if uses_join else None,
                                      2: leaks["app_uid"]}, t)

        time.sleep(5)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}
    original = labtest.patched_copy(LAB)
    res = json.loads(labtest.run_in_image(lab.image, original, TESTS / "fixcheck.py", env=env,
                                          name="ctf-downloads-fixcheck").stdout)
    shutil.rmtree(original.parent)
    t.check(res["flag_obtained"]["../internal/flag.txt"] and res["flag_obtained"]["absolute path"]
            and not res["flag_obtained"]["staff-handbook.txt (honest)"],
            "control: unpatched source is exploitable", json.dumps(res))
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = json.loads(labtest.run_in_image(lab.image, app, TESTS / "fixcheck.py", env=env,
                                              name="ctf-downloads-fixcheck").stdout)
        shutil.rmtree(app.parent)
        got = [k for k, v in res["flag_obtained"].items() if v]
        works = res["index_status"] == 200 and res["documents_download"] and res["missing_is_404"]
        if option["correct"]:
            t.check(got == [] and works,
                    f"option {i} (correct) blocks every attempt and the page still works",
                    json.dumps(res))
        else:
            t.check(bool(got) and "staff-handbook.txt (honest)" not in got and works,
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
