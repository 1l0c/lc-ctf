"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline         # normal use of the app, before the exploit
    python probe.py BASE_URL ssrf URL [URL..]  # what the status checker shows for each URL

Prints one JSON object with what it saw; the host-side test asserts on it.
"""
import html
import http.cookiejar
import json
import re
import socket
import sys
import urllib.error
import urllib.parse
import urllib.request

FLAG_RE = re.compile(r"FLAG\{")


def fetch(opener, url):
    try:
        r = opener.open(url, timeout=20)
        return r.status, r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


def card(page):
    """The status result, the error message or the form error, as plain text."""
    patterns = {
        "error": r'<div class="msg error">(.*?)</div>',
        "result": r"<pre>(.*?)</pre>",
        "form_error": r'<ul class="errorlist"[^>]*>(.*?)</ul>',
    }
    for kind, pattern in patterns.items():
        m = re.search(pattern, page, re.S)
        if m:
            return kind, " ".join(html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split())
    return None, ""


def check(opener, base, url):
    status, page = fetch(opener, f"{base}/?" + urllib.parse.urlencode({"url": url}))
    kind, text = card(page)
    return {"status": status, "kind": kind, "text": text, "flag": bool(FLAG_RE.search(page))}


def baseline(base):
    out = {}
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    pages = {}

    out["healthz"] = list(fetch(opener, f"{base}/healthz"))
    status, index = fetch(opener, f"{base}/")
    out["index_status"] = status
    pages["/"] = index
    out["form_fields"] = re.findall(r'<input[^>]*name="([^"]+)"', index)

    # A legitimate check of an intranet.corp service (the dashboard fetching its own status page).
    out["legit_check"] = check(opener, base, "http://intranet.corp:8000/healthz")

    out["refused"] = {u: check(opener, base, u) for u in [
        "file:///etc/passwd",
        "ftp://provisioning.internal/",
        "data:text/plain,hello",
        "http://example.com/",
        "http://provisioning.internal:9000/config",
    ]}

    status, console = fetch(opener, f"{base}/console/")
    pages["/console/"] = console
    out["console_status"] = status
    out["console_is_admin"] = "(admin)" in console
    out["console_flag"] = bool(FLAG_RE.search(console))

    # From the team network the internal names do not resolve and are not reachable.
    out["direct_from_team_network"] = {}
    for host, port in [("provisioning.internal", 9000), ("intranet.corp", 8000)]:
        try:
            socket.create_connection((host, port), timeout=3).close()
            out["direct_from_team_network"][host] = "open"
        except OSError as exc:
            out["direct_from_team_network"][host] = type(exc).__name__

    out["cookies"] = sorted(c.name for c in jar)
    out["other_paths"] = {}
    for path in ["/admin/", "/static/", "/media/", "/debug/", "/.env",
                 "/tools.sqlite3", "/lab.toml", "/does-not-exist"]:
        status, body = fetch(opener, f"{base}{path}")
        out["other_paths"][path] = status
        pages[path] = body
    out["debug_markers"] = [p for p, b in pages.items()
                            if "Traceback" in b or "DEBUG = True" in b or "settings.py" in b]

    out["flag_seen_on"] = [p for p, b in pages.items() if FLAG_RE.search(b)]
    out["flag_seen_on"] += ["legit_check"] if out["legit_check"]["flag"] else []
    out["flag_seen_on"] += [u for u, p in out["refused"].items() if p["flag"]]
    return out


def ssrf(base, *urls):
    opener = urllib.request.build_opener()
    return {u: check(opener, base, u) for u in urls}


if __name__ == "__main__":
    base, mode = sys.argv[1].rstrip("/"), sys.argv[2]
    if mode == "baseline":
        print(json.dumps(baseline(base)))
    else:
        print(json.dumps(ssrf(base, *sys.argv[3:])))
