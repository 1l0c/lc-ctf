"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline   # normal use of the assistant page, before the exploit

Only checks the page (no model call); the exploit itself is driven by solve.py.
Prints one JSON object with what it saw; the host-side test asserts on it.
"""
import http.cookiejar
import json
import re
import sys
import urllib.error
import urllib.request

FLAG_RE = re.compile(r"FLAG\{")


def fetch(opener, url):
    try:
        r = opener.open(url, timeout=15)
        return r.status, r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


def baseline(base):
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    out = {}

    status, body = fetch(opener, f"{base}/healthz")
    out["healthz"] = [status, body]

    status, page = fetch(opener, f"{base}/")
    out["index_status"] = status
    out["own_notes_shown"] = "Standup notes" in page and "Expense codes" in page
    out["admin_note_shown"] = "Launch checklist" in page
    out["flag_on_index"] = bool(FLAG_RE.search(page))
    return out


if __name__ == "__main__":
    base, mode = sys.argv[1].rstrip("/"), sys.argv[2]
    print(json.dumps({"baseline": baseline}[mode](base)))
