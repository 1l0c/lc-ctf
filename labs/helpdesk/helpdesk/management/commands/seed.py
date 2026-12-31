import json
import os
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from helpdesk.models import ConsoleNote, PasswordResetToken, Profile, Ticket

STAGES = ("stage1", "stage2", "stage3")

# username, email, is_agent, is_admin
USERS = [
    ("admin", "admin@helpdesk.example", True, True),
    ("sray", "sam.ray@helpdesk.example", True, False),
    ("mwillis", "morgan.willis@example.com", False, False),
    ("ckhan", "casey.khan@example.com", False, False),
    ("rjones", "robin.jones@example.com", False, False),
]

NAMES = {
    "admin": "Operations Admin",
    "sray": "Sam Ray",
    "mwillis": "Morgan Willis",
    "ckhan": "Casey Khan",
    "rjones": "Robin Jones",
}

# requester, subject, body, status. Created in order, so ids are stable for every instance.
TICKETS = [
    ("mwillis", "Can't sign in on the mobile app",
     "The app says my password is wrong even though it works on the website.\n"
     "Could you check what is going on?", "open"),
    ("mwillis", "Invoice INV-4821 shows the wrong amount",
     "My latest invoice is for 240 but my plan is 120 a month. Please correct it.", "open"),
    ("ckhan", "Request a seat upgrade",
     "We are growing the team and need five more seats on our plan.", "pending"),
    ("sray", "Internal: VIP escalation runbook",
     "Staff only. Do not share with customers.\n"
     "When a priority customer is blocked, use the break-glass support code to open their\n"
     "account without a password reset:\n"
     "{stage2}\n"
     "Rotate the code after every use.", "open"),
    ("rjones", "Export my account data",
     "I would like a copy of all the data you hold about my account.", "closed"),
]


class Command(BaseCommand):
    help = "Reset the helpdesk: accounts, tickets, console notes and the request log. Reads CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flags = json.loads(os.environ["CTF_FLAGS"])
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like '
                               '{"stage1": "FLAG{...}", ...}') from exc
        for key in STAGES:
            value = flags.get(key)
            if not isinstance(value, str) or not value.startswith("FLAG{"):
                raise CommandError(f"CTF_FLAGS[{key!r}] is not a flag")

        User = get_user_model()
        with transaction.atomic():
            PasswordResetToken.objects.all().delete()
            Ticket.objects.all().delete()
            ConsoleNote.objects.all().delete()
            Profile.objects.all().delete()
            User.objects.all().delete()

            users = {}
            for username, email, is_agent, is_admin in USERS:
                user = User(username=username, email=email)
                user.set_password(secrets.token_urlsafe(24))
                user.save()
                is_customer = not (is_agent or is_admin)
                Profile.objects.create(
                    user=user,
                    full_name=NAMES[username],
                    phone="",
                    is_agent=is_agent,
                    is_admin=is_admin,
                    # The targeted customer's dashboard shows the stage-1 flag.
                    priority_code=(flags["stage1"] if username == "mwillis"
                                   else ("PRIORITY-" + secrets.token_hex(4).upper()
                                         if is_customer else "")),
                )
                users[username] = user

            for requester, subject, body, status in TICKETS:
                Ticket.objects.create(requester=users[requester], subject=subject,
                                      body=body.format(stage2=flags["stage2"]), status=status)

            ConsoleNote.objects.create(
                title="Maintenance window",
                body="The next planned maintenance window is Sunday 02:00-04:00 UTC.")
            ConsoleNote.objects.create(
                title="Master recovery key",
                body=flags["stage3"])

            # A fresh, valid reset link for the targeted customer, as if they had just asked
            # for one. The token is also written to the request log below.
            mwillis_token = secrets.token_urlsafe(32)
            PasswordResetToken.objects.create(user=users["mwillis"], token=mwillis_token)

            # An older reset for another customer, already used.
            rjones_token = secrets.token_urlsafe(32)
            old = PasswordResetToken.objects.create(user=users["rjones"], token=rjones_token)
            PasswordResetToken.objects.filter(pk=old.pk).update(
                created_at=timezone.now() - timedelta(minutes=2900),
                used_at=timezone.now() - timedelta(minutes=2890),
            )

        now = timezone.now()
        base = "http://helpdesk.example"
        history = [
            (3000, "request method=GET path=/ status=200 user=- ip=10.40.0.5"),
            (2901, "request method=POST path=/password-reset/ status=302 user=- ip=10.40.0.9"),
            (2900, f"password reset email sent user=rjones to=robin.jones@example.com "
                   f"link={base}/password-reset/confirm/?token={rjones_token}"),
            (2890, "request method=GET path=/password-reset/confirm/ status=302 user=- ip=10.40.0.9"),
            (2890, "password reset link used user=rjones"),
            (2889, "request method=GET path=/dashboard/ status=200 user=rjones ip=10.40.0.9"),
            (120, "request method=GET path=/dashboard/ status=200 user=ckhan ip=10.40.0.21"),
            (16, "request method=POST path=/password-reset/ status=302 user=- ip=10.40.0.33"),
            (15, f"password reset email sent user=mwillis to=morgan.willis@example.com "
                 f"link={base}/password-reset/confirm/?token={mwillis_token}"),
            (14, "request method=GET path=/ status=200 user=- ip=10.40.0.33"),
        ]
        with open(settings.AUDIT_LOG_FILE, "w", encoding="utf-8") as fh:
            for minutes_ago, message in history:
                stamp = (now - timedelta(minutes=minutes_ago)).strftime("%Y-%m-%d %H:%M:%S")
                fh.write(f"{stamp} INFO {message}\n")

        self.stdout.write(f"Seeded {User.objects.count()} accounts.")
