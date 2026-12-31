import sqlite3

from django.apps import AppConfig
from django.db.backends.signals import connection_created

# No value the catalogue stores or shows comes anywhere near this; it keeps one runaway
# query from using up the container's memory.
MAX_VALUE_BYTES = 1_000_000


def limit_sqlite(sender, connection, **kwargs):
    if connection.vendor == "sqlite":
        connection.connection.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, MAX_VALUE_BYTES)


class CatalogConfig(AppConfig):
    name = "catalog"
    verbose_name = "Office supplies catalogue"

    def ready(self):
        connection_created.connect(limit_sqlite)
