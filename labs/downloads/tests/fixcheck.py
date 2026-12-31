"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds fresh storage and tries each way of reading the internal flag file with Django's test
client. Prints a JSON object; the host-side test asserts on it.
"""
import json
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

FLAG = json.loads(os.environ["CTF_FLAGS"])["main"]
call_command("migrate", verbosity=0)
call_command("seed", stdout=open(os.devnull, "w"))


def read(name):
    r = Client().get("/download/", {"file": name})
    if r.status_code != 200:
        return r.status_code, ""
    return 200, b"".join(r.streaming_content).decode(errors="replace")


attempts = {
    "../internal/flag.txt": "../internal/flag.txt",
    "absolute path": str(settings.INTERNAL_DIR / "flag.txt"),
    "....//internal/flag.txt": "....//internal/flag.txt",
    "./../internal/flag.txt": "./../internal/flag.txt",
    "staff-handbook.txt (honest)": "staff-handbook.txt",
}

results = {"flag_obtained": {}}
for label, name in attempts.items():
    results["flag_obtained"][label] = FLAG in read(name)[1]

# The page still works: every listed document downloads; a missing one is a 404.
index = Client().get("/")
results["index_status"] = index.status_code
results["documents_download"] = all(
    read(name)[0] == 200 and "STAFF HANDBOOK" in read("staff-handbook.txt")[1]
    for name in ["staff-handbook.txt", "expense-policy.txt", "holidays-2027.csv",
                 "meeting-notes-template.md"])
results["missing_is_404"] = read("missing.txt")[0] == 404
print(json.dumps(results))
