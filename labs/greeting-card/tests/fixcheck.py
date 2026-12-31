"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds a fresh campaign, then checks whether a card message of `{{ reward }}` still prints the flag,
and whether a plain card still renders. Prints a JSON object; the host-side test asserts on it.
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
from django.test import Client  # noqa: E402

FLAG = json.loads(os.environ["CTF_FLAGS"])["main"]
call_command("migrate", verbosity=0)
call_command("seed", stdout=open(os.devnull, "w"))


def preview(message):
    response = Client().post("/", {"recipient": "Sam", "message": message})
    return response.content.decode()


exploit = FLAG in preview("{{ reward }}")
normal = preview("Thank you for everything")

results = {
    "flag_obtained": {"{{ reward }} injection": exploit},
    "normal_login_works": "Thank you for everything" in normal,
    "analyst_sees_flag": FLAG in normal,
}
print(json.dumps(results))
