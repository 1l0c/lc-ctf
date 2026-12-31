import json
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction

from catalog.models import GiftCard, Product

PRODUCTS = [
    ("Stapler", "Desk", 9),
    ("Staples, box of 5000", "Desk", 4),
    ("Sticky notes, yellow", "Paper", 3),
    ("Standing desk converter", "Furniture", 189),
    ("Desk lamp", "Furniture", 35),
    ("Ergonomic chair", "Furniture", 249),
    ("Whiteboard markers, set of 4", "Meeting room", 7),
    ("Whiteboard eraser", "Meeting room", 5),
    ("USB-C cable, 2 m", "Cables", 12),
    ("HDMI cable, 3 m", "Cables", 10),
    ("A4 printer paper, 500 sheets", "Paper", 6),
    ("Monitor arm", "Furniture", 79),
    ("Laptop sleeve, 14 inch", "Bags", 22),
    ("Visitor's badge holder", "Desk", 2),
]

GIFT_CARDS = [
    ("GC-7Q2M-91XD-4821", 50, "Welcome pack, new joiners"),
    ("GC-K3P8-2207-LX19", 25, "Hackathon prize"),
    ("GC-ZT51-0384-PQ77", 100, "Long service award"),
]


class Command(BaseCommand):
    help = "Reset the catalogue and gift cards, then make the database read-only."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        path = settings.DATABASES["default"]["NAME"]
        os.chmod(path, 0o644)  # writable again if the seed runs twice

        with transaction.atomic():
            Product.objects.all().delete()
            GiftCard.objects.all().delete()
            for name, category, price in PRODUCTS:
                Product.objects.create(name=name, category=category, price=price)
            for code, balance, issued_to in GIFT_CARDS:
                GiftCard.objects.create(code=code, balance=balance, issued_to=issued_to)
            GiftCard.objects.create(code=flag, balance=500, issued_to="CEO discretionary fund")

        self.stdout.write(f"Seeded {Product.objects.count()} products "
                          f"and {GiftCard.objects.count()} gift cards.")

        # The site only reads the catalogue. Opening a read-only file makes SQLite refuse
        # every write, whatever query reaches it.
        connection.close()
        os.chmod(path, 0o444)
