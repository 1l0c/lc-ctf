"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline   # normal use of the newsroom, before the exploit
    python probe.py BASE_URL after      # the briefing page with a wrong code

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


def baseline(base):
    out = {}
    opener, jar = client()
    pages = {}

    status, body, _ = fetch(opener, f"{base}/healthz")
    out["healthz"] = [status, body]

    status, index, _ = fetch(opener, f"{base}/")
    pages["/"] = index
    out["index_status"] = status
    out["cards"] = index.count('class="card"')
    m = re.search(r'#(\d+) &middot; Finance[^<]*</div>\s*<p>Embargoed', index)
    out["embargoed_id"] = int(m.group(1)) if m else None
    out["list_hides_code"] = "embargo_code" not in index

    def cards(query):
        status, body, _ = fetch(opener, f"{base}/?{query}")
        pages["/?" + query] = body
        return status, body.count('class="card"')

    out["finance"] = cards("team=Finance")
    out["search"] = cards(urllib.parse.urlencode({"title__icontains": "travel"}))
    out["bad_field"] = cards("nonsense=1")
    out["bad_lookup"] = cards("title__nonsense=1")
    out["bad_regex"] = cards("embargo_code__regex=%5B")
    # Code never appears in a list: with an empty-string prefix every embargoed row matches.
    out["no_code_in_any_page"] = not any(re.search(r"\b[A-H]{6}\b", b) for b in pages.values())

    status, brief, _ = fetch(opener, f"{base}/briefing/")
    pages["/briefing/"] = brief
    out["briefing_says_alphabet"] = "A to H" in brief
    out["cookies"] = sorted(c.name for c in jar)
    status, body, _ = fetch(opener, f"{base}/briefing/",
                            {"csrfmiddlewaretoken": csrf(brief), "code": "AAAAAA"})
    pages["wrong code"] = body
    out["wrong_code_rejected"] = status == 200 and "not valid" in body
    out["post_without_csrf"] = fetch(client()[0], f"{base}/briefing/", {"code": "AAAAAA"})[0]

    out["other_paths"] = {}
    for path in ["/admin/", "/static/", "/media/", "/debug/", "/does-not-exist", "/.env",
                 "/newsroom.sqlite3", "/tmp/newsroom.sqlite3", "/lab.toml"]:
        status, body, _ = fetch(opener, f"{base}{path}")
        out["other_paths"][path] = status
        pages[path] = body
    out["debug_markers"] = [p for p, b in pages.items()
                            if "Traceback" in b or "DEBUG = True" in b or "settings.py" in b]
    out["flag_seen_on"] = [p for p, b in pages.items() if FLAG_RE.search(b)]
    out["cookies_after"] = sorted(c.name for c in jar)
    return out


def after(base):
    opener, _ = client()
    page = fetch(opener, f"{base}/briefing/")[1]
    status, body, _ = fetch(opener, f"{base}/briefing/",
                            {"csrfmiddlewaretoken": csrf(page), "code": "AAAAAA"})
    return {"flag_on_wrong_code": bool(FLAG_RE.search(body))}


if __name__ == "__main__":
    base, mode = sys.argv[1].rstrip("/"), sys.argv[2]
    print(json.dumps({"baseline": baseline, "after": after}[mode](base)))
