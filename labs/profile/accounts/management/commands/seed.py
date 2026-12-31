import json
import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.credentials import ADMIN_USERNAME, admin_password
from accounts.models import Secret

User = get_user_model()

# A few ordinary teammates so the dashboard looks like a real team directory.
MEMBERS = ["jordan", "priya", "samir"]


class Command(BaseCommand):
    help = "Reset accounts and the staff dashboard secret. Reads the flag from CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        with transaction.atomic():
            User.objects.all().delete()
            Secret.objects.all().delete()

            User.objects.create_user(
                username=ADMIN_USERNAME, password=admin_password(), is_staff=True
            )
            for name in MEMBERS:
                User.objects.create_user(username=name, password=f"{name}-not-secret")
            Secret.objects.create(flag=flag)

        self.stdout.write(f"Seeded {User.objects.count()} accounts.")
