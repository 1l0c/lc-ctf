import hashlib
import json
import os

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from tools.models import AdminNote

DECOY_NOTES = [
    {"label": "On-call rota", "value": "See the ops wiki, page 'On-call November 2026'."},
    {"label": "Status page token", "value": "sp_live_2b7c0a91d4e6f3"},
]


def admin_signing_key(stage2_flag):
    """The key the admin console verifies tokens with. Derived from the deploy secret the
    provisioning service holds, so it is never in the source or the settings."""
    material = "internal-tools:admin-token:" + stage2_flag
    return hashlib.sha256(material.encode()).hexdigest()


class Command(BaseCommand):
    help = "Reset the dashboard data and write the admin signing key. Reads CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flags = json.loads(os.environ["CTF_FLAGS"])
            stage2 = flags["stage2"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError(
                'CTF_FLAGS must be a JSON object like {"stage1": "FLAG{...}", "stage2": "FLAG{...}"}'
            ) from exc
        if not isinstance(stage2, str) or not stage2.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['stage2'] is not a flag")

        with open(settings.ADMIN_KEY_FILE, "w") as fh:
            fh.write(admin_signing_key(stage2))

        with transaction.atomic():
            AdminNote.objects.all().delete()
            for item in DECOY_NOTES:
                AdminNote.objects.create(**item)
            AdminNote.objects.create(label="Deployment flag", value=stage2)

        self.stdout.write(f"Seeded {AdminNote.objects.count()} notes.")
