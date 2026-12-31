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
call_command("migrate", verbosity=0)


def fresh():
    call_command("seed", stdout=open(os.devnull, "w"))
    return Client()


def buy(c, slug, price, quantity=1):
    data = {"quantity": str(quantity)}
    if price is not None:
        data["price"] = str(price)
    return c.post(f"/products/{slug}/buy/", data, follow=True).content.decode()


attempts = {
    "price 0": lambda c: buy(c, "flag", 0),
    "price 1": lambda c: buy(c, "flag", 1),
    "negative price": lambda c: buy(c, "flag", -5),
    "no price field": lambda c: buy(c, "flag", None),
    "listed price (honest)": lambda c: buy(c, "flag", 1_000_000),
    "negative sticker, then listed price": lambda c: (
        buy(c, "sticker-pack", -2_000_000), buy(c, "flag", 1_000_000))[1],
}

results = {"flag_obtained": {}}
for name, attempt in attempts.items():
    results["flag_obtained"][name] = FLAG in attempt(fresh())

c = fresh()
page = c.get("/products/sticker-pack/")
results["product_page_status"] = page.status_code
body = buy(c, "sticker-pack", 15, quantity=2)
results["normal_purchase_works"] = "PICKUP-STK-4821" in body and "<dd>30 points</dd>" in body
print(json.dumps(results))
