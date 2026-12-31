import json
import os
import secrets
from datetime import datetime, time, timedelta

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from members.models import StaffNote, Talk, User

MEMBERS = ["jsmith", "priya", "tom.b"]

TALKS = [
    # days from today, title, speaker, room
    (1, "What we learned migrating to Postgres 17", "Priya Nair", "Atlas"),
    (3, "Feature flags without the mess", "Tom Becker", "Atlas"),
    (8, "An hour with the support team", "Jo Smith", "Harbour"),
    (10, "Reading flame graphs", "Mei Chen", "Atlas"),
]


class Command(BaseCommand):
    help = "Reset the site: accounts, talks and staff notes. Reads the flag from CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        today = timezone.now().date()
        with transaction.atomic():
            StaffNote.objects.all().delete()
            Talk.objects.all().delete()
            User.objects.all().delete()

            User.objects.create_superuser("admin", secrets.token_urlsafe(24),
                                          email="admin@talks.example")
            User.objects.create_user("mchen", secrets.token_urlsafe(24), is_staff=True,
                                     email="mchen@talks.example")
            for username in MEMBERS:
                User.objects.create_user(username, secrets.token_urlsafe(24),
                                         email=f"{username}@talks.example")

            for days, title, speaker, room in TALKS:
                starts = datetime.combine(today + timedelta(days=days), time(12, 0),
                                          tzinfo=timezone.get_current_timezone())
                Talk.objects.create(title=title, speaker=speaker, starts_at=starts, room=room)

            StaffNote.objects.create(title="Catering", body="Order sandwiches for 40 by 10:00 "
                                     "the day before; invoice to cost centre 4410.")
            StaffNote.objects.create(title="Organiser access code", body=flag)

        self.stdout.write(f"Seeded {User.objects.count()} accounts.")
