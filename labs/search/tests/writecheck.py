"""Run inside the app container as the server user: proves the database refuses writes.

Prints {"mode": "...", "<attempt>": "<outcome>", "products": n, "gift_cards": n}.
"""
import json
import os
import sqlite3
import stat

PATH = "/tmp/catalog.sqlite3"
ATTEMPTS = {
    "delete": "DELETE FROM catalog_product",
    "update": "UPDATE catalog_giftcard SET balance = 0",
    "drop": "DROP TABLE catalog_giftcard",
}

out = {"mode": oct(stat.S_IMODE(os.stat(PATH).st_mode))}
for name, sql in ATTEMPTS.items():
    conn = sqlite3.connect(PATH)
    try:
        conn.execute(sql)
        conn.commit()
        out[name] = "written"
    except sqlite3.Error as exc:
        out[name] = str(exc)
    finally:
        conn.close()

conn = sqlite3.connect(PATH)
out["products"] = conn.execute("SELECT count(*) FROM catalog_product").fetchone()[0]
out["gift_cards"] = conn.execute("SELECT count(*) FROM catalog_giftcard").fetchone()[0]
conn.close()
print(json.dumps(out))
