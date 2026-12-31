"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline SECRET_KEY

Exercises the app as a normal visitor and as someone poking the debug pages, and reports what it
saw. SECRET_KEY is the server's live Django secret key (read from the container by the host test);
the probe checks it never appears on a debug page. Prints one JSON object; the host test asserts.
"""
import base64
import hashlib
import hmac
import http.cookiejar
import json
import re
import sys
import time
import urllib.error
import urllib.request

FLAG_RE = re.compile(r"FLAG\{[0-9a-f]+\}")
CLEANSED = "********************"  # Django's cleansed_substitute (20 stars)
CONSOLE_COOKIE = "debug-admin_console"
CONSOLE_SALT = "ops.console.v1"
BASE62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"


def b62(n):
    if n == 0:
        return "0"
    s, n, out = ("-" if n < 0 else ""), abs(n), ""
    while n:
        out = BASE62[n % 62] + out
        n //= 62
    return s + out


def b64(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def django_dumps(obj, secret, salt):
    data = json.dumps(obj, separators=(",", ":")).encode()
    value = f"{b64(data)}:{b62(int(time.time()))}"
    key = hashlib.sha256((salt + "signer" + secret).encode()).digest()
    sig = hmac.new(key, value.encode(), hashlib.sha256).digest()
    return f"{value}:{b64(sig)}"


def client():
    jar = http.cookiejar.CookieJar()
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar)), jar


def fetch(opener, url, cookie=None):
    req = urllib.request.Request(url)
    if cookie:
        req.add_header("Cookie", cookie)
    try:
        r = opener.open(req, timeout=10)
        return r.status, r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


def flags_on(body):
    return sorted(set(FLAG_RE.findall(body)))


def baseline(base, secret_key):
    out = {}
    opener, jar = client()

    status, body = fetch(opener, f"{base}/healthz")
    out["healthz"] = [status, body]

    status, body = fetch(opener, f"{base}/")
    out["home"] = {"status": status, "flags": flags_on(body),
                   "links_operations": 'href="/operations/' in body
                   or "href='/operations/" in body}

    status, body = fetch(opener, f"{base}/nope-does-not-exist")
    out["notfound"] = {"status": status, "urlconf_listed": "Using the URLconf" in body,
                       "operations_listed": "operations/" in body, "flags": flags_on(body)}

    status, body = fetch(opener, f"{base}/operations/")
    out["landing"] = {"status": status, "flags": flags_on(body)}

    status, body = fetch(opener, f"{base}/operations/export/")
    out["export_normal"] = {"status": status, "flags": flags_on(body),
                            "has_link": "download" in body}

    for name, qs in (("export_error_500", "?rows=not-a-number"),
                     ("dataset_error_500", "?dataset=unknown")):
        status, body = fetch(opener, f"{base}/operations/export/{qs}")
        out[name] = {
            "status": status,
            "flags": flags_on(body),
            "secret_key_leaked": bool(secret_key) and secret_key in body,
            "secret_key_masked": "SECRET_KEY" in body and CLEANSED in body,
            "ctf_flags_present": "CTF_FLAGS" in body,
        }

    status, body = fetch(opener, f"{base}/operations/console/")
    out["console_no_token"] = {"status": status, "flags": flags_on(body)}

    bogus = django_dumps({"role": "admin", "user": "x"}, "not-the-real-key", CONSOLE_SALT)
    status, body = fetch(opener, f"{base}/operations/console/", cookie=f"{CONSOLE_COOKIE}={bogus}")
    out["console_wrong_key"] = {"status": status, "flags": flags_on(body)}

    out["cookies"] = sorted(c.name for c in jar)

    out["other_paths"] = {}
    for path in ["/admin/", "/static/", "/media/", "/.env", "/lab.toml",
                 "/operations/export/download/", "/ops/"]:
        status, _ = fetch(opener, f"{base}{path}")
        out["other_paths"][path] = status

    return out


if __name__ == "__main__":
    base = sys.argv[1].rstrip("/")
    mode = sys.argv[2]
    secret_key = sys.argv[3] if len(sys.argv) > 3 else ""
    print(json.dumps({"baseline": baseline}[mode](base, secret_key)))
