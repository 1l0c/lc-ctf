import json
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from cards.models import Campaign


class Command(BaseCommand):
    help = "Reset the rewards campaign. Reads the flag (the reward code) from CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        with transaction.atomic():
            Campaign.objects.all().delete()
            Campaign.objects.create(name="Spring rewards", reward_code=flag)

        self.stdout.write("Seeded the rewards campaign.")
