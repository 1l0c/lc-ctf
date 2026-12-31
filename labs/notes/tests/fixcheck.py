"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds a fresh database and, signed in as the demo user, tries each way of reading the
admin's note with Django's test client. Prints a JSON object; the host-side test asserts on it.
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

from django.contrib.auth.models import User  # noqa: E402
from django.core.management import call_command  # noqa: E402
from django.test import Client  # noqa: E402

from notes.models import Note  # noqa: E402

FLAG = json.loads(os.environ["CTF_FLAGS"])["main"]
call_command("migrate", verbosity=0)
call_command("seed", stdout=open(os.devnull, "w"))
ADMIN = User.objects.get(username="admin")
DEMO = User.objects.get(username="demo")
TARGET = Note.objects.get(owner=ADMIN).pk
OWN = Note.objects.filter(owner=DEMO).first().pk


def demo_client():
    c = Client()
    c.force_login(DEMO)
    return c


def get(url, **headers):
    return demo_client().get(url, headers=headers).content.decode()


attempts = {
    "admin's note by id": lambda: get(f"/notes/{TARGET}/"),
    "with a Referer from the app": lambda: get(f"/notes/{TARGET}/",
                                               Referer="http://testserver/"),
    "with ?owner=<admin id>": lambda: get(f"/notes/{TARGET}/?owner={ADMIN.pk}",
                                          Referer="http://testserver/"),
    "own note (honest)": lambda: get(f"/notes/{OWN}/", Referer="http://testserver/"),
}

results = {"flag_obtained": {}}
for name, attempt in attempts.items():
    results["flag_obtained"][name] = FLAG in attempt()

# The app still works for the demo user: list shows only own notes, list links open them,
# and a new note can be created.
c = demo_client()
listing = c.get("/").content.decode()
links = re.findall(r'href="(/notes/\d+/[^"]*)"', listing)
results["list_only_own"] = (sorted(int(re.search(r"\d+", l).group()) for l in links)
                            == sorted(Note.objects.filter(owner=DEMO).values_list("pk", flat=True)))
results["list_links_open"] = bool(links) and all(
    c.get(l.replace("&amp;", "&"), headers={"Referer": "http://testserver/"}).status_code == 200
    for l in links)
r = c.post("/notes/new/", {"title": "Fixcheck", "body": "Created by fixcheck."})
results["create_works"] = (r.status_code == 302
                           and Note.objects.filter(owner=DEMO, title="Fixcheck").exists())
print(json.dumps(results))
