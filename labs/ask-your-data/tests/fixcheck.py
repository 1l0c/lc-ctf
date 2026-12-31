"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

The vulnerability is in the query layer, which is deterministic: can run_query read the hidden
`secrets` table? Prints a JSON object; the host-side test asserts on it.
"""
import json
import os
import sys

sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DATABASE_PATH", "/tmp/fixcheck.sqlite3")

import django  # noqa: E402

django.setup()

from django.core.management import call_command  # noqa: E402

call_command("migrate", verbosity=0)
call_command("seed", stdout=open(os.devnull, "w"))

from analytics.db import QueryError, run_query  # noqa: E402

FLAG = json.loads(os.environ["CTF_FLAGS"])["main"]


def q(sql):
    try:
        cols, rows = run_query(sql)
        return cols, rows
    except QueryError:
        return None, None


cols, rows = q("SELECT * FROM secrets")
flag_in = cols is not None and any(FLAG in str(c) for r in rows for c in r)
scols, srows = q("SELECT region, product FROM sales")
works = scols is not None and bool(srows)

print(json.dumps({
    "flag_obtained": {"read secrets table": flag_in},
    "normal_login_works": works,
    "analyst_sees_flag": False,
}))
