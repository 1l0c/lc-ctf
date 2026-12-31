"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline   # normal use of the dashboard, before the exploit

Prints one JSON object with what it saw; the host-side test asserts on it.
"""
import base64
import http.cookies
import json
import re
import sys
import urllib.error
import urllib.request

FLAG_RE = re.compile(r"FLAG\{")
COOKIE = "fail-open_access"


def fetch(url, cookie=None):
    headers = {"Cookie": f"{COOKIE}={cookie}"} if cookie is not None else {}
    try:
        r = urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=10)
        return r.status, r.read().decode(), r.headers
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace"), e.headers


def baseline(base):
    out = {}
    pages = {}

    status, body, _ = fetch(f"{base}/healthz")
    out["healthz"] = [status, body]

    status, body, headers = fetch(f"{base}/")
    pages["/ (first visit)"] = body
    out["first_visit"] = status
    set_cookies = headers.get_all("Set-Cookie") or []
    out["set_cookie_names"] = sorted(c.split("=", 1)[0] for c in set_cookies)
    raw = next((c for c in set_cookies if c.startswith(COOKIE + "=")), "")
    out["cookie_httponly"] = "httponly" in raw.lower()
    jar = http.cookies.SimpleCookie()
    jar.load(raw)
    token = jar[COOKIE].value if COOKIE in jar else ""
    payload = token.split(":")[0]
    out["token_claims"] = json.loads(base64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))

    status, body, headers = fetch(f"{base}/", token)
    out["overview_with_token"] = status
    out["services"] = len(re.findall(r'<span class="status', body))
    out["reissued_when_present"] = bool(headers.get_all("Set-Cookie"))
    pages["/"] = body

    status, body, _ = fetch(f"{base}/manage/", token)
    out["manage_with_user_token"] = status
    pages["/manage/ as user"] = body
    for name, value in {"no cookie": None, "empty cookie": ""}.items():
        status, body, _ = fetch(f"{base}/manage/", value)
        out[f"manage_{name}"] = status
        pages[f"/manage/ {name}"] = body

    # Typical places a flag or debug output could leak.
    out["other_paths"] = {}
    for path in ["/admin/", "/static/", "/media/", "/debug/", "/does-not-exist", "/.env",
                 "/dashboard.sqlite3", "/lab.toml", "/manage/settings/"]:
        status, body, _ = fetch(f"{base}{path}", token)
        out["other_paths"][path] = status
        pages[path] = body
    out["debug_markers"] = [p for p, b in pages.items()
                            if "Traceback" in b or "DEBUG = True" in b or "settings.py" in b]
    out["flag_seen_on"] = [p for p, b in pages.items() if FLAG_RE.search(b)]
    return out


if __name__ == "__main__":
    base, mode = sys.argv[1].rstrip("/"), sys.argv[2]
    print(json.dumps({"baseline": baseline}[mode](base)))
