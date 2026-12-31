"""Runs inside a helper container on the team network. Standard library only.

    python probe.py BASE_URL baseline   # normal use of the app, before the exploit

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


def fetch(opener, url, data=None, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    try:
        r = opener.open(req, timeout=10)
        return r.status, r.read().decode(errors="replace"), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode(errors="replace"), dict(e.headers)


def baseline(base):
    out = {}
    jar = http.cookiejar.CookieJar()
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    pages = {}

    status, body, _ = fetch(opener, f"{base}/healthz")
    out["healthz"] = [status, body]

    status, index, _ = fetch(opener, f"{base}/")
    out["index_status"] = status
    pages["/"] = index
    m = re.search(r'"X-CSRFToken": "([^"]+)"', index)
    token = m.group(1) if m else ""
    # The query the page itself sends.
    m = re.search(r"const NOTES_QUERY = `(.*?)`;", index, re.S)
    page_query = m.group(1) if m else ""

    def gql(query, with_token=True):
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if with_token:
            headers["X-CSRFToken"] = token
        status, body, _ = fetch(opener, f"{base}/graphql",
                                json.dumps({"query": query}).encode(), headers)
        return status, body

    status, body = gql(page_query)
    pages["page query"] = body
    notes = json.loads(body)["data"]["publicNotes"]
    out["page_query"] = {"status": status, "count": len(notes),
                         "first_owner_id": notes[0]["owner"]["id"] if notes else None}

    status, body = gql("{ publicNotes { id title body } }", with_token=False)
    out["post_without_csrf"] = status

    # Introspection: field names on the two types.
    status, body = gql('{ u: __type(name: "UserType") { fields { name } } '
                       'n: __type(name: "NoteType") { fields { name } } }')
    data = json.loads(body)["data"]
    out["user_fields"] = [f["name"] for f in data["u"]["fields"]]
    out["note_fields"] = [f["name"] for f in data["n"]["fields"]]

    # Other honest queries.
    for name, q in {"note 1": "{ note(id: 1) { title body } }",
                    "private note by id": "{ note(id: 2) { title body } }",
                    "missing field": "{ secretNotes { body } }"}.items():
        pages[name] = gql(q)[1]
    out["private_note_by_id"] = json.loads(pages["private note by id"])["data"]["note"]

    # The console and its assets are served locally.
    status, console, _ = fetch(opener, f"{base}/graphql", headers={"Accept": "text/html"})
    out["graphiql_status"] = status
    assets = re.findall(r'(?:src|href)="([^"]+)"', console)
    out["graphiql_assets"] = {}
    for a in assets:
        s, b, h = fetch(opener, urllib.parse.urljoin(base + "/", a))
        out["graphiql_assets"][a] = [s, len(b)]
    out["graphiql_external"] = re.findall(r"https?://[^\"' ]+", console)
    out["cookies"] = sorted(c.name for c in jar)

    out["other_paths"] = {}
    for path in ["/admin/", "/static/", "/media/", "/debug/", "/graphiql/",
                 "/graphiql/settings.py", "/graphiql/..%2fconfig%2fsettings.py",
                 "/does-not-exist", "/.env", "/notes.sqlite3", "/lab.toml"]:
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
