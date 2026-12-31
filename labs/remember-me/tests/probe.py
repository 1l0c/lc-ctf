"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline   # normal use of the portal, without forging anything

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
COOKIE = "remember-me_user"
DEMO = {"username": "demo", "password": "demo-portal-2026"}


def client():
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar)), jar


def fetch(opener, url, data=None, headers=None):
    req = urllib.request.Request(url, data=urllib.parse.urlencode(data).encode() if data else None,
                                 headers=headers or {})
    try:
        r = opener.open(req, timeout=10)
        return r.status, r.read().decode(), dict(r.headers), r.geturl()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace"), dict(e.headers), url


def csrf(page):
    return re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page).group(1)


def b64(obj):
    return base64.b64encode(json.dumps(obj).encode()).decode()


def login(opener, base, creds):
    page = fetch(opener, f"{base}/login/")[1]
    return fetch(opener, f"{base}/login/", {"csrfmiddlewaretoken": csrf(page), **creds})


def baseline(base):
    out = {}
    pages = {}
    opener, jar = client()

    status, body, _, _ = fetch(opener, f"{base}/healthz")
    out["healthz"] = [status, body]

    status, pages["/ (guest)"], _, _ = fetch(opener, f"{base}/")
    out["guest_home"] = status
    status, pages["/console/ (guest)"], _, _ = fetch(opener, f"{base}/console/")
    out["guest_console"] = status

    # Wrong password: refused, nothing remembered.
    status, body, _, final = login(opener, base, {"username": "demo", "password": "nope"})
    pages["wrong password"] = body
    out["wrong_password"] = {"refused": "Wrong username or password" in body,
                             "remembered": any(c.name == COOKIE for c in jar)}
    status, body, _, final = login(opener, base, {"username": "admin", "password": "admin"})
    pages["admin guess"] = body
    out["admin_guess_refused"] = "Wrong username or password" in body

    # Demo sign-in.
    status, body, _, final = login(opener, base, DEMO)
    pages["demo login"] = body
    out["demo_login"] = {"final_path": urllib.parse.urlsplit(final).path,
                         "welcome": "Welcome back, demo" in body}
    cookie = next((c for c in jar if c.name == COOKIE), None)
    out["remember_cookie"] = {
        "value": cookie.value if cookie else None,
        "httponly": bool(cookie and cookie.has_nonstandard_attr("HttpOnly")),
        "path": cookie.path if cookie else None,
        "quoted": bool(cookie and cookie.value.startswith('"')),
    }
    if cookie:
        out["demo_profile"] = json.loads(base64.b64decode(cookie.value + "=" * (-len(cookie.value) % 4)))
    status, pages["/console/ (demo)"], _, _ = fetch(opener, f"{base}/console/")
    out["demo_console"] = status
    out["cookies_after_login"] = sorted(c.name for c in jar)

    # Broken cookies fail closed (guest), never a server error.
    out["malformed"] = {}
    for label, value in {
        "not base64": "!!!%%%",
        "base64 of text": base64.b64encode(b"hello").decode(),
        "json list": b64(["admin"]),
        "role is a list": b64({"id": 1, "username": "x", "role": ["admin"]}),
        "role is Admin": b64({"id": 1, "username": "x", "role": "Admin"}),
        "empty": "",
    }.items():
        status, body, _, _ = fetch(urllib.request.build_opener(), f"{base}/console/",
                                   headers={"Cookie": f"{COOKIE}={value}"})
        out["malformed"][label] = status
        pages[f"malformed {label}"] = body

    # Sign out forgets the visitor.
    page = pages["/console/ (demo)"]
    status, body, _, _ = fetch(opener, f"{base}/logout/", {"csrfmiddlewaretoken": csrf(page)})
    out["logout"] = {"guest_again": "Browsing as a guest" in body,
                     "cookie_gone": not any(c.name == COOKIE for c in jar)}

    status, _, _, _ = fetch(client()[0], f"{base}/login/", DEMO)
    out["post_without_csrf"] = status

    out["other_paths"] = {}
    for path in ["/admin/", "/static/", "/media/", "/debug/", "/does-not-exist", "/.env",
                 "/portal.sqlite3", "/tmp/portal.sqlite3", "/lab.toml", "/console"]:
        status, body, _, _ = fetch(opener, f"{base}{path}")
        out["other_paths"][path] = status
        pages[path] = body
    out["debug_markers"] = [p for p, b in pages.items()
                            if "Traceback" in b or "DEBUG = True" in b or "settings.py" in b]
    out["flag_seen_on"] = [p for p, b in pages.items() if FLAG_RE.search(b)]
    return out


if __name__ == "__main__":
    base, mode = sys.argv[1].rstrip("/"), sys.argv[2]
    print(json.dumps({"baseline": baseline}[mode](base)))
