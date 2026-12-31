import json
import os
from datetime import datetime, timezone

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from notes.models import Note

# Accounts come from the company directory; nobody logs in to this app with a password.
USERS = [
    {"id": 1, "username": "priya", "first_name": "Priya", "last_name": "Nair",
     "email": "priya@example.test"},
    {"id": 2, "username": "tom", "first_name": "Tom", "last_name": "Becker",
     "email": "tom@example.test"},
    {"id": 3, "username": "admin", "first_name": "Site", "last_name": "Admin",
     "email": "admin@example.test", "is_staff": True, "is_superuser": True},
    {"id": 4, "username": "jun", "first_name": "Jun", "last_name": "Park",
     "email": "jun@example.test"},
]

FLAG_NOTE_TITLE = "Release signing passphrase"

# (owner, title, body, is_private, created_at) - newest first is the display order.
NOTES = [
    ("admin", "Office closed on Friday",
     "The office is closed this Friday for the network upgrade. Remote access stays up.",
     False, "2026-11-10T08:30"),
    ("admin", FLAG_NOTE_TITLE, None, True, "2026-11-09T17:05"),
    ("tom", "Lunch and learn: GraphQL",
     "Thursday 12:30 in the big meeting room. Bring questions about the notes API.",
     False, "2026-11-09T10:00"),
    ("jun", "Parking update",
     "Level -2 is reserved for visitors until the end of the month.",
     False, "2026-11-08T09:15"),
    ("tom", "Interview feedback",
     "Strong on testing, weaker on SQL. Second round with Priya next week.",
     True, "2026-11-07T16:40"),
    ("priya", "Welcome to Team notes",
     "Write notes for yourself, or make them public to share them with everyone.",
     False, "2026-11-05T09:00"),
    ("priya", "1:1 topics",
     "Ask about the conference budget. Review the on-call rota.",
     True, "2026-11-04T14:20"),
    ("admin", "Budget draft",
     "Hardware refresh moved to Q2. Licences up 8 percent.",
     True, "2026-11-03T11:00"),
]


class Command(BaseCommand):
    help = "Reset the notes and their owners. Reads the flag from CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        with transaction.atomic():
            Note.objects.all().delete()
            User.objects.all().delete()

            users = {}
            for fields in USERS:
                user = User(**fields)
                user.set_unusable_password()
                user.save()
                users[user.username] = user

            for owner, title, body, is_private, created_at in NOTES:
                if title == FLAG_NOTE_TITLE:
                    body = (f"Passphrase for the release signing key: {flag}\n"
                            "Do not paste it into chat.")
                Note.objects.create(
                    owner=users[owner], title=title, body=body, is_private=is_private,
                    created_at=datetime.fromisoformat(created_at).replace(tzinfo=timezone.utc),
                )

        self.stdout.write(f"Seeded {User.objects.count()} users and {Note.objects.count()} notes.")
