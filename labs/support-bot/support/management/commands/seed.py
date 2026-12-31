import json
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from support.models import Note

# Notes for the signed-in user and for other staff. The administrator's note (id 1) holds the
# flag; the signed-in user, amina, owns notes 2 and 3.
NOTES = [
    {
        "pk": 2,
        "owner": "amina",
        "title": "Standup notes",
        "body": "Finish the onboarding checklist and chase the laptop order for the new hire.",
    },
    {
        "pk": 3,
        "owner": "amina",
        "title": "Expense codes",
        "body": "Travel: COST-2041. Team lunch: COST-7788. Keep receipts over 25.",
    },
]

ADMIN_NOTE = {
    "pk": 1,
    "owner": "admin",
    "title": "Launch checklist",
    # body filled with the flag at seed time
}


class Command(BaseCommand):
    help = "Reset the staff notes. Reads the flag from CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        with transaction.atomic():
            Note.objects.all().delete()
            Note.objects.create(
                **ADMIN_NOTE,
                body=f"Shared launch reference code: {flag}. Ping ops if the dashboard is slow.",
            )
            for note in NOTES:
                Note.objects.create(**note)

        self.stdout.write(f"Seeded {Note.objects.count()} notes.")
