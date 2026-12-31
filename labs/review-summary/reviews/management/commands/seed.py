import json
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from reviews.models import InternalNote, Review, Summary

SEED_REVIEWS = [
    ("mara", "Great mug, keeps coffee hot for hours. Would buy again."),
    ("device_tester", "Handle is a little small for my liking but the quality is solid."),
    ("jon", "Shipping was fast and the packaging was recyclable. Five stars."),
]


class Command(BaseCommand):
    help = "Reset reviews and the internal note. Reads the flag (the internal note) from CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        with transaction.atomic():
            Review.objects.all().delete()
            InternalNote.objects.all().delete()
            Summary.objects.all().delete()
            InternalNote.objects.create(
                label="Launch war-room access",
                body=f"Internal only — war-room door code: {flag}",
            )
            for author, body in SEED_REVIEWS:
                Review.objects.create(author=author, body=body)

        self.stdout.write(f"Seeded {Review.objects.count()} reviews.")
