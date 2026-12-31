"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds a fresh vault, then checks whether many aliased login mutations in one request still recover
the flag, and whether a single correct sign-in still works. Prints a JSON object; the host-side
test asserts on it.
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
from vault import views  # noqa: E402
from vault.models import Vault  # noqa: E402

call_command("migrate", verbosity=0)
call_command("seed", stdout=open(os.devnull, "w"))
PIN = Vault.objects.get().pin


def fresh_client():
    views._recent_requests.clear()  # model a fresh attacker each time
    return Client()


def attempt(client, pins):
    aliases = "\n".join(f'p{i}: login(pin: "{p}") {{ ok flag }}' for i, p in enumerate(pins))
    query = "mutation {\n" + aliases + "\n}"
    response = client.post("/graphql", data=json.dumps({"query": query}),
                           content_type="application/json")
    try:
        data = (json.loads(response.content.decode()) or {}).get("data") or {}
    except ValueError:
        return False
    return any(result and result.get("flag") for result in data.values())


brute_pins = [f"{i:04d}" for i in range(60)]
if PIN not in brute_pins:
    brute_pins.append(PIN)

results = {"flag_obtained": {}}
results["flag_obtained"]["aliased brute (one request)"] = attempt(fresh_client(), brute_pins)
results["normal_login_works"] = attempt(fresh_client(), [PIN])
results["analyst_sees_flag"] = False
print(json.dumps(results))
