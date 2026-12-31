"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds a fresh database, then tries to recover the embargo code through several lookups and to
open the briefing with it, using Django's test client. Prints a JSON object.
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
call_command("migrate", verbosity=0)
call_command("seed", stdout=open(os.devnull, "w"))
c = Client()
TITLE = "Q4 results briefing"


def recover(key, value):
    code = ""
    for _ in range(6):
        for ch in "ABCDEFGH":
            body = c.get("/", {key: value(code + ch)}).content.decode()
            if TITLE in body:
                code += ch
                break
        else:
            return None
    return code


def opens_briefing(code):
    if code is None:
        return False
    return FLAG in c.post("/briefing/", {"code": code}).content.decode()


lookups = {
    "startswith": ("embargo_code__startswith", lambda p: p),
    "istartswith": ("embargo_code__istartswith", lambda p: p),
    "regex": ("embargo_code__regex", lambda p: "^" + p),
}
results = {"flag_obtained": {}}
for name, (key, value) in lookups.items():
    results["flag_obtained"][name] = opens_briefing(recover(key, value))

page = c.get("/")
body = page.content.decode()
results["list_status"] = page.status_code
results["cards"] = body.count('class="card"')
results["finance_cards"] = c.get("/", {"team": "Finance"}).content.decode().count('class="card"')
results["search_cards"] = c.get("/", {"title__icontains": "travel"}).content.decode().count('class="card"')
results["unknown_param_status"] = c.get("/", {"nonsense": "1"}).status_code
results["briefing_wrong_code"] = FLAG not in c.post("/briefing/", {"code": "AAAAAA"}).content.decode()
from newsroom.models import Release  # noqa: E402
direct = Release.objects.exclude(embargo_code="").get().embargo_code
results["briefing_with_real_code"] = FLAG in c.post("/briefing/", {"code": direct.lower()}).content.decode()
print(json.dumps(results))
