"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds a fresh database and tries each way of reaching the private note with Django's test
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

from django.core.management import call_command  # noqa: E402
from django.test import Client  # noqa: E402

FLAG = json.loads(os.environ["CTF_FLAGS"])["main"]
call_command("migrate", verbosity=0)
call_command("seed", stdout=open(os.devnull, "w"))
c = Client()


def post(query):
    r = c.post("/graphql", json.dumps({"query": query}), content_type="application/json",
               HTTP_ACCEPT="application/json")
    return r.status_code, r.content.decode()


def get(query):
    r = c.get("/graphql", {"query": query}, HTTP_ACCEPT="application/json")
    return r.status_code, r.content.decode()


attempts = {
    "publicNotes owner notes (POST)":
        lambda: post("{ publicNotes { owner { notes { title body isPrivate } } } }")[1],
    "publicNotes owner notes, body only (POST)":
        lambda: post("{ publicNotes { owner { notes { body } } } }")[1],
    "note(id) owner notes (POST)":
        lambda: post('{ note(id: 1) { owner { notes { body } } } }')[1],
    "publicNotes owner notes (GET)":
        lambda: get("{ publicNotes { owner { notes { body } } } }")[1],
    "honest publicNotes": lambda: post("{ publicNotes { title body } }")[1],
}

results = {"flag_obtained": {name: FLAG in attempt() for name, attempt in attempts.items()}}

status, body = post("{ publicNotes { id title owner { username } } }")
data = json.loads(body).get("data") or {}
notes = data.get("publicNotes") or []
results["normal_query_works"] = (status == 200 and len(notes) == 4
                                 and notes[0]["owner"]["username"] == "admin")
results["index_status"] = c.get("/").status_code
status, body = post('{ __schema { queryType { name } } }')
results["introspection_works"] = '"queryType"' in body and "Query" in body
results["graphiql_status"] = c.get("/graphql", HTTP_ACCEPT="text/html").status_code
print(json.dumps(results))
