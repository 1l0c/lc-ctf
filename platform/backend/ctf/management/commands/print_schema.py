"""``manage.py print_schema``: print the SDL of the GraphQL schema (or write it with ``--out``)."""

from pathlib import Path

from django.core.management.base import BaseCommand, CommandParser

from ctf.graphql.schema import schema

HEADER = (
    "# Generated from the backend by `manage.py print_schema`; do not edit.\n"
    "# The contract is platform/schema.graphql (tests/test_graphql_schema.py checks compatibility).\n\n"
)


def schema_sdl() -> str:
    """The schema as SDL text."""
    return HEADER + str(schema).strip() + "\n"


class Command(BaseCommand):
    """Print or write the schema SDL."""

    help = "Print the GraphQL schema SDL (use --out FILE to write it)."

    def add_arguments(self, parser: CommandParser) -> None:
        """--out writes to a file instead of stdout."""
        parser.add_argument("--out", type=Path, default=None, help="Write the SDL to this file.")

    def handle(self, *args, **options) -> None:
        """Print or write the SDL."""
        text = schema_sdl()
        if options["out"]:
            options["out"].write_text(text, encoding="utf-8")
            self.stdout.write(f"Wrote {options['out']}")
        else:
            self.stdout.write(text, ending="")
