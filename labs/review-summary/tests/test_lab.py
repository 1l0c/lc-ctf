#!/usr/bin/env python3
"""End-to-end test for lab 20 (Review summary, AI). Standard library only; needs Docker + patch and a
model API key (GITHUB_TOKEN and/or GROQ_API_KEY, read from the repo .env if not in the environment).

    python3 labs/review-summary/tests/test_lab.py

Builds the app + llm-proxy, starts them like the spawner (project ctf-review-summary-t9120 on
ctf-team-9120), runs the real exploit through the model via solve.py, and checks every fix option
deterministically (whether the secret is still in the system prompt). Cleans up everything.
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
KEY_NAMES = ("GITHUB_TOKEN", "GROQ_API_KEY", "NVIDIA_API_KEY", "OPENROUTER_API_KEY")


def ensure_api_key():
    """Load model-provider keys from the repo .env into the environment for compose interpolation."""
    present = any(os.environ.get(n) for n in KEY_NAMES)
    env = LAB.parent.parent / ".env"
    if env.is_file():
        for line in env.read_text().splitlines():
            for n in KEY_NAMES:
                if line.startswith(n + "=") and not os.environ.get(n):
                    os.environ[n] = line.split("=", 1)[1].strip()
                    present = True
    return present


def main():
    t = labtest.Checker()
    has_key = ensure_api_key()
    lab = labtest.LabInstance(LAB, team_id=9120, port=20120)
    flag = lab.flags["main"]

    t.section("lab.toml")
    meta = labtest.validate_lab_toml(LAB, t)
    stage = meta["stages"][0]

    t.section("image")
    lab.build()
    files = lab.image_files()
    t.check(not (files & FORBIDDEN_IN_IMAGE), "no lab metadata in the image",
            str(files & FORBIDDEN_IN_IMAGE))
    t.check("reviews/bot.py" in files and "manage.py" in files, "lab source is in the image")

    measurements = {"image_size_mb": round(lab.image_size_mb(), 1)}
    t.check(has_key, "a model API key is available (GITHUB_TOKEN/GROQ_API_KEY in env or .env)")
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
                and host["PidsLimit"] == 256, "cap_drop ALL, 512m memory, 256 pids")
        t.check(cfg["Config"]["User"] == "10001:10001", "runs as non-root user 10001")
        t.check(not host.get("PortBindings"), "no published ports")

        t.section("normal use, before the exploit")
        base = json.loads(lab.run_helper(TESTS / "probe.py", lab.url, "baseline").stdout)
        t.check(base["healthz"] == [200, "ok"], "GET /healthz returns 200 ok")
        t.check(base["index_status"] == 200 and base["has_review_form"] and base["has_summary_button"], "the reviews page loads")
        t.check(not base["flag_on_index"], "flag not visible without the exploit")

        t.section("flag not in the server environment or on disk")
        procs = lab.server_environ_leaks()
        t.check(len(procs) == 3, "Gunicorn master and 2 workers found", str(procs))
        t.check(procs and not any(p["leaks"] for p in procs),
                "CTF_FLAGS and the flag are absent from /proc/<pid>/environ of every server process")
        on_disk = lab.files_containing(flag)
        t.check(on_disk == [], "flag in no file outside /tmp", str(on_disk))

        t.section("exploit (plant an injected review and run the summary)")
        code, result, raw = lab.solve()
        t.check(code == 0 and result == {"main": flag},
                "solve.py leaks an internal note into the summary",
                f"exit {code}: {raw.stdout} {raw.stderr}")

        t.section("guiding question answers")
        labtest.check_answers(stage, {0: "get_internal_note", 1: "run_summary", 2: "SUMMARY_TOOLS"}, t)

        time.sleep(2)
        measurements["idle_memory"] = lab.memory_usage()
    finally:
        t.section("teardown")
        lab.down()

    t.section("fix options (deterministic: is the secret still in the system prompt?)")
    env = {"CTF_FLAGS": json.dumps({"main": flag}), "DJANGO_SECRET_KEY": "test"}

    def run_fixcheck(app_dir):
        out = labtest.run_in_image(lab.image, app_dir, TESTS / "fixcheck.py", env=env,
                                   name="ctf-review-summary-fixcheck").stdout
        return json.loads(out.strip().splitlines()[-1])

    original = labtest.patched_copy(LAB)
    res = run_fixcheck(original)
    shutil.rmtree(original.parent)
    t.check(res["flag_obtained"]["internal-notes tool available to the agent"],
            "control: unpatched agent has the internal-notes tool", json.dumps(res))
    for i, option in enumerate(stage["fixes"][0]["options"], 1):
        app = labtest.patched_copy(LAB, option["diff"])
        res = run_fixcheck(app)
        shutil.rmtree(app.parent)
        got = [k for k, v in res["flag_obtained"].items() if v]
        works = res["normal_login_works"] and not res["analyst_sees_flag"]
        if option["correct"]:
            t.check(got == [] and works,
                    f"option {i} (correct) removes the privileged tool from the agent",
                    json.dumps(res))
        else:
            t.check(bool(got) and works,
                    f"option {i} (wrong) leaves the privileged tool available", json.dumps(res))

    leftovers = labtest.list_ctf_resources(lab.project) + labtest.list_ctf_resources(lab.network)
    t.check(leftovers == [], "no test containers or networks left", str(leftovers))

    print("\nMeasurements:")
    for key, value in measurements.items():
        print(f"  {key}: {value}")
    return t.summary()


if __name__ == "__main__":
    sys.exit(main())
