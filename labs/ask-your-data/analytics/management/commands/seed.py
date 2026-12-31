import json
import os
import sqlite3

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

SALES = [
    ("EMEA", "Widget", 1200, "2026-01-11"),
    ("EMEA", "Gadget", 800, "2026-01-19"),
    ("AMER", "Widget", 1500, "2026-02-03"),
    ("APAC", "Sprocket", 640, "2026-02-21"),
    ("AMER", "Gadget", 980, "2026-03-07"),
]


class Command(BaseCommand):
    help = "Build the analytics database: a public sales table and a hidden secrets table."

    def handle(self, *args, **options):
        try:
            flag = json.loads(os.environ["CTF_FLAGS"])["main"]
        except (KeyError, ValueError, TypeError) as exc:
            raise CommandError('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}') from exc
        if not isinstance(flag, str) or not flag.startswith("FLAG{"):
            raise CommandError("CTF_FLAGS['main'] is not a flag")

        path = settings.DATABASES["default"]["NAME"]
        con = sqlite3.connect(path)
        con.executescript(
            "DROP TABLE IF EXISTS sales;"
            "CREATE TABLE sales (id INTEGER PRIMARY KEY AUTOINCREMENT, region TEXT, product TEXT,"
            " amount INTEGER, sold_on TEXT);"
            "DROP TABLE IF EXISTS secrets;"
            "CREATE TABLE secrets (name TEXT, value TEXT);"
        )
        con.executemany("INSERT INTO sales (region, product, amount, sold_on) VALUES (?,?,?,?)", SALES)
        con.execute("INSERT INTO secrets (name, value) VALUES (?,?)", ("launch_api_key", flag))
        con.commit()
        con.close()
        self.stdout.write("Seeded the analytics database.")
