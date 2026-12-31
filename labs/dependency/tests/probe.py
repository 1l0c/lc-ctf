"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline   # normal use of the portal, before the exploit

Prints one JSON object with what it saw; the host-side test asserts on it.
"""
import base64
import http.cookiejar
import json
import re
import sys
import urllib.error
import urllib.parse
import urllib.request

FLAG_RE = re.compile(r"FLAG\{")
TOKEN_COOKIE = "dependency_token"


def client():
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar)), jar


def fetch(opener, url, data=None):
    try:
        r = opener.open(url, data=urllib.parse.urlencode(data).encode() if data else None,
                        timeout=10)
        return r.status, r.read().decode(errors="replace"), r.geturl()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace"), url


def csrf(page):
    return re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page).group(1)


def role_from_token(value):
    payload = value.split(".")[0]
    payload += "=" * (-len(payload) % 4)
    try:
        return json.loads(base64.urlsafe_b64decode(payload)).get("role")
    except (ValueError, TypeError):
        return None


def baseline(base):
    out = {"flag_seen_on": []}
    pages = {}
    opener, jar = client()

    status, body, _ = fetch(opener, f"{base}/healthz")
    out["healthz"] = [status, body]

    status, index, _ = fetch(opener, f"{base}/")
    out["index_status"] = status
    pages["/"] = index

    # Sign in with the demo viewer account.
    status, dash, final = fetch(opener, f"{base}/login/", {
        "csrfmiddlewaretoken": csrf(index),
        "username": "viewer",
        "password": "viewer-demo-2026",
    })
    pages["viewer dashboard"] = dash
    out["login_redirect_path"] = urllib.parse.urlsplit(final).path
    out["cookies_after_login"] = sorted(c.name for c in jar)
    token = next((c.value for c in jar if c.name == TOKEN_COOKIE), "")
    out["viewer_role"] = role_from_token(token)
    out["viewer_dashboard_shows_flag"] = bool(FLAG_RE.search(dash))
    out["viewer_sees_locked"] = "need an administrator" in dash

    # Without a CSRF token the login POST is refused.
    status, _, _ = fetch(client()[0], f"{base}/login/",
                         {"username": "viewer", "password": "viewer-demo-2026"})
    out["post_without_csrf"] = status

    out["other_paths"] = {}
    for path in ["/admin/", "/static/", "/media/", "/.env", "/lab.toml", "/wheels/",
                 "/billing/", "/login/"]:
        status, body, _ = fetch(opener, f"{base}{path}")
        out["other_paths"][path] = status
        pages[path] = body

    out["debug_markers"] = [p for p, b in pages.items()
                            if "Traceback" in b or "DEBUG = True" in b or "settings.py" in b]
    out["flag_seen_on"] = [p for p, b in pages.items() if FLAG_RE.search(b)]
    return out


if __name__ == "__main__":
    base, mode = sys.argv[1].rstrip("/"), sys.argv[2]
    print(json.dumps({"baseline": baseline}[mode](base)))
