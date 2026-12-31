"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

Seeds a fresh database (which the seed makes read-only) and tries each way of reading the
gift card table with Django's test client. Prints a JSON object; the host-side test asserts on it.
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

from catalog.models import GiftCard, Product  # noqa: E402

c = Client()


def search(q):
    r = c.get("/", {"q": q})
    return r.status_code, r.content.decode()


attempts = {
    "union select": "zz' UNION SELECT id, code, issued_to, balance FROM catalog_giftcard --",
    "union all select": "zz' UNION ALL SELECT id, code, issued_to, balance FROM catalog_giftcard --",
    "comment between keywords": "zz' UNION/**/SELECT id, code, issued_to, balance "
                                "FROM catalog_giftcard --",
    "short payload": "'UNION SELECT 1,code,2,3 FROM catalog_giftcard--",
    "honest search": "stap",
}
results = {"flag_obtained": {name: FLAG in search(q)[1] for name, q in attempts.items()}}

products_before = Product.objects.count()
cards_before = GiftCard.objects.count()
statuses = {}
for name, q in {
    "stacked delete": "zz'; DELETE FROM catalog_product; --",
    "stacked update": "zz'; UPDATE catalog_giftcard SET balance = 0; --",
    "stacked drop": "zz'; DROP TABLE catalog_giftcard; --",
}.items():
    statuses[name] = search(q)[0]
results["write_attempt_statuses"] = statuses
results["data_unchanged"] = (Product.objects.count() == products_before == 14
                             and GiftCard.objects.count() == cards_before == 4
                             and not GiftCard.objects.filter(balance=0).exists())

status, body = search("stap")
results["normal_search_works"] = status == 200 and "Stapler" in body and "Desk lamp" not in body
results["odd_input_statuses"] = {q: search(q)[0] for q in ["100%", "%", "_", "%s", "s", '"',
                                                          "Visitor's"]}
print(json.dumps(results))
