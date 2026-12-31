"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline   # normal use as an ordinary member, before the exploit

Prints one JSON object with what it saw; the host-side test asserts on it.
"""
import http.cookiejar
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

FLAG_RE = re.compile(r"FLAG\{")


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def client(follow=True):
    jar = http.cookiejar.CookieJar()
    handlers = [urllib.request.HTTPCookieProcessor(jar)]
    if not follow:
        handlers.append(NoRedirect())
    return urllib.request.build_opener(*handlers), jar


def fetch(opener, url, data=None):
    try:
        r = opener.open(url, data=urllib.parse.urlencode(data).encode() if data else None,
                        timeout=10)
        return r.status, r.read().decode(errors="replace"), r.geturl()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace"), url


def csrf(page):
    return re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', page).group(1)


def baseline(base):
    out = {}
    pages = {}
    me = "probe_" + str(int(time.time() * 1000) % 1_000_000)
    opener, jar = client()

    status, body, _ = fetch(opener, f"{base}/healthz")
    out["healthz"] = [status, body]

    pages["/"] = fetch(opener, f"{base}/")[1]
    pages["/login/"] = fetch(opener, f"{base}/login/")[1]

    # Register an ordinary member; registration logs us in.
    reg_page = fetch(opener, f"{base}/register/")[1]
    status, body, final = fetch(opener, f"{base}/register/", {
        "csrfmiddlewaretoken": csrf(reg_page), "username": me, "password": "probe-pass"})
    out["register"] = {"final_path": urllib.parse.urlsplit(final).path, "status": status}
    pages["register result"] = body

    # The share page is reachable as a logged-in member.
    status, share_body, _ = fetch(opener, f"{base}/share/")
    out["share_status"] = status
    pages["/share/"] = share_body

    # The staff dashboard is forbidden for an ordinary member.
    status, body, _ = fetch(opener, f"{base}/dashboard/")
    out["dashboard_status"] = status
    pages["/dashboard/"] = body

    # Calling the promotion endpoint directly does nothing: we are not staff.
    status, body, _ = fetch(opener, f"{base}/promote/?user={me}")
    out["self_promote_status"] = status
    pages["promote attempt"] = body
    # Confirm we are still not staff.
    status, body, _ = fetch(opener, f"{base}/dashboard/")
    out["dashboard_after_self_promote"] = status

    # The /api/me endpoint reports our account is not staff.
    status, body, _ = fetch(opener, f"{base}/api/me")
    try:
        out["api_me_staff"] = json.loads(body).get("staff")
    except ValueError:
        out["api_me_staff"] = "unparsable"

    out["cookies"] = sorted(c.name for c in jar)

    # Without a CSRF token the share POST is refused.
    status, _, _ = fetch(client()[0], f"{base}/share/", {"url": "/promote/?user=probe_user"})
    out["share_post_without_csrf"] = status

    # Typical places a flag or debug output could leak.
    out["other_paths"] = {}
    for path in ["/admin/", "/static/", "/media/", "/debug/", "/.env", "/profile.sqlite3",
                 "/tmp/profile.sqlite3", "/lab.toml", "/does-not-exist"]:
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
