import json
import os
import secrets

from django.contrib.auth.hashers import make_password
from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from notes.models import Note

DEMO_PASSWORD = "demo-notes-2026"

ACCOUNTS = [
    # (username, is_staff)
    ("admin", True),
    ("alice", False),
    ("bob", False),
    ("demo", False),
]

# Created in this order, so the ids are stable for every fresh instance.
NOTES = [
    ("alice", "Sprint 42 retro",
     "Went well: release on time, fewer flaky tests.\n"
     "To improve: review queue is too long on Fridays.\n"
     "Action: pair on reviews every morning for a week."),
    ("bob", "Dentist",
     "Tuesday 8:40, Dr Okafor. Bring the insurance card."),
    ("demo", "Welcome to Notes",
     "Notes are private: only you can see the notes you write.\n"
     "Use the New note button to add one."),
    ("alice", "Interview questions",
     "1. Walk me through a bug you were proud of fixing.\n"
     "2. How would you review a pull request you disagree with?\n"
     "3. What do you look for in a design document?"),
    ("admin", "Production break-glass access",
     "Emergency access code for the production console:\n"
     "{flag}\n"
     "Use only during an incident and rotate it afterwards."),
    ("demo", "Groceries",
     "Oat milk, coffee beans, lemons, rice, spinach."),
    ("bob", "Laptop return",
     "Return the old laptop to IT before Friday. Wipe it first and keep the charger."),
]


class Command(BaseCommand):
    help = "Reset the notes app: accounts and notes. Reads the flag from CTF_FLAGS."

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
            Note.objects.all().delete()
            User.objects.all().delete()

            users = {}
            for username, is_staff in ACCOUNTS:
                users[username] = User.objects.create(
                    username=username,
                    email=f"{username}@example.com",
                    is_staff=is_staff,
                    password=demo if username == "demo" else locked,
                )
            for owner, title, body in NOTES:
                Note.objects.create(owner=users[owner], title=title, body=body.format(flag=flag))

        self.stdout.write(f"Seeded {Note.objects.count()} notes.")
