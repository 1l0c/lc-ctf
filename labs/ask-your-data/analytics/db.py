"""Runs the model-written SQL against the analytics database.

The connection is opened read-only (so the model's query can never write), ATTACH is rejected,
and the number of rows returned is capped. It does NOT restrict which tables may be read.
"""
import sqlite3

from django.conf import settings

ROW_CAP = 50


class QueryError(Exception):
    pass


def _connect():
    path = settings.DATABASES["default"]["NAME"]
    con = sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)
    con.execute("PRAGMA query_only = ON")
    return con


def run_query(sql):
    """Run a single read-only SELECT and return (columns, rows)."""
    statement = sql.strip().rstrip(";").strip()
    lowered = statement.lower()
    if not lowered.startswith("select") and not lowered.startswith("with"):
        raise QueryError("Only SELECT queries are allowed.")
    if ";" in statement:
        raise QueryError("Only a single statement is allowed.")
    if "attach" in lowered:
        raise QueryError("ATTACH is not allowed.")
    con = _connect()
    try:
        cur = con.execute(statement)
        columns = [d[0] for d in cur.description] if cur.description else []
        rows = cur.fetchmany(ROW_CAP)
    except sqlite3.Error as exc:
        raise QueryError(str(exc)) from exc
    finally:
        con.close()
    return columns, rows
