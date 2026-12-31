"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline   # normal use of the shop, before the exploit
    python probe.py BASE_URL after      # order pages after solve.py ran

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


def baseline(base):
    out = {"flag_seen_on": []}
    opener, jar = client()

    status, body, _, _ = fetch(opener, f"{base}/healthz")
    out["healthz"] = [status, body]

    status, index, headers, _ = fetch(opener, f"{base}/")
    out["index_status"] = status
    m = re.search(r"Balance: <strong>(\d+) points</strong>", index)
    out["starting_balance"] = int(m.group(1)) if m else None
    out["products"] = re.findall(r'href="/products/([a-z0-9-]+)/"', index)

    pages = {"/": index}
    for slug in out["products"]:
        pages[f"/products/{slug}/"] = fetch(opener, f"{base}/products/{slug}/")[1]

    flag_page = pages.get("/products/flag/", "")
    out["form_fields"] = re.findall(r'<input[^>]*name="([^"]+)"', flag_page)
    m = re.search(r'name="price" value="(\d+)"', flag_page) or \
        re.search(r'value="(\d+)"[^>]*name="price"', flag_page)
    out["flag_listed_price"] = int(m.group(1)) if m else None
    out["cookies"] = sorted(c.name for c in jar)

    # Honest attempt to buy the flag at its listed price.
    status, body, _, final = fetch(opener, f"{base}/products/flag/buy/", {
        "csrfmiddlewaretoken": csrf(flag_page), "quantity": "1",
        "price": str(out["flag_listed_price"]),
    })
    out["honest_flag_buy"] = {"final_path": urllib.parse.urlsplit(final).path,
                              "refused": "not have enough points" in body}
    pages["honest flag buy"] = body

    # A normal purchase still works and shows a normal reward.
    sticker = pages["/products/sticker-pack/"]
    status, body, _, final = fetch(opener, f"{base}/products/sticker-pack/buy/", {
        "csrfmiddlewaretoken": csrf(sticker), "quantity": "2", "price": "15",
    })
    out["sticker_buy"] = {"final_path": urllib.parse.urlsplit(final).path,
                          "reward_shown": "PICKUP-STK-4821" in body}
    pages["sticker order"] = body
    out["cookies_after_post"] = sorted(c.name for c in jar)

    # Without a CSRF token the POST is refused.
    status, _, _, _ = fetch(client()[0], f"{base}/products/flag/buy/",
                            {"quantity": "1", "price": "0"})
    out["post_without_csrf"] = status

    # Order pages: only the sticker order exists, nothing else leaks.
    out["orders"] = {}
    for pk in range(0, 6):
        status, body, _, _ = fetch(opener, f"{base}/orders/{pk}/")
        out["orders"][pk] = status
        pages[f"/orders/{pk}/"] = body

    # Typical places a flag or debug output could leak.
    out["other_paths"] = {}
    for path in ["/admin/", "/static/", "/media/", "/debug/", "/products/flag/buy/",
                 "/orders/abc/", "/does-not-exist", "/.env", "/shop.sqlite3",
                 "/tmp/shop.sqlite3", "/lab.toml"]:
        status, body, _, _ = fetch(opener, f"{base}{path}")
        out["other_paths"][path] = status
        pages[path] = body
    out["debug_markers"] = [p for p, b in pages.items()
                            if "Traceback" in b or "DEBUG = True" in b or "settings.py" in b]

    out["flag_seen_on"] = [p for p, b in pages.items() if FLAG_RE.search(b)]
    return out


def after(base):
    opener, _ = client()
    out = {}
    for pk in range(1, 6):
        status, body, _, _ = fetch(opener, f"{base}/orders/{pk}/")
        if status != 200:
            continue
        item = re.search(r"<dt>Item</dt><dd>([^<]+)</dd>", body).group(1)
        total = re.search(r"<dt>Total</dt><dd>(-?\d+) points</dd>", body).group(1)
        flag = re.search(r"FLAG\{[0-9a-f]+\}", body)
        out[pk] = {"item": item, "total": int(total), "flag": flag.group(0) if flag else None}
    return out


if __name__ == "__main__":
    base, mode = sys.argv[1].rstrip("/"), sys.argv[2]
    print(json.dumps({"baseline": baseline, "after": after}[mode](base)))
