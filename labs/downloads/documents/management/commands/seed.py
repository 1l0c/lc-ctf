import datetime
import json
import os
import shutil

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from documents.models import Document

DOCUMENTS = [
    {
        "title": "Staff handbook",
        "filename": "staff-handbook.txt",
        "description": "Working hours, leave, equipment and who to ask about what.",
        "updated": datetime.date(2026, 9, 1),
        "content": "STAFF HANDBOOK\n\n1. Working hours\nCore hours are 10:00 to 16:00. "
                   "Agree anything else with your team.\n\n2. Leave\nBook leave in the HR "
                   "system at least two weeks ahead.\n\n3. Equipment\nLaptops are replaced "
                   "every four years. Report a lost device to IT at once.\n",
    },
    {
        "title": "Expense policy",
        "filename": "expense-policy.txt",
        "description": "What you can claim, the limits, and how to submit a claim.",
        "updated": datetime.date(2026, 6, 15),
        "content": "EXPENSE POLICY\n\nTravel: economy class, booked through the travel "
                   "desk.\nMeals: up to 40 per day when travelling.\nSubmit receipts within "
                   "30 days of the expense.\n",
    },
    {
        "title": "Holiday calendar 2027",
        "filename": "holidays-2027.csv",
        "description": "Public holidays and office closures for next year.",
        "updated": datetime.date(2026, 10, 20),
        "content": "date,name\n2027-01-01,New Year's Day\n2027-04-05,Easter Monday\n"
                   "2027-05-01,Labour Day\n2027-12-24,Office closed\n2027-12-25,Christmas Day\n",
    },
    {
        "title": "Meeting notes template",
        "filename": "meeting-notes-template.md",
        "description": "A starting point for project meeting notes.",
        "updated": datetime.date(2026, 3, 2),
        "content": "# Meeting notes\n\n- Date:\n- Attendees:\n\n## Decisions\n\n"
                   "## Actions\n\n| Owner | Action | Due |\n|---|---|---|\n",
    },
]

INTERNAL_FILES = {
    "payroll-2026-10.csv": "employee_id,name,net_pay\n1041,R. Osei,3120.55\n"
                           "1042,M. Laine,2988.10\n1043,S. Varga,3410.00\n",
}


class Command(BaseCommand):
    help = "Reset the document store and its files. Reads the flag from CTF_FLAGS."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        for directory in (settings.DOCUMENTS_DIR, settings.INTERNAL_DIR):
            shutil.rmtree(directory, ignore_errors=True)
            directory.mkdir(parents=True)

        with transaction.atomic():
            Document.objects.all().delete()
            for item in DOCUMENTS:
                item = dict(item)
                (settings.DOCUMENTS_DIR / item["filename"]).write_text(item.pop("content"))
                Document.objects.create(**item)

        for filename, content in INTERNAL_FILES.items():
            (settings.INTERNAL_DIR / filename).write_text(content)
        (settings.INTERNAL_DIR / "flag.txt").write_text(flag + "\n")

        self.stdout.write(f"Seeded {Document.objects.count()} documents.")
