import json
import os
import secrets

from django.contrib.auth.hashers import make_password
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from billing.models import Account, Secret

# The demo viewer account anyone may use; the password is printed on the sign-in page.
VIEWER_PASSWORD = "viewer-demo-2026"

DECOY_SECRETS = [
    {"label": "Payment provider key", "value": "example-payment-key-2a9f31c0"},
    {"label": "Invoice webhook secret", "value": "example-webhook-secret-7Q2M91"},
]


class Command(BaseCommand):
    help = "Reset the portal: accounts and billing secrets. Reads the flag from CTF_FLAGS."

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
                username="viewer",
                password=make_password(VIEWER_PASSWORD),
                role="viewer",
            )
            # The real administrator; its password is random and never leaves the container.
            Account.objects.create(
                username="admin",
                password=make_password(secrets.token_urlsafe(32)),
                role="admin",
            )

            for item in DECOY_SECRETS:
                Secret.objects.create(**item)
            Secret.objects.create(label="Master billing API key", value=flag)

        self.stdout.write(f"Seeded {Account.objects.count()} accounts.")
