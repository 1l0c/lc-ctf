"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline   # normal use of the portal, before the exploit
    python probe.py BASE_URL after      # after solve.py ran

Prints one JSON object with what it saw; the host-side test asserts on it.
"""
import http.cookiejar
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

FLAG_RE = re.compile(r"FLAG\{")


def client():
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar)), jar


def fetch(opener, url, data=None):
    try:
        r = opener.open(url, data=urllib.parse.urlencode(data).encode() if data else None,
                        timeout=10)
        return r.status, r.read().decode(), r.geturl()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace"), url


def csrf(page):
    return re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page).group(1)


def post(opener, base, path, data):
    page = fetch(opener, f"{base}{path}")[1]
    return fetch(opener, f"{base}{path}", {"csrfmiddlewaretoken": csrf(page), **data})


def baseline(base):
    out = {}
    opener, jar = client()
    pages = {}
    status, body, _ = fetch(opener, f"{base}/healthz")
    out["healthz"] = [status, body]
    for path in ["/", "/reset/", "/reset/confirm/"]:
        status, body, _ = fetch(opener, f"{base}{path}")
        out.setdefault("statuses", {})[path] = status
        pages[path] = body

    # A wrong token is refused, and no flag is shown.
    status, body, _ = post(opener, base, "/reset/confirm/", {"username": "admin", "token": "0" * 32})
    out["wrong_token_rejected"] = "not valid or has expired" in body
    pages["wrong token"] = body

    # Unknown user: generic message, no reference.
    status, body, _ = post(opener, base, "/reset/", {"username": "nobody"})
    out["unknown_user_reference"] = "<dt>Reference</dt>" in body
    pages["unknown user"] = body

    # The reset request for admin: what the confirmation page shows.
    status, body, _ = post(opener, base, "/reset/", {"username": "admin"})
    pages["admin reset"] = body
    m = re.search(r"<dt>Requested at</dt><dd>(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d) UTC</dd>", body)
    out["requested_at"] = m.group(1) if m else None
    m = re.search(r"<dt>Unix time</dt><dd>(\d+)</dd>", body)
    out["unix_time"] = int(m.group(1)) if m else None
    m = re.search(r"<dt>Reference</dt><dd>#(\d+)</dd>", body)
    out["reference"] = int(m.group(1)) if m else None
    out["token_on_page"] = bool(re.search(r"\b[0-9a-f]{32}\b", body))

    # A guess of the wrong text does not work.
    status, body, _ = post(opener, base, "/reset/confirm/", {"username": "admin", "token": "admin"})
    out["plain_guess_rejected"] = "not valid or has expired" in body
    pages["plain guess"] = body

    out["post_without_csrf"] = fetch(client()[0], f"{base}/reset/",
                                     {"username": "admin"})[0]
    out["cookies"] = sorted(c.name for c in jar)

    out["other_paths"] = {}
    for path in ["/admin/", "/static/", "/media/", "/debug/", "/mail/", "/outbox/", "/logs/",
                 "/reset/sent/", "/does-not-exist", "/.env", "/reset.sqlite3",
                 "/tmp/reset.sqlite3", "/lab.toml"]:
        status, body, _ = fetch(opener, f"{base}{path}")
        out["other_paths"][path] = status
        pages[path] = body
    out["debug_markers"] = [p for p, b in pages.items()
                            if "Traceback" in b or "DEBUG = True" in b or "settings.py" in b]
    out["flag_seen_on"] = [p for p, b in pages.items() if FLAG_RE.search(b)]
    return out


def after(base):
    # Nothing is persisted in the portal about who got the flag; just confirm the pages
    # still do not show it to an anonymous visitor.
    opener, _ = client()
    out = {}
    for path in ["/", "/reset/", "/reset/confirm/"]:
        out[path] = bool(FLAG_RE.search(fetch(opener, f"{base}{path}")[1]))
    return out


if __name__ == "__main__":
    base, mode = sys.argv[1].rstrip("/"), sys.argv[2]
    print(json.dumps({"baseline": baseline, "after": after}[mode](base)))
