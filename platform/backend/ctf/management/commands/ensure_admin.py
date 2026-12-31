"""``manage.py ensure_admin``: create or update the ``admin`` facilitator from CTF_ADMIN_PASSWORD."""

import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError

USERNAME = "admin"


class Command(BaseCommand):
    """Create the admin superuser, or reset its password and flags to match the environment."""

    help = "Create or update the 'admin' superuser from CTF_ADMIN_PASSWORD."

    def handle(self, *args, **options) -> None:
        """Create or update the user."""
        password = os.environ.get("CTF_ADMIN_PASSWORD", "")
        if not password:
            raise CommandError("CTF_ADMIN_PASSWORD is not set.")
        user_model = get_user_model()
        user, created = user_model.objects.get_or_create(username=USERNAME)
        user.is_staff = True
        user.is_superuser = True
        user.is_active = True
        # Only when it differs: a new hash (new salt) would log the facilitator out at every
        # backend restart, since Django ties sessions to the password hash.
        if created or not user.check_password(password):
            user.set_password(password)
        user.save()
        self.stdout.write(self.style.SUCCESS(f"{'Created' if created else 'Updated'} user {USERNAME!r}."))
