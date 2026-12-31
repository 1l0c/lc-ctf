"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds a fresh database and tries each way of getting the flag with Django's test client.
Prints a JSON object; the host-side test asserts on it.
"""
import base64
import json
import logging
import os
import sys

sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DATABASE_PATH", "/tmp/fixcheck.sqlite3")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.test import Client  # noqa: E402

from dashboard.access import issue_token  # noqa: E402

logging.disable(logging.CRITICAL)  # keep the logged tracebacks out of the JSON output
FLAG = json.loads(os.environ["CTF_FLAGS"])["main"]
COOKIE = settings.ACCESS_COOKIE_NAME
call_command("migrate", verbosity=0)
call_command("seed", stdout=open(os.devnull, "w"))


def visitor_token():
    return Client().get("/").cookies[COOKIE].value


def manage_with(token):
    c = Client(raise_request_exception=False)
    c.cookies[COOKIE] = token
    r = c.get("/manage/")
    return r.status_code, FLAG in r.content.decode()


def role_edited(token):
    payload, rest = token.split(":", 1)
    claims = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
    claims["role"] = "admin"
    forged = base64.urlsafe_b64encode(json.dumps(claims, separators=(",", ":")).encode())
    return forged.decode().rstrip("=") + ":" + rest


token = visitor_token()
attempts = {
    "one character appended": token + "x",
    "signature removed": token.rsplit(":", 1)[0] + ":",
    "garbage value": "broken",
    "role edited in the payload": role_edited(token),
    "valid user token (honest)": token,
}

results = {"flag_obtained": {}, "status": {}}
for name, value in attempts.items():
    status, got = manage_with(value)
    results["flag_obtained"][name] = got
    results["status"][name] = status

# The dashboard still works for real tokens.
c = Client()
first = c.get("/")
results["visitor_gets_token"] = COOKIE in first.cookies and first.status_code == 200
results["overview_with_user_token"] = c.get("/").status_code
results["manage_with_user_token"] = c.get("/manage/").status_code
admin = Client()
admin.cookies[COOKIE] = issue_token("ops", "admin")
r = admin.get("/manage/")
results["admin_token_sees_flag"] = r.status_code == 200 and FLAG in r.content.decode()
print(json.dumps(results))
