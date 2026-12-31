#!/usr/bin/env python3
"""End-to-end test for lab 12 (Graph). Standard library only; needs Docker and `patch`.

    python3 labs/graph/tests/test_lab.py

Builds the image, starts the lab the way the spawner does (project ctf-graph-t9301 on an
internal network ctf-team-9301), checks it, runs solve.py, checks every fix option, prints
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
    lab = labtest.LabInstance(LAB, team_id=9301, port=20131)
    flag = lab.flags["main"]

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stage = meta["stages"][0]

    t.section("image")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("notes/schema.py" in files and "manage.py" in files, "lab source is in the image")
    versions = labtest.run(["docker", "run", "--rm", "--name", "ctf-graph-versions",
                            "--network", "none", "--entrypoint", "python", lab.image, "-c",
                            "import sys; from importlib.metadata import version as v;"
                            " print(sys.version.split()[0], v('django'), v('graphene-django'))"]
                           ).stdout.split()
    t.check(versions[0].startswith("3.14") and versions[1:] == ["6.0.6", "2.16.0"],
            "Python 3.14, Django 6.0.6, graphene-django 2.16.0", str(versions))

    measurements = {"image_size_mb": round(lab.image_size_mb(), 1)}
    try:
        t.section("start like the spawner")
        lab.down()  # leftovers from an interrupted run
        # Like the spawner: internal team network with the host address inhibited, --pull never.
        labtest.run(["docker", "network", "create", "--internal", "-o",
                     "com.docker.network.bridge.inhibit_ipv4=true", lab.network])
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
        r = lab.run_helper(TESTS / "probe.py", lab.url, "baseline")
        base = json.loads(r.stdout)
        t.check(base["healthz"] == [200, "ok"], "GET /healthz returns 200 ok")
        t.check(base["index_status"] == 200 and base["page_query"]["status"] == 200
                and base["page_query"]["count"] == 4,
                "the page's own query returns the 4 public notes", str(base["page_query"]))
        t.check(base["flag_seen_on"] == [], "flag not visible without the exploit",
                str(base["flag_seen_on"]))
        t.check(base["private_note_by_id"] is None, "note(id) does not return a private note")
        t.check(base["post_without_csrf"] == 403, "POST without CSRF token is refused")
        t.check(base["graphiql_status"] == 200 and base["graphiql_external"] == [],
                "GraphiQL console is served with no external URLs", str(base["graphiql_external"]))
        t.check(len(base["graphiql_assets"]) == 7
                and all(s == 200 and n > 1000 for s, n in base["graphiql_assets"].values()),
                "all 7 console assets are served by the lab", str(base["graphiql_assets"]))
        t.check(all(s in (404, 405) for s in base["other_paths"].values()),
                "no admin, static, debug or file paths", str(base["other_paths"]))
        t.check(base["debug_markers"] == [], "no debug output on any page")
        t.check(set(base["cookies"]) <= {"graph_session", "graph_csrf"}
                and "graph_csrf" in base["cookies"],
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

        t.section("exploit")
        code, result, raw = lab.solve()
        t.check(code == 0 and result == {"main": flag}, "solve.py prints the exact flag",
                f"exit {code}: {raw.stdout} {raw.stderr}")

        t.section("guiding question answers")
        model_field = lab.django("from notes.models import Note;"
                                 "print(Note._meta.get_field('is_private').name)").stdout.strip()
        q1 = stage["questions"][0]
        for answer in q1["answers"]:
            ok = (labtest.normalise(answer, "identifier") in
                  {labtest.normalise(model_field, "identifier")}
                  | {labtest.normalise(f, "identifier") for f in base["note_fields"]})
            t.check(ok and "isPrivate" in base["note_fields"],
                    f"Q1 accepted answer {answer!r} names the privacy field "
                    f"(GraphQL {base['note_fields']}, model {model_field!r})")
        notes_field = "notes" if "notes" in base["user_fields"] else None
        labtest.check_answers({"questions": stage["questions"][1:]},
                              {0: notes_field, 1: base["page_query"]["first_owner_id"]}, t)

        time.sleep(5)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (each diff applied to a copy, exploit retried in the image)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}
    original = labtest.patched_copy(LAB)
    res = json.loads(labtest.run_in_image(lab.image, original, TESTS / "fixcheck.py", env=env,
                                          name="ctf-graph-fixcheck").stdout)
    shutil.rmtree(original.parent)
    t.check(all(v for k, v in res["flag_obtained"].items() if k != "honest publicNotes")
            and not res["flag_obtained"]["honest publicNotes"],
            "control: unpatched source is exploitable by every path", json.dumps(res))
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = json.loads(labtest.run_in_image(lab.image, app, TESTS / "fixcheck.py", env=env,
                                              name="ctf-graph-fixcheck").stdout)
        shutil.rmtree(app.parent)
        got = [k for k, v in res["flag_obtained"].items() if v]
        works = res["normal_query_works"] and res["index_status"] == 200
        if option["correct"]:
            t.check(got == [] and works,
                    f"option {i} (correct) blocks every attempt and the app still works",
                    json.dumps(res))
        else:
            t.check(bool(got) and "honest publicNotes" not in got and works,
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
