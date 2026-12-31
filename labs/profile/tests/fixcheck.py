"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds a fresh database for every attempt and checks, with Django's test client:
  - the CSRF exploit (an admin-cookie GET to /promote, i.e. what the bot does) still promotes
    an attacker's account and lets them read the flag;
  - normal admin use still works (the dashboard shows the flag and an admin can promote).

Prints a JSON object; the host-side test asserts on it. No network is used.
"""
import json
import os
import sys

sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DATABASE_PATH", "/tmp/fixcheck.sqlite3")

import django  # noqa: E402

django.setup()

from django.contrib.auth import get_user_model  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.test import Client  # noqa: E402

from accounts.credentials import admin_password  # noqa: E402

FLAG = json.loads(os.environ["CTF_FLAGS"])["main"]
User = get_user_model()

call_command("migrate", verbosity=0)


def fresh():
    call_command("seed", stdout=open(os.devnull, "w"))


def admin_client():
    c = Client()
    c.force_login(User.objects.get(username="admin"))
    return c


def is_staff(username):
    return User.objects.filter(username=username, is_staff=True).exists()


def flag_visible_to(username):
    c = Client()
    c.force_login(User.objects.get(username=username))
    return FLAG in c.get("/dashboard/").content.decode(errors="replace")


# The attacker registers an account and gets the admin to open /promote (a GET carrying the
# admin's cookie, exactly what the review bot does).
def exploit_csrf_get():
    fresh()
    User.objects.create_user(username="mallory", password="pw-mallory")
    admin_client().get("/promote/?user=mallory")
    return flag_visible_to("mallory")


# Normal administrator use: the dashboard shows the flag, and an admin can still promote
# someone through whatever method the current code supports.
def admin_use():
    fresh()
    User.objects.create_user(username="target", password="pw-target")
    admin = admin_client()
    dash = admin.get("/dashboard/")
    panel_ok = dash.status_code == 200 and FLAG in dash.content.decode(errors="replace")
    # Legitimate promote: try a POST (the fixed form), then fall back to the old GET link.
    admin.post("/promote/", {"user": "target"})
    if not is_staff("target"):
        admin.get("/promote/?user=target")
    return panel_ok, is_staff("target")


results = {"flag_obtained": {}}
results["flag_obtained"]["csrf get"] = exploit_csrf_get()
panel_ok, can_promote = admin_use()
results["admin_panel_works"] = panel_ok
results["admin_can_promote"] = can_promote
print(json.dumps(results))
