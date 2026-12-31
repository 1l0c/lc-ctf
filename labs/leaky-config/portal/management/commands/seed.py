import json
import os
import secrets

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from portal.models import Account, Secret

# The demo analyst account anyone may use; the password is printed on the sign-in page.
ANALYST_PASSWORD = "analyst-demo-2026"

DECOY_SECRETS = [
    {"label": "Status page token", "value": "sp_live_4c19d0a7f2b8e5"},
    {"label": "Backup bucket", "value": "s3://opsportal-backups-eu/"},
]


class Command(BaseCommand):
    help = "Reset the portal: accounts and operations secrets. Reads the flag from CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        with transaction.atomic():
            Account.objects.all().delete()
            Secret.objects.all().delete()

            Account.objects.create(
                username="analyst",
                password=make_password(ANALYST_PASSWORD),
                role="analyst",
            )
            # The real administrator; its password is random and never leaves the container.
            Account.objects.create(
                username="admin",
                password=make_password(secrets.token_urlsafe(32)),
                role="admin",
            )

            for item in DECOY_SECRETS:
                Secret.objects.create(**item)
            Secret.objects.create(label="Signing key rotation note", value=flag)

        self.stdout.write(f"Seeded {Account.objects.count()} accounts.")
