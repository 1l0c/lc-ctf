import json
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from shop.models import Order, Product, Wallet

STARTING_BALANCE = 120

CATALOGUE = [
    {
        "name": "Sticker pack",
        "slug": "sticker-pack",
        "description": "Six laptop stickers, delivered as a pickup code for the front desk.",
        "price": 15,
        "reward": "PICKUP-STK-4821",
    },
    {
        "name": "Coffee voucher",
        "slug": "coffee-voucher",
        "description": "One drink of your choice at the ground-floor coffee bar.",
        "price": 40,
        "reward": "COFFEE-7Q2M-91XD",
    },
    {
        "name": "Team lunch",
        "slug": "team-lunch",
        "description": "Lunch for up to four people at the canteen.",
        "price": 300,
        "reward": "LUNCH-K3P8-2207",
    },
]

FLAG_PRODUCT = {
    "name": "The flag",
    "slug": "flag",
    "description": "The rarest item in the shop. Nobody has ever saved up enough points for it.",
    "price": 1_000_000,
}


class Command(BaseCommand):
    help = "Reset the shop: catalogue, wallet and orders. Reads the flag from CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        with transaction.atomic():
            Order.objects.all().delete()
            Product.objects.all().delete()
            Wallet.objects.all().delete()

            for item in CATALOGUE:
                Product.objects.create(**item)
            Product.objects.create(**FLAG_PRODUCT, reward=flag)
            Wallet.objects.create(balance=STARTING_BALANCE)

        self.stdout.write(f"Seeded {Product.objects.count()} products.")
