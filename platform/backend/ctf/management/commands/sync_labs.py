"""``manage.py sync_labs``: load every labs/<slug>/lab.toml into the database."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandError, CommandParser

from ctf.services import labs_loader


class Command(BaseCommand):
    """Validate and upsert lab definitions; fails without changes if any lab.toml is malformed."""

    help = "Load lab definitions from the labs folder (LABS_DIR)."

    def add_arguments(self, parser: CommandParser) -> None:
        """Allow overriding the labs folder."""
        parser.add_argument("--labs-dir", type=Path, default=None, help="Labs folder (default: LABS_DIR).")

    def handle(self, *args, **options) -> None:
        """Run the sync and print a summary."""
        root = options["labs_dir"] or labs_loader.labs_dir()
        try:
            report = labs_loader.sync_labs(root)
        except labs_loader.LabConfigError as exc:
            raise CommandError(f"Invalid lab definition: {exc}") from exc
        self.stdout.write(f"Labs folder: {root}")
        self.stdout.write(f"Created: {', '.join(report.created) or '-'}")
        self.stdout.write(f"Updated: {', '.join(report.updated) or '-'}")
        if report.missing:
            self.stdout.write(self.style.WARNING(f"Missing on disk (hidden): {', '.join(report.missing)}"))
        self.stdout.write(self.style.SUCCESS(f"{len(report.created) + len(report.updated)} lab(s) loaded."))
