from datetime import datetime, timezone

from django.core.management.base import BaseCommand
from django.db import transaction

from newsroom.models import Post

# The flag of this lab lives in the inventory service, not in this app, so the app's seed
# does not read CTF_FLAGS (compose.yml does not pass it to this container).
POSTS = [
    {
        "title": "New coffee machines on every floor",
        "slug": "new-coffee-machines",
        "summary": "Facilities replaced the old machines over the weekend.",
        "body": "Facilities replaced the old coffee machines over the weekend. The new ones take "
                "your badge, so no more coins.\n\nThe machine on the third floor also makes tea.",
        "published_at": "2026-11-10T09:00",
    },
    {
        "title": "Laptop refresh starts next month",
        "slug": "laptop-refresh",
        "summary": "Everyone on a machine older than four years gets a new one.",
        "body": "The IT desk will contact you if your laptop is older than four years. Check the "
                "equipment page to see what is in stock.\n\nBack up anything not in the cloud.",
        "published_at": "2026-11-06T14:30",
    },
    {
        "title": "Welcome to the new newsroom",
        "slug": "welcome",
        "summary": "Company news, team updates and link sharing in one place.",
        "body": "This is the new home for company news. Share links to interesting articles: "
                "the newsroom shows a preview card so colleagues know what they are opening.",
        "published_at": "2026-11-02T08:00",
    },
]


class Command(BaseCommand):
    help = "Reset the blog posts."

    def handle(self, *args, **options):
        with transaction.atomic():
            Post.objects.all().delete()
            for fields in POSTS:
                published = datetime.fromisoformat(fields["published_at"])
                Post.objects.create(**{**fields,
                                       "published_at": published.replace(tzinfo=timezone.utc)})
        self.stdout.write(f"Seeded {Post.objects.count()} posts.")
