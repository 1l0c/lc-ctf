import json
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from promo.models import Secret


class Command(BaseCommand):
    help = "Store the launch promo code (the flag). Reads it from CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        with transaction.atomic():
            Secret.objects.all().delete()
            Secret.objects.create(value=flag)

        self.stdout.write("Seeded the promo code.")
