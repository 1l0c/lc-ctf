import datetime
import json
import os
import random

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from newsroom.models import Briefing, Release

CODE_ALPHABET = "ABCDEFGH"

RELEASES = [
    ("Welcome to the new starters", "People",
     "Eleven people join this month across four offices.", "2026-10-05"),
    ("Badge readers replaced on floors 2 and 3", "Facilities",
     "The new readers also accept the mobile pass.", "2026-10-12"),
    ("Password manager rollout", "Security",
     "Everyone should have moved their vaults by the end of the month.", "2026-10-19"),
    ("Q4 results briefing", "Finance",
     "Embargoed until the board has met. Ask Communications for the code.", "2026-10-26"),
    ("Release train moves to fortnightly", "Engineering",
     "The next train leaves on the 9th.", "2026-10-28"),
    ("Travel policy update", "Finance",
     "Rail is now preferred for trips under four hours.", "2026-11-02"),
    ("Office closed on Friday", "Facilities",
     "Maintenance on the heating system.", "2026-11-04"),
]


class Command(BaseCommand):
    help = "Reset the newsroom. Reads the flag from CTF_FLAGS and generates the embargo code."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        code = "".join(random.SystemRandom().choice(CODE_ALPHABET) for _ in range(6))

        with transaction.atomic():
            Release.objects.all().delete()
            Briefing.objects.all().delete()
            for title, team, summary, day in RELEASES:
                Release.objects.create(
                    title=title, team=team, summary=summary,
                    published=datetime.date.fromisoformat(day),
                    embargo_code=code if title.startswith("Q4") else "",
                )
            Briefing.objects.create(text=flag)

        self.stdout.write(f"Seeded {Release.objects.count()} releases.")
