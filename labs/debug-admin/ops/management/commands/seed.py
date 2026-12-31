import json
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from ops.models import OpsData

STAGE_KEYS = ("stage1", "stage2", "stage3")


class Command(BaseCommand):
    help = "Reset the operations tooling data. Reads the per-stage flags from CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flags = json.loads(os.environ["CTF_FLAGS"])
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError(
                'CTF_FLAGS must be a JSON object like {"stage1": "FLAG{...}", ...}'
            ) from exc
        for key in STAGE_KEYS:
            value = flags.get(key)
            if not isinstance(value, str) or not value.startswith("FLAG{"):
                raise CommandError(f"CTF_FLAGS[{key!r}] is not a flag")

        with transaction.atomic():
            OpsData.objects.all().delete()
            # stage1: shown to anyone who finds the hidden operations landing page.
            OpsData.objects.create(name="operations_notice", value=flags["stage1"])
            # stage2: the material used to sign export links and verify operator tokens.
            OpsData.objects.create(name="export_signing", value=flags["stage2"])
            # stage3: shown on the operator console once an admin token verifies.
            OpsData.objects.create(name="console_secret", value=flags["stage3"])

        self.stdout.write(f"Seeded {OpsData.objects.count()} operations records.")
