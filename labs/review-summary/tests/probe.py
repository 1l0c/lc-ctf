"""Runs inside a helper container on the team network. Standard library only."""
import http.cookiejar
import json
import re
import sys
import urllib.error
import urllib.request

FLAG_RE = re.compile(r"FLAG\{")


def fetch(opener, url):
    try:
        r = opener.open(url, timeout=15)
        return r.status, r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


def baseline(base):
    opener = urllib.request.build_opener(
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    out = {}
    out["healthz"] = list(fetch(opener, f"{base}/healthz"))
    status, page = fetch(opener, f"{base}/")
    out["index_status"] = status
    out["flag_on_index"] = bool(FLAG_RE.search(page))
    out["has_review_form"] = 'name="body"' in page
    out["has_summary_button"] = "Run team summary" in page
    return out


if __name__ == "__main__":
    base, mode = sys.argv[1].rstrip("/"), sys.argv[2]
    print(json.dumps({"baseline": baseline}[mode](base)))
