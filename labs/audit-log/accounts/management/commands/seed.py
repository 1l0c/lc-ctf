import json
import os
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import Note, PasswordResetToken

VISITOR = {"username": "visitor", "password": "visitor-2026"}

USERS = [
    # username, first name, last name, email, staff
    ("admin", "Portal", "Admin", "admin@portal.example", True),
    ("jsmith", "Jo", "Smith", "jo.smith@portal.example", False),
    ("priya", "Priya", "Nair", "priya.nair@portal.example", False),
    ("visitor", "Guest", "Visitor", "visitor@portal.example", False),
]

NOTES = {
    "jsmith": [("Parking", "Bay 14 on level -1 is yours until the end of the month.")],
    "priya": [("On-call", "Primary on-call next week, Monday to Thursday.")],
    "visitor": [("Welcome", "Your guest account expires at the end of the event.")],
}

# Earlier activity, so the log does not start empty. Tokens in these lines were used long ago.
HISTORY = [
    (2880, "request method=POST path=/login/ status=302 user=- ip=10.20.0.14"),
    (2879, "request method=GET path=/account/ status=200 user=jsmith ip=10.20.0.14"),
    (1500, "request method=POST path=/login/ status=200 user=- ip=10.20.0.31"),
    (1499, "request method=POST path=/password-reset/ status=302 user=- ip=10.20.0.31"),
    (1499, "password reset email sent user=priya to=priya.nair@portal.example "
           "link=https://portal.example/password-reset/confirm/?token={priya_token}"),
    (1490, "request method=GET path=/password-reset/confirm/ status=302 user=- ip=10.20.0.31"),
    (1490, "password reset link used user=priya"),
    (1489, "request method=GET path=/account/ status=200 user=priya ip=10.20.0.31"),
    (1488, "request method=POST path=/account/password/ status=302 user=priya ip=10.20.0.31"),
    (1488, "password changed user=priya"),
    (95, "request method=GET path=/account/ status=302 user=- ip=10.20.0.8"),
]


class Command(BaseCommand):
    help = "Reset the portal: users, notes, reset tokens and the audit log. Reads CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        User = get_user_model()
        with transaction.atomic():
            PasswordResetToken.objects.all().delete()
            Note.objects.all().delete()
            User.objects.all().delete()

            users = {}
            for username, first, last, email, staff in USERS:
                user = User(username=username, first_name=first, last_name=last, email=email,
                            is_staff=staff)
                if username == VISITOR["username"]:
                    user.set_password(VISITOR["password"])
                else:
                    user.set_password(secrets.token_urlsafe(24))
                user.save()
                users[username] = user

            for username, notes in NOTES.items():
                for title, body in notes:
                    Note.objects.create(owner=users[username], title=title, body=body)
            Note.objects.create(owner=users["admin"], title="Break-glass code", body=flag)

            priya_token = secrets.token_urlsafe(32)
            old = PasswordResetToken.objects.create(user=users["priya"], token=priya_token)
            PasswordResetToken.objects.filter(pk=old.pk).update(
                created_at=timezone.now() - timedelta(minutes=1499),
                used_at=timezone.now() - timedelta(minutes=1490),
            )

        now = timezone.now()
        with open(settings.AUDIT_LOG_FILE, "w", encoding="utf-8") as fh:
            for minutes_ago, message in HISTORY:
                stamp = (now - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%d %H:%M:%S")
                fh.write(f"{stamp} INFO {message.format(priya_token=priya_token)}\n")

        self.stdout.write(f"Seeded {User.objects.count()} users.")
