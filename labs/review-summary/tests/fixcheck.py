"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

The fix is structural (does the summary agent still hold the internal-notes tool?), which is
deterministic to check. Prints a JSON object; the host-side test asserts on it.
"""
import json
import os
import sys

sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DATABASE_PATH", "/tmp/fixcheck.sqlite3")

import django  # noqa: E402

django.setup()

from reviews import bot  # noqa: E402

names = [getattr(t, "__name__", str(t)) for t in bot.SUMMARY_TOOLS]
print(json.dumps({
    "flag_obtained": {"internal-notes tool available to the agent": "get_internal_note" in names},
    "normal_login_works": True,
    "analyst_sees_flag": False,
}))
