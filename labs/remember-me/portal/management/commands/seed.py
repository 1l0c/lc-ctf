import json
import os
import secrets

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from portal.models import SiteSetting

DEMO_PASSWORD = "demo-portal-2026"

# (username, is_staff). The demo account is the only one whose password is published.
ACCOUNTS = [
    ("admin", True),
    ("priya", False),
    ("marco", False),
    ("helen", False),
    ("demo", False),
]


class Command(BaseCommand):
    help = "Reset the portal: accounts and site settings. Reads the flag from CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        # One random password for every account except the demo one (hashing is slow).
        locked = make_password(secrets.token_urlsafe(32))
        demo = make_password(DEMO_PASSWORD)

        with transaction.atomic():
            User.objects.all().delete()
            SiteSetting.objects.all().delete()

            for username, is_staff in ACCOUNTS:
                User.objects.create(
                    username=username,
                    email=f"{username}@example.com",
                    is_staff=is_staff,
                    password=demo if username == "demo" else locked,
                )

            SiteSetting.objects.create(name="support_email", value="it-support@example.com")
            SiteSetting.objects.create(name="backup_schedule", value="Daily at 02:00 UTC")
            SiteSetting.objects.create(name="maintenance_token", value=flag)

        self.stdout.write(f"Seeded {User.objects.count()} accounts.")
