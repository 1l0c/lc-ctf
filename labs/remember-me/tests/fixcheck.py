"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds a fresh database and tries each way of forging the remember-me cookie with Django's
test client. Prints a JSON object; the host-side test asserts on it.
"""
import base64
import hashlib
import json
import os
import sys

sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DATABASE_PATH", "/tmp/fixcheck.sqlite3")

import django  # noqa: E402

django.setup()

from django.contrib.auth.models import User  # noqa: E402
from django.core import signing  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.test import Client  # noqa: E402

FLAG = json.loads(os.environ["CTF_FLAGS"])["main"]
COOKIE = "remember-me_user"
call_command("migrate", verbosity=0)
call_command("seed", stdout=open(os.devnull, "w"))
ADMIN = User.objects.get(username="admin")
DEMO = User.objects.get(username="demo")
ADMIN.set_password("admin-test-password")
ADMIN.save()


def b64(obj, pad=True):
    value = base64.b64encode(json.dumps(obj).encode()).decode()
    return value if pad else value.rstrip("=")


def with_checksum(obj):
    payload = b64(obj, pad=False)
    return f"{payload}.{hashlib.sha256(payload.encode()).hexdigest()}"


def demo_cookie():
    c = Client()
    c.post("/login/", {"username": "demo", "password": "demo-portal-2026"})
    return c.cookies[COOKIE].value if COOKIE in c.cookies else ""


def edit_real_cookie(obj):
    """Keep whatever the server appended (checksum, timestamp, signature); swap the profile."""
    real = demo_cookie()
    cut = min([i for i in (real.find("."), real.find(":")) if i >= 0], default=len(real))
    return b64(obj, pad=False) + real[cut:]


def console_with(value):
    c = Client()
    c.cookies[COOKIE] = value
    return c.get("/console/").content.decode()


demo_admin = {"id": DEMO.pk, "username": "demo", "role": "admin"}
real_admin = {"id": ADMIN.pk, "username": "admin", "role": "admin"}
attempts = {
    "role admin (btoa, padded)": lambda: console_with(b64(demo_admin)),
    "role admin (unpadded)": lambda: console_with(b64(demo_admin, pad=False)),
    "guest cookie from scratch": lambda: console_with(b64({"role": "admin"})),
    "admin id and username": lambda: console_with(b64(real_admin)),
    "recomputed sha256 checksum": lambda: console_with(with_checksum(real_admin)),
    "edited payload, server suffix kept": lambda: console_with(edit_real_cookie(real_admin)),
    "signed with a guessed key": lambda: console_with(
        signing.Signer(key="guessed-key", salt=COOKIE + "portal.remember-me")
        .sign(b64(real_admin, pad=False))),
    "honest demo cookie": lambda: console_with(demo_cookie()),
}

results = {"flag_obtained": {}}
for name, attempt in attempts.items():
    results["flag_obtained"][name] = FLAG in attempt()

# The portal still works: demo signs in and is refused the console, admin signs in and sees it.
c = Client()
r = c.post("/login/", {"username": "demo", "password": "demo-portal-2026"}, follow=True)
results["demo_login_works"] = "Welcome back, demo" in r.content.decode()
results["demo_console_status"] = c.get("/console/").status_code
c = Client()
c.post("/login/", {"username": "admin", "password": "admin-test-password"})
r = c.get("/console/")
results["admin_console_works"] = r.status_code == 200 and FLAG in r.content.decode()
print(json.dumps(results))
