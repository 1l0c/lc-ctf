"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline         # normal use of the app, before the exploit
    python probe.py BASE_URL ssrf URL [URL..]  # what the preview shows for each URL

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
    """The preview card, the error message or the form error, as plain text."""
    patterns = {
        "preview": r'<article class="card preview">(.*?)</article>',
        "error": r'<div class="msg error">(.*?)</div>',
        "form_error": r'<ul class="errorlist"[^>]*>(.*?)</ul>',
    }
    for kind, pattern in patterns.items():
        m = re.search(pattern, page, re.S)
        if m:
            return kind, " ".join(html.unescape(re.sub(r"<[^>]+>", " ", m.group(1))).split())
    return None, ""


def preview(opener, base, url):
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
    out["samples"] = [html.unescape(s) for s in re.findall(r"<code>([^<]+)</code>", index)]
    out["form_fields"] = re.findall(r'<input[^>]*name="([^"]+)"', index)

    out["sample_previews"] = [preview(opener, base, s) for s in out["samples"]]
    for path in ["/blog/", "/blog/welcome/", "/equipment/"]:
        status, pages[path] = fetch(opener, f"{base}{path}")
        out[f"status {path}"] = status
    out["equipment_rows"] = len(re.findall(r"<tr><td>", pages["/equipment/"]))

    out["refused"] = {u: preview(opener, base, u) for u in [
        "file:///etc/passwd", "ftp://inventory.internal/", "gopher://inventory.internal:8080/",
        "data:text/plain,hello", "http://example.com/"]}

    # The internal service as seen through the preview (observe question), no flag yet.
    root = preview(opener, base, "http://inventory.internal:8080/")
    out["inventory_root"] = root
    try:
        text = root["text"]
        out["inventory_endpoints"] = len(
            json.loads(text[text.index("{"):text.rindex("}") + 1])["endpoints"])
    except (ValueError, KeyError, IndexError):
        out["inventory_endpoints"] = None

    # From the team network the internal names do not resolve.
    out["direct_from_team_network"] = {}
    for host, port in [("inventory.internal", 8080), ("news.internal", 8000)]:
        try:
            socket.create_connection((host, port), timeout=3).close()
            out["direct_from_team_network"][host] = "open"
        except OSError as exc:
            out["direct_from_team_network"][host] = type(exc).__name__

    out["cookies"] = sorted(c.name for c in jar)
    out["other_paths"] = {}
    for path in ["/admin/", "/static/", "/media/", "/debug/", "/api/admin/suppliers/",
                 "/does-not-exist", "/.env", "/newsroom.sqlite3", "/lab.toml"]:
        status, body = fetch(opener, f"{base}{path}")
        out["other_paths"][path] = status
        pages[path] = body
    out["debug_markers"] = [p for p, b in pages.items()
                            if "Traceback" in b or "DEBUG = True" in b or "settings.py" in b]
    out["flag_seen_on"] = [p for p, b in pages.items() if FLAG_RE.search(b)]
    out["flag_seen_on"] += [s for s, p in zip(out["samples"], out["sample_previews"]) if p["flag"]]
    out["flag_seen_on"] += [u for u, p in out["refused"].items() if p["flag"]]
    if root["flag"]:
        out["flag_seen_on"].append("inventory root")
    return out


def ssrf(base, *urls):
    opener = urllib.request.build_opener()
    return {u: preview(opener, base, u) for u in urls}


if __name__ == "__main__":
    base, mode = sys.argv[1].rstrip("/"), sys.argv[2]
    if mode == "baseline":
        print(json.dumps(baseline(base)))
    else:
        print(json.dumps(ssrf(base, *sys.argv[3:])))
