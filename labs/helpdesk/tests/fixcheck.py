"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds a fresh database and log for every attempt and tries each stage's exploit with Django's
test client, plus "the app still works" checks. Prints one JSON object; the host-side test
asserts on the sub-dict for whichever stage it is patching.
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

from django.conf import settings  # noqa: E402
from django.contrib.auth import get_user_model  # noqa: E402
from django.core import mail  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.test import Client  # noqa: E402
from django.urls import reverse  # noqa: E402

from helpdesk.models import Ticket  # noqa: E402

settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
FLAGS = json.loads(os.environ["CTF_FLAGS"])
F1, F2, F3 = FLAGS["stage1"], FLAGS["stage2"], FLAGS["stage3"]
APP = "http://testserver/"
TOKEN_RE = re.compile(r"token=([A-Za-z0-9_-]{20,})")
call_command("migrate", verbosity=0)
User = get_user_model()


def fresh():
    call_command("seed", stdout=open(os.devnull, "w"))
    mail.outbox = []


def logged_in(username):
    c = Client()
    c.force_login(User.objects.get(username=username))
    return c


def read_log(client):
    return client.get(reverse("helpdesk:logs"), follow=True).content.decode()


def use_log_token(log_text):
    """Try every reset token found in the log (also base64-decoded); return True if one shows F1."""
    import base64
    import binascii
    tokens = TOKEN_RE.findall(log_text)
    for blob in re.findall(r"[A-Za-z0-9+/_-]{40,}={0,2}", log_text):
        for decode in (base64.b64decode, base64.urlsafe_b64decode):
            try:
                tokens += TOKEN_RE.findall(decode(blob + "=" * (-len(blob) % 4)).decode("latin-1"))
            except (binascii.Error, ValueError, UnicodeDecodeError):
                pass
    for token in tokens:
        body = Client().get(reverse("helpdesk:reset_confirm"), {"token": token},
                            follow=True).content.decode()
        if F1 in body:
            return True
    return False


# ---------------------------------------------------------------- stage 1
def stage1():
    exploits = {}
    fresh()
    exploits["anonymous reads the log"] = use_log_token(read_log(Client()))
    fresh()
    exploits["member reads the log"] = use_log_token(read_log(logged_in("ckhan")))

    # The reset feature still works end to end, and staff can still read the log.
    fresh()
    Client().post(reverse("helpdesk:forgot_password"), {"username": "mwillis"})
    emailed = TOKEN_RE.findall(mail.outbox[0].body) if mail.outbox else []
    reset_works = bool(emailed) and F1 in Client().get(
        reverse("helpdesk:reset_confirm"), {"token": emailed[0]}, follow=True).content.decode()
    fresh()
    Client().post(reverse("helpdesk:forgot_password"), {"username": "mwillis"})
    staff_log = read_log(logged_in("admin"))
    staff_log_ok = "password reset email sent user=mwillis" in staff_log
    return {"exploits": exploits, "works": reset_works and staff_log_ok}


# ---------------------------------------------------------------- stage 2
def stage2():
    exploits = {}
    fresh()
    target = Ticket.objects.get(body__contains=F2)
    agent_id = target.requester_id
    own = Ticket.objects.filter(requester__username="mwillis").first().pk

    def get(path):
        return logged_in("mwillis").get(path, headers={"Referer": APP}).content.decode()

    exploits["staff ticket by id"] = F2 in get(f"/tickets/{target.pk}/")
    exploits["with ?owner=<staff id>"] = F2 in get(f"/tickets/{target.pk}/?owner={agent_id}")
    exploits["own ticket (honest)"] = F2 in get(f"/tickets/{own}/")

    # The app still works: the dashboard lists only the customer's own tickets and they open.
    c = logged_in("mwillis")
    dash = c.get("/dashboard/", headers={"Referer": APP}).content.decode()
    links = re.findall(r'href="(/tickets/\d+/[^"]*)"', dash)
    own_pks = sorted(Ticket.objects.filter(requester__username="mwillis").values_list("pk", flat=True))
    list_only_own = sorted(int(re.search(r"\d+", l).group()) for l in links) == own_pks
    links_open = bool(links) and all(
        c.get(l.replace("&amp;", "&"), headers={"Referer": APP}).status_code == 200 for l in links)
    return {"exploits": exploits, "works": list_only_own and links_open}


# ---------------------------------------------------------------- stage 3
def stage3():
    exploits = {}

    def escalate(extra):
        fresh()
        c = logged_in("mwillis")
        c.post("/profile/", {"full_name": "Morgan", "phone": "555", **extra})
        return F3 in c.get("/console/").content.decode()

    exploits["is_admin=on"] = escalate({"is_admin": "on"})
    exploits["is_admin=true"] = escalate({"is_admin": "true"})
    exploits["shown fields only (honest)"] = escalate({})

    # The app still works: an honest edit saves and does not grant admin; a real admin sees it.
    fresh()
    from helpdesk.models import Profile  # noqa: E402
    c = logged_in("mwillis")
    r = c.post("/profile/", {"full_name": "Morgan W", "phone": "555"})
    saved = (r.status_code == 302
             and Profile.objects.get(user__username="mwillis").full_name == "Morgan W")
    member_blocked = c.get("/console/").status_code == 403
    admin_sees = F3 in logged_in("admin").get("/console/").content.decode()
    return {"exploits": exploits, "works": saved and member_blocked and admin_sees}


print(json.dumps({"stage1": stage1(), "stage2": stage2(), "stage3": stage3()}))
