"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline   # normal use of the API, before the exploit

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


def get(opener, url, accept="application/json"):
    try:
        r = opener.open(urllib.request.Request(url, headers={"Accept": accept}), timeout=10)
        return r.status, r.read().decode(errors="replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace")


def gql_get(opener, base, query):
    status, body = get(opener, f"{base}/graphql?" + urllib.parse.urlencode({"query": query}))
    try:
        return status, json.loads(body)
    except ValueError:
        return status, {}


def baseline(base):
    out = {}
    pages = {}
    opener, jar = client()

    status, body = get(opener, f"{base}/healthz")
    out["healthz"] = [status, body]

    status, index = get(opener, f"{base}/", accept="text/html")
    out["index_status"] = status
    pages["/"] = index

    status, graphiql = get(opener, f"{base}/graphql", accept="text/html")
    out["graphiql_status"] = status
    out["graphiql_is_console"] = "graphiql" in graphiql.lower()
    out["cookies"] = sorted(c.name for c in jar)
    pages["graphiql"] = graphiql

    # Introspection is on (GraphiQL needs it); the login mutation is visible.
    status, intro = gql_get(opener, base,
                            "{ __schema { mutationType { fields { name } } } }")
    fields = [f["name"] for f in (intro.get("data", {}).get("__schema", {})
                                  .get("mutationType", {}) or {}).get("fields", [])] \
        if intro.get("data") else []
    out["introspection_enabled"] = bool(intro.get("data"))
    out["has_login_mutation"] = "login" in fields

    status, acc = gql_get(opener, base, "{ account { username pinLength } }")
    account = (acc.get("data") or {}).get("account") or {}
    out["account_username"] = account.get("username")
    out["pin_length"] = account.get("pinLength")

    # A single wrong login attempt: ok false, no flag. (POST a mutation with the CSRF token.)
    csrf = next((c.value for c in jar if c.name == "pin_csrf"), "")
    req = urllib.request.Request(
        f"{base}/graphql",
        data=json.dumps({"query": 'mutation { login(pin: "0000") { ok flag } }'}).encode(),
        headers={"Content-Type": "application/json", "Accept": "application/json",
                 "X-CSRFToken": csrf},
    )
    try:
        wrong = json.loads(opener.open(req, timeout=10).read().decode())
    except urllib.error.HTTPError as e:
        wrong = {"status": e.code}
    out["wrong_login"] = (wrong.get("data") or {}).get("login", wrong)
    pages["wrong login"] = json.dumps(wrong)

    out["flag_seen_on"] = [p for p, b in pages.items() if FLAG_RE.search(b)]
    return out


if __name__ == "__main__":
    base, mode = sys.argv[1].rstrip("/"), sys.argv[2]
    print(json.dumps({"baseline": baseline}[mode](base)))
