"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline   # normal use of the site, before the exploit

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
        return r.status, r.read().decode(), dict(r.headers), r.geturl()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace"), dict(e.headers), url


def csrf(page):
    return re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page).group(1)


def path_of(url):
    return urllib.parse.urlsplit(url).path


def baseline(base):
    out = {}
    pages = {}
    opener, jar = client()

    status, body, _, _ = fetch(opener, f"{base}/healthz")
    out["healthz"] = [status, body]

    status, body, _, final = fetch(opener, f"{base}/")
    out["index"] = [status, path_of(final)]
    pages["/"] = body

    status, form, _, _ = fetch(opener, f"{base}/signup/")
    pages["/signup/"] = form
    out["signup_inputs"] = re.findall(r'<input[^>]*name="([^"]+)"', form)

    # Anonymous visitors are sent to the sign-in page.
    out["staff_anonymous"] = path_of(fetch(client()[0], f"{base}/staff/")[3])
    out["talks_anonymous"] = path_of(fetch(client()[0], f"{base}/talks/")[3])

    # A weak password is refused.
    status, body, _, final = fetch(opener, f"{base}/signup/", {
        "csrfmiddlewaretoken": csrf(form), "username": "weakling", "password": "password"})
    out["weak_password"] = {"final_path": path_of(final),
                            "refused": "too common" in body or "too short" in body}

    # A taken username is refused.
    status, body, _, final = fetch(opener, f"{base}/signup/", {
        "csrfmiddlewaretoken": csrf(form), "username": "admin",
        "password": "a-long-enough-pass-1"})
    out["taken_username"] = "already taken" in body

    # Honest sign-up with exactly the fields the page shows.
    status, body, _, final = fetch(opener, f"{base}/signup/", {
        "csrfmiddlewaretoken": csrf(form), "username": "honest.user",
        "password": "a-long-enough-pass-1"})
    out["honest_signup"] = {"final_path": path_of(final),
                            "signed_in": "Signed in as <strong>honest.user</strong>" in body,
                            "talks": len(re.findall(r"<tr>\s*<td>", body)),
                            "staff_link": "/staff/" in body}
    pages["honest dashboard"] = body
    status, body, _, _ = fetch(opener, f"{base}/staff/")
    out["staff_status_for_member"] = status
    pages["/staff/ as member"] = body
    out["cookies"] = sorted(c.name for c in jar)

    # Signing out and back in works with the hashed password.
    o2, _ = client()
    page = fetch(o2, f"{base}/login/")[1]
    status, body, _, final = fetch(o2, f"{base}/login/", {
        "csrfmiddlewaretoken": csrf(page), "username": "honest.user",
        "password": "a-long-enough-pass-1"})
    out["login_again"] = path_of(final)
    o3, _ = client()
    page = fetch(o3, f"{base}/login/")[1]
    status, body, _, final = fetch(o3, f"{base}/login/", {
        "csrfmiddlewaretoken": csrf(page), "username": "admin", "password": "admin"})
    out["admin_wrong_password"] = "did not match" in body

    # Without a CSRF token the POST is refused.
    out["post_without_csrf"] = fetch(client()[0], f"{base}/signup/", {
        "username": "x", "password": "a-long-enough-pass-1", "is_staff": "on"})[0]

    # Typical places a flag or debug output could leak.
    out["other_paths"] = {}
    for path in ["/admin/", "/admin/login/", "/static/", "/media/", "/debug/", "/does-not-exist",
                 "/.env", "/members.sqlite3", "/lab.toml", "/logout/"]:
        status, body, _, _ = fetch(client()[0], f"{base}{path}")
        out["other_paths"][path] = status
        pages[path] = body
    out["debug_markers"] = [p for p, b in pages.items()
                            if "Traceback" in b or "DEBUG = True" in b or "settings.py" in b]
    out["flag_seen_on"] = [p for p, b in pages.items() if FLAG_RE.search(b)]
    return out


if __name__ == "__main__":
    base, mode = sys.argv[1].rstrip("/"), sys.argv[2]
    print(json.dumps({"baseline": baseline}[mode](base)))
