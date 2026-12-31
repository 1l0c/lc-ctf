#!/usr/bin/env python3
"""End-to-end test for lab 6 (Search). Standard library only; needs Docker and `patch`.

    python3 labs/search/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-search-t9303 on an
internal network ctf-team-9303), checks it, checks that nothing can be written, runs solve.py,
checks every fix option, prints measurements and removes every container and network it created.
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
INHIBIT = "com.docker.network.bridge.inhibit_ipv4"


def main():
    t = labtest.Checker()
    lab = labtest.LabInstance(LAB, team_id=9303, port=20133)
    flag = lab.flags["main"]

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stage = meta["stages"][0]

    t.section("image")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("catalog/views.py" in files and "manage.py" in files, "lab source is in the image")

    measurements = {"image_size_mb": round(lab.image_size_mb(), 1)}
    try:
        t.section("start like the spawner")
        lab.down()  # leftovers from an interrupted run
        labtest.run(["docker", "network", "create", "--internal", "-o", f"{INHIBIT}=true",
                     lab.network])
        start = time.monotonic()
        labtest.run(lab.compose + ["up", "-d", "--no-build", "--pull", "never", "--wait"],
                    env=lab.env(), timeout=180)
        measurements["up_to_healthy_s"] = round(time.monotonic() - start, 2)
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
        base = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "baseline").stdout)
        s = base["searches"]
        t.check(base["healthz"] == [200, "ok"], "GET /healthz returns 200 ok")
        t.check(base["index_status"] == 200 and len(base["all_products"]) == 14,
                "the empty search lists all 14 products")
        t.check(s["stap"]["names"] == ["Stapler", "Staples, box of 5000"],
                "searching 'stap' finds the two staple products", str(s["stap"]))
        t.check(len(s["s"]["names"]) > 5 and s["desk"]["names"] == ["Desk lamp", "Standing desk converter"],
                "searches for words starting with s work (no % placeholder breakage)",
                str(s["s"]) + str(s["desk"]))
        t.check(s["%"]["names"] and s["_"]["names"] and s["%s"]["names"] == s["s"]["names"]
                and s["100%"]["names"] == [] and s["nothing-like-this"]["names"] == [],
                "searches containing % and _ behave like LIKE wildcards, no error")
        t.check(all(v["status"] == 200 for v in s.values()),
                "no search returns a server error, including quotes", str(s))
        t.check(s["Visitor's"]["error"] is not None and s['"']["error"] is None,
                "a single quote breaks the query and shows the friendly error")
        t.check(base["flag_seen_on"] == [] and base["giftcard_on_any_page"] == [],
                "no page shows a gift card or the flag without the exploit",
                str(base["flag_seen_on"]) + str(base["giftcard_on_any_page"]))
        t.check(all(v in (404, 405) for v in base["other_paths"].values()),
                "no admin, static, debug or file paths", str(base["other_paths"]))
        t.check(base["debug_markers"] == [], "no debug output on any page")
        t.check(set(base["cookies"]) <= {"search_session", "search_csrf"},
                "only lab-named cookies are set", str(base["cookies"]))

        t.section("flag not in the server environment or on disk")
        procs = lab.server_environ_leaks()
        t.check(len(procs) == 3, "Gunicorn master and 2 workers found", str(procs))
        t.check(procs and not any(p["leaks"] for p in procs),
                "CTF_FLAGS and the flag are absent from /proc/<pid>/environ of every server process")
        on_disk = lab.files_containing(flag)
        t.check(on_disk == [], "flag in no file outside /tmp", str(on_disk))
        logs = labtest.run(["docker", "logs", lab.container()]).stdout
        t.check(flag not in logs, "flag not in the container log")

        t.section("through the bug: discovery, and nothing can be written")
        obs = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "observe").stdout)
        t.check("catalog_giftcard" in obs["sqlite_master"] and obs["giftcard_sql_shown"],
                "sqlite_master lists catalog_giftcard and its CREATE TABLE",
                str(obs["sqlite_master"]))
        t.check(all(r["status"] == 200 and r["error"] for r in obs["write_attempts"].values())
                and obs["products_after"] == 14,
                "stacked statements are refused and the products are unchanged",
                str(obs["write_attempts"]))
        t.check(obs["huge_value"]["error"] and obs["healthz_after"] == 200,
                "a 100 MB value is refused and the app stays up", str(obs["huge_value"]))
        r = labtest.run(["docker", "exec", "-i", lab.container(), "python", "-"],
                        input=(TESTS / "writecheck.py").read_text())
        wc = json.loads(r.stdout)
        t.check(wc["mode"] == "0o444"
                and all("readonly" in wc[k] for k in ("delete", "update", "drop"))
                and wc["products"] == 14 and wc["gift_cards"] == 4,
                "database file is read-only: even direct writes as the server user fail", str(wc))

        t.section("exploit")
        code, result, raw = lab.solve()
        t.check(code == 0 and result == {"main": flag}, "solve.py prints the exact flag",
                f"exit {code}: {raw.stdout} {raw.stderr}")

        t.section("guiding question answers")
        param = "q" if base["form_fields"] == ["q"] and s["stap"]["names"] != \
            base["all_products"] else None
        n_columns = len(s["stap"]["headers"])
        db_table = lab.django("from catalog.models import GiftCard;"
                              "print(GiftCard._meta.db_table)").stdout.strip()
        hidden = [n for n in obs["sqlite_master"]
                  if n not in ("catalog_product", "sqlite_sequence")
                  and not n.startswith(("django_", "sqlite_autoindex"))]
        table = hidden[0] if hidden == [db_table] else None
        labtest.check_answers(stage, {0: param, 1: n_columns, 2: table}, t)

        time.sleep(5)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}

    def fixcheck(diff):
        app = labtest.patched_copy(LAB, diff)
        try:
            return json.loads(labtest.run_in_image(lab.image, app, TESTS / "fixcheck.py",
                                                   env=env, name="ctf-search-fixcheck").stdout)
        finally:
            shutil.rmtree(app.parent)

    res = fixcheck(None)
    got = [k for k, v in res["flag_obtained"].items() if v]
    t.check(set(got) == {"union select", "union all select", "comment between keywords",
                         "short payload"} and res["data_unchanged"],
            "control: unpatched source is exploitable and stays read-only", json.dumps(res))
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        res = fixcheck(option["diff"])
        got = [k for k, v in res["flag_obtained"].items() if v]
        works = (res["normal_search_works"] and res["data_unchanged"]
                 and all(v == 200 for v in res["odd_input_statuses"].values()))
        if option["correct"]:
            t.check(got == [] and works,
                    f"option {i} (correct) blocks every attempt and search still works",
                    json.dumps(res))
        else:
            t.check(bool(got) and "honest search" not in got and works,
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
