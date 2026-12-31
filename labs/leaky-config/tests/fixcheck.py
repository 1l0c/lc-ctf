"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds a fresh database for every attempt and tries to reach the operations secrets with a token
forged using the committed (leaked) key, and checks that a normal analyst sign-in still works.
Prints a JSON object; the host-side test asserts on it.
"""
import json
import os
import sys

sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DATABASE_PATH", "/tmp/fixcheck.sqlite3")

import django  # noqa: E402

django.setup()

from django.core import signing  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.test import Client  # noqa: E402

FLAG = json.loads(os.environ["CTF_FLAGS"])["main"]
LEAKED_KEY = "django-insecure-g!7w2p@q9z$0k3n5m8b1v4c6r2t7y1h4j9l3d6f8s0a5x2e7"
TOKEN_COOKIE = "leaky-config_token"
TOKEN_SALT = "portal.access"
ANALYST_PASSWORD = "analyst-demo-2026"

call_command("migrate", verbosity=0)


def fresh():
    call_command("seed", stdout=open(os.devnull, "w"))
    return Client()


def forge(role, key):
    return signing.dumps({"username": "attacker", "role": role}, key=key, salt=TOKEN_SALT)


def console_with(token):
    c = fresh()
    c.cookies[TOKEN_COOKIE] = token
    return c.get("/console/", follow=True).content.decode()


results = {"flag_obtained": {}}
results["flag_obtained"]["forged admin (leaked key)"] = FLAG in console_with(forge("admin", LEAKED_KEY))
results["flag_obtained"]["forged analyst (leaked key)"] = FLAG in console_with(forge("analyst", LEAKED_KEY))

# A normal analyst sign-in still reaches the console (without the flag).
c = fresh()
body = c.post("/login/", {"username": "analyst", "password": ANALYST_PASSWORD},
              follow=True).content.decode()
results["normal_login_works"] = "Service health" in body
results["analyst_sees_flag"] = FLAG in body
print(json.dumps(results))
