"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds a fresh database for every attempt and tries each way of getting the admin's code
with Django's test client. Prints a JSON object; the host-side test asserts on it.
"""
import hashlib
import hmac
import json
import os
import re
import sys

sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DATABASE_PATH", "/tmp/fixcheck.sqlite3")

import django  # noqa: E402

django.setup()

from django.core import mail  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.test import Client  # noqa: E402

FLAG = json.loads(os.environ["CTF_FLAGS"])["main"]
call_command("migrate", verbosity=0)


def fresh():
    call_command("seed", stdout=open(os.devnull, "w"))
    mail.outbox = []
    return Client()


def request_reset(c, username):
    page = c.post("/reset/", {"username": username}).content.decode()
    return int(re.search(r"<dt>Unix time</dt><dd>(\d+)</dd>", page).group(1))


def confirm(c, username, token):
    return c.post("/reset/confirm/", {"username": username, "token": token}).content.decode()


def attack(digest):
    def run(c):
        unix = request_reset(c, "admin")
        return confirm(c, "admin", digest("admin", str(unix)))
    return run


attempts = {
    "md5(username+time)": attack(lambda u, t: hashlib.md5((u + t).encode()).hexdigest()),
    "sha256(username+time)": attack(lambda u, t: hashlib.sha256((u + t).encode()).hexdigest()),
    "hmac(key=username)": attack(lambda u, t: hmac.new(
        u.encode(), t.encode(), hashlib.sha256).hexdigest()),
}

results = {"flag_obtained": {}}
for name, attempt in attempts.items():
    results["flag_obtained"][name] = FLAG in attempt(fresh())

# Normal use: the owner of `alice` reads the token from the email and confirms.
c = fresh()
request_reset(c, "alice")
body = mail.outbox[-1].body if mail.outbox else ""
m = re.search(r"Token: (\S+)", body)
token = m.group(1) if m else ""
results["email_sent_to_owner"] = bool(mail.outbox) and mail.outbox[-1].to == ["alice@corp.example"]
ok = confirm(c, "alice", token)
results["normal_reset_works"] = "TMP-ALICE-5521" in ok
results["wrong_token_rejected"] = "TMP-ALICE-5521" not in confirm(c, "alice", "x" * 32)
results["other_users_token_rejected"] = "TMP-BOB-1983" not in confirm(c, "bob", token)
results["pages_status"] = [c.get(p).status_code for p in ("/", "/reset/", "/reset/confirm/")]
print(json.dumps(results))
