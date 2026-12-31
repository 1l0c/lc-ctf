import json
import os
from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Profile, ResetRequest

USERS = [
    ("admin", "admin@corp.example", "Portal administrator"),
    ("alice", "alice@corp.example", "TMP-ALICE-5521"),
    ("bob", "bob@corp.example", "TMP-BOB-1983"),
    ("carol", "carol@corp.example", "TMP-CAROL-7340"),
]


class Command(BaseCommand):
    help = "Reset the portal: accounts and reset history. Reads the flag from CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        User = get_user_model()
        with transaction.atomic():
            ResetRequest.objects.all().delete()
            Profile.objects.all().delete()
            User.objects.all().delete()

            users = {}
            for username, email, code in USERS:
                user = User(username=username, email=email, is_staff=username == "admin")
                user.set_unusable_password()
                user.save()
                Profile.objects.create(user=user, recovery_code=flag if username == "admin" else code)
                users[username] = user

            # Earlier requests, long expired.
            now = timezone.now().replace(microsecond=0)
            for username, days in (("alice", 9), ("bob", 4), ("carol", 2)):
                ResetRequest.objects.create(user=users[username], requested_at=now - timedelta(days=days))

        self.stdout.write(f"Seeded {User.objects.count()} accounts.")
