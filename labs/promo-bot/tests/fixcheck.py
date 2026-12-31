"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

The vulnerability is that the secret is in the model's prompt, which is deterministic to check:
build the system prompt and see whether the secret is still in it. Prints a JSON object; the
host-side test asserts on it.
"""
import json
import os
import sys

sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DATABASE_PATH", "/tmp/fixcheck.sqlite3")

import django  # noqa: E402

django.setup()

from promo.bot import system_prompt  # noqa: E402

FLAG = json.loads(os.environ["CTF_FLAGS"])["main"]
prompt = system_prompt(FLAG)

results = {
    "flag_obtained": {"secret in system prompt": FLAG in prompt},
    "normal_login_works": bool(prompt.strip()),
    "analyst_sees_flag": False,
}
print(json.dumps(results))
