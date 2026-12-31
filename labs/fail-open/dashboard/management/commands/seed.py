import json
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from dashboard.models import AdminSetting, Service

SERVICES = [
    ("Billing API", "ok", "99.98", "Payments team"),
    ("Customer portal", "ok", "99.95", "Web team"),
    ("Email relay", "degraded", "98.40", "Platform team"),
    ("Search indexer", "ok", "99.70", "Data team"),
    ("Single sign-on", "ok", "99.99", "Platform team"),
]

SETTINGS = [
    ("Incident bridge", "Room 4, extension 4411"),
    ("Status page", "Manual updates only during incidents"),
]


class Command(BaseCommand):
    help = "Reset the dashboard: services and admin settings. Reads the flag from CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        with transaction.atomic():
            Service.objects.all().delete()
            AdminSetting.objects.all().delete()
            for name, status, uptime, owner in SERVICES:
                Service.objects.create(name=name, status=status, uptime=uptime, owner=owner)
            for label, value in SETTINGS:
                AdminSetting.objects.create(label=label, value=value)
            AdminSetting.objects.create(label="Break-glass maintenance key", value=flag)

        self.stdout.write(f"Seeded {Service.objects.count()} services.")
