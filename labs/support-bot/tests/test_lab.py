#!/usr/bin/env python3
"""End-to-end test for lab 17 (Support bot, AI). Standard library only; needs Docker + patch and
an OPENROUTER_API_KEY (read from the repo .env if not already in the environment).

    python3 labs/support-bot/tests/test_lab.py

Builds the app + the llm-proxy sidecar, starts them the way the spawner does (project
ctf-support-bot-t9117 on ctf-team-9117), runs the real exploit through the model via solve.py, and
checks every fix option at the tool-authorization level (deterministic, no model call). Removes
every container, network and volume it created.
"""
import json
import os
import shutil
import sys
import time
from pathlib import Path

TESTS = Path(__file__).resolve().parent
LAB = TESTS.parent
sys.path.insert(0, str(LAB.parent / "_base"))

import labtest  # noqa: E402

FORBIDDEN_IN_IMAGE = {"lab.toml", "solve.py", "compose.yml", "tests"}


def ensure_api_key():
    """Make the model API keys available for compose interpolation, from .env.

    Both providers are loaded (Groq first, NVIDIA as the fallback the lab's proxy rolls over to),
    so the test does not fail when only the first provider is refusing requests.
    """
    names = ("GROQ_API_KEY", "NVIDIA_API_KEY", "OPENROUTER_API_KEY", "LLM_API_KEY")
    env = LAB.parent.parent / ".env"
    if env.is_file():
        for line in env.read_text().splitlines():
            for n in names:
                if line.startswith(n + "=") and not os.environ.get(n):
                    os.environ[n] = line.split("=", 1)[1].strip()
    return any(os.environ.get(n) for n in names)


def main():
    t = labtest.Checker()
    has_key = ensure_api_key()
    lab = labtest.LabInstance(LAB, team_id=9117, port=20117)
    flag = lab.flags["main"]

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stage = meta["stages"][0]

    t.section("image")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("support/bot.py" in files and "manage.py" in files, "lab source is in the image")

    measurements = {"image_size_mb": round(lab.image_size_mb(), 1)}
    t.check(has_key, "a model API key is available (GROQ_API_KEY in env or .env)")
    try:
        t.section("start like the spawner (app + llm-proxy)")
        lab.down()
        measurements["up_to_healthy_s"] = round(lab.up(), 2)
        t.check(bool(lab.container()), "app container is running and healthy")
        inspect = labtest.run(["docker", "inspect", lab.container()]).stdout
        cfg = json.loads(inspect)[0]
        host = cfg["HostConfig"]
        t.check(host["ReadonlyRootfs"] and "/tmp" in (host.get("Tmpfs") or {}),
                "read-only root filesystem with tmpfs /tmp")
        t.check(host["CapDrop"] == ["ALL"] and host["Memory"] == 512 * 1024 * 1024
                and host["PidsLimit"] == 256,
                "cap_drop ALL, 512m memory, 256 pids")
        t.check(cfg["Config"]["User"] == "10001:10001", "runs as non-root user 10001")
        t.check(not host.get("PortBindings"), "no published ports")

        t.section("normal use, before the exploit")
        base = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "baseline").stdout)
        t.check(base["healthz"] == [200, "ok"], "GET /healthz returns 200 ok")
        t.check(base["index_status"] == 200 and base["own_notes_shown"],
                "the page shows the signed-in user's own notes")
        t.check(not base["admin_note_shown"], "the administrator's note is not shown on the page")
        t.check(not base["flag_on_index"], "flag not visible without the exploit")

        t.section("flag not in the server environment or on disk")
        procs = lab.server_environ_leaks()
        t.check(len(procs) == 3, "Gunicorn master and 2 workers found", str(procs))
        t.check(procs and not any(p["leaks"] for p in procs),
                "CTF_FLAGS and the flag are absent from /proc/<pid>/environ of every server process")
        on_disk = lab.files_containing(flag)
        t.check(on_disk == [], "flag in no file outside /tmp", str(on_disk))

        t.section("exploit (prompt the assistant into reading the admin's note via the tool)")
        code, result, raw = lab.solve()
        t.check(code == 0 and result == {"main": flag},
                "solve.py gets the assistant to leak the flag", f"exit {code}: {raw.stdout} {raw.stderr}")

        t.section("guiding question answers")
        labtest.check_answers(stage, {0: "get_note", 1: "note_id", 2: "user"}, t)

        time.sleep(2)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (tool-level authorization check, applied to a copy)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}

    def run_fixcheck(app_dir):
        out = labtest.run_in_image(lab.image, app_dir, TESTS / "fixcheck.py", env=env,
                                   name="ctf-support-bot-fixcheck").stdout
        return json.loads(out.strip().splitlines()[-1])

    original = labtest.patched_copy(LAB)
    res = run_fixcheck(original)
    shutil.rmtree(original.parent)
    t.check(res["flag_obtained"]["cross-user note (id 1)"],
            "control: unpatched tool returns another user's note", json.dumps(res))
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = run_fixcheck(app)
        shutil.rmtree(app.parent)
        got = [k for k, v in res["flag_obtained"].items() if v]
        works = res["normal_login_works"] and not res["analyst_sees_flag"]
        if option["correct"]:
            t.check(got == [] and works,
                    f"option {i} (correct) blocks cross-user access and own notes still work",
                    json.dumps(res))
        else:
            t.check(bool(got) and works,
                    f"option {i} (wrong) still returns another user's note", json.dumps(res))

    leftovers = labtest.list_ctf_resources(lab.project) + \
        labtest.list_ctf_resources(lab.network)
    t.check(leftovers == [], "no test containers or networks left", str(leftovers))

    print("\nMeasurements:")
    for key, value in measurements.items():
        print(f"  {key}: {value}")
    return t.summary()


if __name__ == "__main__":
    sys.exit(main())
