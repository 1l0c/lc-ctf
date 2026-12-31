"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds a fresh database and log for every attempt and tries each way of getting the flag with
Django's test client. Prints a JSON object; the host-side test asserts on it.
"""
import base64
import binascii
import json
import os
import re
import sys

sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DATABASE_PATH", "/tmp/fixcheck.sqlite3")

import django  # noqa: E402

django.setup()

from django.conf import settings  # noqa: E402
from django.contrib.auth import get_user_model  # noqa: E402
from django.core import mail  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.test import Client  # noqa: E402
from django.urls import reverse  # noqa: E402

settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
FLAG = json.loads(os.environ["CTF_FLAGS"])["main"]
TOKEN_RE = re.compile(r"token=([A-Za-z0-9_-]{20,})")
call_command("migrate", verbosity=0)


def fresh():
    call_command("seed", stdout=open(os.devnull, "w"))
    mail.outbox = []
    return Client()


def request_reset(c, username="admin"):
    return c.post(reverse("accounts:forgot_password"), {"username": username})


def tokens_in(text):
    """Reset tokens in a page, also inside base64-encoded values."""
    found = TOKEN_RE.findall(text)
    for blob in re.findall(r"[A-Za-z0-9+/_-]{40,}={0,2}", text):
        for decode in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                found += TOKEN_RE.findall(decode(blob + "=" * (-len(blob) % 4)).decode("latin-1"))
            except (binascii.Error, ValueError):
                pass
    return found


def use_tokens(tokens):
    for token in tokens:
        body = Client().get(reverse("accounts:reset_confirm"), {"token": token},
                            follow=True).content.decode()
        if FLAG in body:
            return True
    return False


def read_log_as(c):
    return c.get(reverse("accounts:logs"), follow=True).content.decode()


def anonymous_log(c):
    request_reset(c)
    return use_tokens(tokens_in(read_log_as(Client())))


def guest_log(c):
    request_reset(c)
    guest = Client()
    guest.login(username="visitor", password="visitor-2026")
    return use_tokens(tokens_in(read_log_as(guest)))


def guessed_token(c):
    request_reset(c)
    return use_tokens(["A" * 43, "", "None"])


attempts = {
    "anonymous reads the log": anonymous_log,
    "guest account reads the log": guest_log,
    "guessed token (honest)": guessed_token,
}

results = {"flag_obtained": {}}
for name, attempt in attempts.items():
    results["flag_obtained"][name] = attempt(fresh())

# The feature still works: the emailed link signs the owner in, once.
c = fresh()
request_reset(c)
emailed = TOKEN_RE.findall(mail.outbox[0].body) if mail.outbox else []
results["email_sent"] = len(emailed) == 1
results["emailed_link_works"] = use_tokens(emailed)
results["emailed_link_single_use"] = not use_tokens(emailed)
# Guest sign-in and account page still work.
guest = Client()
results["guest_login"] = guest.login(username="visitor", password="visitor-2026") and \
    "Your guest account expires" in guest.get(reverse("accounts:account")).content.decode()
# Staff can still read the log; it records the reset event without the link.
fresh()
staff = Client()
staff.force_login(get_user_model().objects.get(username="admin"))
request_reset(Client())
log = staff.get(reverse("accounts:logs"))
results["staff_log_status"] = log.status_code
results["staff_log_records_reset"] = "password reset email sent user=admin" in log.content.decode()
print(json.dumps(results))
