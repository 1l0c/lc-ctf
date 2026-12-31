"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline   # normal use of the thread, before the exploit

Prints one JSON object with what it saw; the host-side test asserts on it. It sets the Host
header to the public origin (as the gateway does), reconstructed from the app's `p<port>` alias.
"""
import http.cookiejar
import json
import re
import sys
import urllib.error
import urllib.request
from urllib.parse import urlsplit

FLAG_RE = re.compile(r"FLAG\{")
LEAK_MARKERS = ("SECRET_KEY", "DJANGO_SETTINGS", "ENGINE", "Traceback (most recent call last)")


def public_host(base):
    parts = urlsplit(base)
    host = parts.hostname or "127.0.0.1"
    m = re.fullmatch(r"p(\d+)", host)
    return f"127.0.0.1:{m.group(1)}" if m else parts.netloc


def main():
    base = sys.argv[1].rstrip("/")
    host = public_host(base)
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))

    def fetch(path, data=None, ctype="application/json"):
        body = None
        headers = {"Host": host}
        if data is not None:
            body = data if isinstance(data, bytes) else json.dumps(data).encode()
            headers["Content-Type"] = ctype
        req = urllib.request.Request(base + path, data=body,
                                     method="POST" if data is not None else "GET", headers=headers)
        try:
            r = opener.open(req, timeout=15)
            return r.status, r.read().decode(errors="replace")
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode(errors="replace")

    out = {}
    pages = {}

    status, body = fetch("/healthz")
    out["healthz"] = [status, body]

    status, body = fetch("/api/comments")
    pages["/api/comments"] = body
    comments = json.loads(body)
    out["comments_count"] = len(comments)

    status, body = fetch("/api/me")
    out["me_status"] = status
    pages["/api/me"] = body

    status, body = fetch("/api/admin/secret")
    out["admin_secret_status"] = status
    pages["/api/admin/secret"] = body

    status, body = fetch("/")
    out["index_status"] = status
    pages["/"] = body

    status, body = fetch("/login/")
    out["login_status"] = status
    pages["/login/"] = body

    status, body = fetch("/api/bot-status")
    out["bot_status_code"] = status
    try:
        out["bot_status_state"] = json.loads(body).get("state")
    except ValueError:
        out["bot_status_state"] = None
    pages["/api/bot-status"] = body

    # A normal comment can be posted and shows up.
    status, _ = fetch("/api/comments", {"author": "dana", "body": "See you at the demo."})
    out["post_status"] = status
    _, body = fetch("/api/comments")
    after = json.loads(body)
    out["post_appears"] = any(c["body"] == "See you at the demo." for c in after)
    out["comments_count_after_post"] = len(after)

    # A posted comment is returned verbatim (the server does not render or alter it); the
    # rendering happens in the browser, which is where the bug lives.
    status, _ = fetch("/api/comments", {"author": "x", "body": "<b>hi</b>"})
    _, body = fetch("/api/comments")
    out["html_body_stored_verbatim"] = any(c["body"] == "<b>hi</b>" for c in json.loads(body))

    # Typical places a flag, debug output or source could leak.
    out["other_paths"] = {}
    for path in ["/admin/", "/static/", "/config/settings.py", "/board/views.py",
                 "/..%2f..%2fconfig/settings.py", "/_nuxt/..%2f..%2fconfig/settings.py",
                 "/api/admin/secret", "/does-not-exist", "/comments.sqlite3",
                 "/tmp/comments.sqlite3", "/lab.toml", "/solve.py"]:
        status, body = fetch(path)
        out["other_paths"][path] = status
        pages[path] = body

    out["cookies"] = sorted(c.name for c in jar)
    out["flag_seen_on"] = [p for p, b in pages.items() if FLAG_RE.search(b)]
    out["leak_seen_on"] = [p for p, b in pages.items()
                           if any(m in b for m in LEAK_MARKERS)]
    print(json.dumps(out))


if __name__ == "__main__":
    main()
