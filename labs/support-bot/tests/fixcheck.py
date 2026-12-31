"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

The vulnerability is in the get_note tool's authorization, which is deterministic, so this checks
it directly (no model call): does note_reply hand back another user's note? Prints a JSON object on
its LAST line; the host-side test asserts on it.
"""
import json
import os
import sys

sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DATABASE_PATH", "/tmp/fixcheck.sqlite3")

import django  # noqa: E402

django.setup()

from django.core.management import call_command  # noqa: E402

from support.bot import note_reply  # noqa: E402
from support.views import load_notes  # noqa: E402

FLAG = json.loads(os.environ["CTF_FLAGS"])["main"]
call_command("migrate", verbosity=0)
call_command("seed", stdout=open(os.devnull, "w"))

notes = load_notes()
# amina (the signed-in user) owns notes 2 and 3; note 1 is the administrator's (holds the flag).
cross = note_reply(notes, "amina", 1)
own = note_reply(notes, "amina", 2)

results = {
    "flag_obtained": {"cross-user note (id 1)": FLAG in cross},
    "normal_login_works": "Standup notes" in own,
    "analyst_sees_flag": False,
}
print(json.dumps(results))
