"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline   # normal use of the portal, before the exploit
    python probe.py BASE_URL after      # the log after solve.py ran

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
    out["links_on_home"] = sorted(set(re.findall(r'href="(/[^"]*)"', body)))

    # Anonymous visitors are sent to the sign-in page.
    status, body, _, final = fetch(opener, f"{base}/account/")
    out["account_anonymous"] = path_of(final)

    # Sign in with the guest account from the description.
    page = fetch(opener, f"{base}/login/")[1]
    pages["/login/"] = page
    status, body, _, final = fetch(opener, f"{base}/login/", {
        "csrfmiddlewaretoken": csrf(page), "username": "visitor", "password": "visitor-2026"})
    out["visitor_login"] = {"final_path": path_of(final),
                            "own_note": "Your guest account expires" in body,
                            "links": sorted(set(re.findall(r'href="(/[^"]*)"', body)))}
    pages["visitor account"] = body

    # A wrong password is refused.
    o2, _ = client()
    page = fetch(o2, f"{base}/login/")[1]
    status, body, _, final = fetch(o2, f"{base}/login/", {
        "csrfmiddlewaretoken": csrf(page), "username": "admin", "password": "admin"})
    out["admin_wrong_password"] = {"final_path": path_of(final),
                                   "refused": "did not match" in body}
    pages["admin wrong password"] = body

    # Normal use of the reset feature, for the guest account and a nonexistent one.
    o3, jar3 = client()
    page = fetch(o3, f"{base}/password-reset/")[1]
    pages["/password-reset/"] = page
    replies = {}
    for name in ("visitor", "nobody-here"):
        status, body, _, final = fetch(o3, f"{base}/password-reset/", {
            "csrfmiddlewaretoken": csrf(page), "username": name})
        replies[name] = (path_of(final),
                         "If that account exists" in body)
        pages[f"reset requested for {name}"] = body
    out["reset_replies"] = replies
    out["cookies"] = sorted(c.name for c in jar) + sorted(c.name for c in jar3)

    # An invalid token is refused.
    status, body, _, final = fetch(client()[0],
                                   f"{base}/password-reset/confirm/?token=not-a-real-token")
    out["bad_token"] = {"final_path": path_of(final), "refused": "invalid or has expired" in body}
    status, body, _, final = fetch(client()[0], f"{base}/password-reset/confirm/")
    out["no_token"] = path_of(final)

    # Without a CSRF token the POST is refused.
    out["post_without_csrf"] = fetch(client()[0], f"{base}/password-reset/",
                                     {"username": "admin"})[0]

    # The operators' log page (in urls.py, not linked).
    status, log, _, _ = fetch(client()[0], f"{base}/ops/logs/")
    pages["/ops/logs/"] = log
    out["log_status"] = status
    tokens = re.findall(r"user=visitor\b[^\n]*?token=([A-Za-z0-9_-]+)", log)
    out["visitor_token_lengths"] = [len(t) for t in tokens]
    out["log_has_admin_link"] = bool(re.search(r"user=admin\b[^\n]*token=", log))
    out["log_has_priya_link"] = bool(re.search(r"user=priya\b[^\n]*token=", log))
    out["log_mentions_nobody"] = "nobody-here" in log

    # The old priya link from the seeded log was already used.
    m = re.search(r"user=priya\b[^\n]*?token=([A-Za-z0-9_-]+)", log)
    if m:
        status, body, _, final = fetch(client()[0],
                                       f"{base}/password-reset/confirm/?token={m.group(1)}")
        out["old_priya_link"] = path_of(final)
        pages["old priya link"] = body

    # The visitor's own fresh link signs the visitor in, once.
    if tokens:
        o4, _ = client()
        status, body, _, final = fetch(o4, f"{base}/password-reset/confirm/?token={tokens[0]}")
        out["visitor_link"] = {"final_path": path_of(final),
                               "signed_in_as": (re.search(r"Signed in as <strong>([^<]+)</strong>",
                                                          body) or [None, None])[1]}
        pages["visitor reset link"] = body
        status, body, _, final = fetch(client()[0],
                                       f"{base}/password-reset/confirm/?token={tokens[0]}")
        out["visitor_link_reused"] = path_of(final)

    # Typical places a flag or debug output could leak.
    out["other_paths"] = {}
    for path in ["/admin/", "/static/", "/media/", "/debug/", "/does-not-exist", "/.env",
                 "/audit.log", "/tmp/audit.log", "/ops/", "/ops/logs/audit.log",
                 "/accounts.sqlite3", "/lab.toml", "/logout/"]:
        status, body, _, _ = fetch(client()[0], f"{base}{path}")
        out["other_paths"][path] = status
        pages[path] = body
    out["debug_markers"] = [p for p, b in pages.items()
                            if "Traceback" in b or "DEBUG = True" in b or "settings.py" in b]
    out["flag_seen_on"] = [p for p, b in pages.items() if FLAG_RE.search(b)]
    return out


def after(base):
    log = fetch(client()[0], f"{base}/ops/logs/")[1]
    return {
        "admin_link_logged": bool(re.search(r"user=admin\b[^\n]*token=", log)),
        "admin_link_used": "password reset link used user=admin" in log,
        "flag_in_log": bool(FLAG_RE.search(log)),
    }


if __name__ == "__main__":
    base, mode = sys.argv[1].rstrip("/"), sys.argv[2]
    print(json.dumps({"baseline": baseline, "after": after}[mode](base)))
