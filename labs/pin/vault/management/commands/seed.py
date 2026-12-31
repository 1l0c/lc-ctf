import json
import os
import secrets

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from vault.models import Vault


class Command(BaseCommand):
    help = "Reset the account vault with a random PIN. Reads the flag from CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        pin = f"{secrets.randbelow(10000):04d}"
        with transaction.atomic():
            Vault.objects.all().delete()
            Vault.objects.create(username="admin", pin=pin, flag=flag)

        self.stdout.write("Seeded the account vault.")
