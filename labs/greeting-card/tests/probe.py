"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline   # normal use of the studio, before the exploit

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
        return r.status, r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


def csrf(page):
    return re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page).group(1)


def baseline(base):
    out = {}
    pages = {}
    opener, jar = client()

    status, body = fetch(opener, f"{base}/healthz")
    out["healthz"] = [status, body]

    status, form = fetch(opener, f"{base}/")
    out["index_status"] = status
    pages["/"] = form

    # A normal card: a merge field is expanded, which shows template rendering is happening.
    status, card = fetch(opener, f"{base}/", {
        "csrfmiddlewaretoken": csrf(form),
        "recipient": "Sam",
        "message": "Happy birthday {{ recipient }}!",
    })
    pages["card"] = card
    out["merge_field_expanded"] = "Happy birthday Sam!" in card
    m = re.search(r'<p class="to">(\w+)', card)
    out["address_word"] = m.group(1) if m else None
    out["cookies_after_post"] = sorted(c.name for c in jar)

    # Without a CSRF token the POST is refused.
    status, _ = fetch(client()[0], f"{base}/",
                      {"recipient": "x", "message": "hi"})
    out["post_without_csrf"] = status

    out["other_paths"] = {}
    for path in ["/admin/", "/static/", "/media/", "/.env", "/lab.toml", "/cards/"]:
        status, b = fetch(opener, f"{base}{path}")
        out["other_paths"][path] = status
        pages[path] = b

    out["flag_seen_on"] = [p for p, b in pages.items() if FLAG_RE.search(b)]
    return out


if __name__ == "__main__":
    base, mode = sys.argv[1].rstrip("/"), sys.argv[2]
    print(json.dumps({"baseline": baseline}[mode](base)))
