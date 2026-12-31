"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds a fresh database for every attempt and tries each way of getting the flag with
Django's test client. Prints a JSON object; the host-side test asserts on it.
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
PASSWORD = "a-long-enough-pass-1"
call_command("migrate", verbosity=0)


def fresh():
    call_command("seed", stdout=open(os.devnull, "w"))
    return Client()


def signup_then_staff(extra):
    c = fresh()
    c.post("/signup/", {"username": "tester", "password": PASSWORD, **extra})
    c.login(username="tester", password=PASSWORD)
    return FLAG in c.get("/staff/").content.decode()


attempts = {
    "is_staff=on": {"is_staff": "on"},
    "is_staff=true": {"is_staff": "true"},
    "is_staff twice": {"is_staff": ["false", "on"]},
    "is_superuser=on": {"is_superuser": "on"},
    "only shown fields (honest)": {},
}

results = {"flag_obtained": {}}
for name, extra in attempts.items():
    results["flag_obtained"][name] = signup_then_staff(extra)

# Sign-up still works, signs the user in and stores a hashed password.
from members.models import User  # noqa: E402

c = fresh()
r = c.post("/signup/", {"username": "newbie", "password": PASSWORD}, follow=True)
user = User.objects.filter(username="newbie").first()
results["signup_works"] = (user is not None and "Signed in as <strong>newbie</strong>"
                           in r.content.decode())
results["password_hashed"] = bool(user and user.password != PASSWORD
                                  and user.check_password(PASSWORD))
results["member_staff_status"] = c.get("/staff/").status_code
staff = Client()
staff.force_login(User.objects.get(username="admin"))
results["admin_sees_flag"] = FLAG in staff.get("/staff/").content.decode()
print(json.dumps(results))
