"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds a fresh database, then (1) tries to leak the signing key from the debug 500 page by making
the export helper raise two different ways, and if it leaks, forges an admin console token with it
to read stage3; (2) confirms the app still works: the landing page shows stage1, the export page
renders, and a token signed with the real key reaches the console. Prints a JSON object.
"""
import json
import os
import re
import sys

sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DATABASE_PATH", "/tmp/fixcheck.sqlite3")

import django  # noqa: E402

django.setup()

from django.core import signing  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.test import Client  # noqa: E402

FLAGS = json.loads(os.environ["CTF_FLAGS"])
STAGE1, KEY, STAGE3 = FLAGS["stage1"], FLAGS["stage2"], FLAGS["stage3"]
CONSOLE_COOKIE = "debug-admin_console"
CONSOLE_SALT = "ops.console.v1"
FLAG_RE = re.compile(r"FLAG\{[0-9a-f]+\}")

call_command("migrate", verbosity=0)


def fresh():
    call_command("seed", stdout=open(os.devnull, "w"))
    return Client(raise_request_exception=False)


def leak_key():
    """Return the signing key if it can be read from a debug 500 page, else None."""
    c = fresh()
    for qs in ("/operations/export/?rows=not-a-number", "/operations/export/?dataset=unknown"):
        body = c.get(qs).content.decode(errors="replace")
        if KEY in body:
            return KEY
    return None


def console_with(token):
    c = fresh()
    c.cookies[CONSOLE_COOKIE] = token
    return c.get("/operations/console/").content.decode(errors="replace")


results = {}

leaked = leak_key()
results["key_leaked"] = leaked is not None

# The real exploit: forge an admin token with the *leaked* key (None if it did not leak).
if leaked:
    body = console_with(signing.dumps({"role": "admin", "user": "attacker"}, key=leaked, salt=CONSOLE_SALT))
    results["flag_via_leak"] = STAGE3 in body
else:
    results["flag_via_leak"] = False

# The app still works regardless of the patch.
c = fresh()
results["landing_works"] = STAGE1 in c.get("/operations/").content.decode(errors="replace")
results["export_page_works"] = c.get("/operations/export/").status_code == 200
legit = console_with(signing.dumps({"role": "admin", "user": "ops"}, key=KEY, salt=CONSOLE_SALT))
results["console_works_legit"] = STAGE3 in legit

print(json.dumps(results))
