import json
import os

from django.core.management.base import BaseCommand, CommandError

from board.models import Comment, Secret

SEED_COMMENTS = [
    ("alex", "Welcome to the team discussion thread. Keep it friendly and on topic."),
    ("priya", "Reminder: the sprint demo is on Thursday at 3pm in the main room."),
    ("sam", "Lunch order going out at noon, reply here if you want in."),
]


class Command(BaseCommand):
    help = "Reset the discussion thread to its initial state and store the flag."

    def handle(self, *args, **options):
        raw = os.environ.get("CTF_FLAGS")
        if not raw:
            raise CommandError("CTF_FLAGS is not set")
        try:
            flags = json.loads(raw)
            flag = flags["main"]
        except (ValueError, KeyError) as exc:
            raise CommandError(f"CTF_FLAGS is missing the 'main' flag: {exc}")

        Comment.objects.all().delete()
        Secret.objects.all().delete()

        Secret.objects.create(value=flag)
        for author, body in SEED_COMMENTS:
            Comment.objects.create(author=author, body=body)
