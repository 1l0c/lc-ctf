"""Participant-side helper, run in a throwaway container on the team network.

    python client.py BASE_URL '<json list of operations>'

Talks to the demo app the way the gateway does (the `Host` header is the public host:port the
participant typed). Prints a JSON list with one result per operation.
"""
import json
import sys
import time
import urllib.error
import urllib.request

BASE = sys.argv[1]
OPS = json.loads(sys.argv[2])


def call(path, host, data=None, ctype="application/json"):
    req = urllib.request.Request(BASE + path, data=data, method="POST" if data is not None else "GET",
                                 headers={"Host": host, "Content-Type": ctype})
    try:
        with urllib.request.urlopen(req, timeout=15) as r:
            return r.status, json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        body = e.read()
        try:
            return e.code, json.loads(body)
        except ValueError:
            return e.code, body.decode(errors="replace")


out = []
for op in OPS:
    host = op.get("host", "127.0.0.1:20130")
    kind = op["op"]
    if kind == "page":
        out.append(call("/api/pages", host, op["html"].encode(), "text/html")[1]["id"])
    elif kind == "report":
        out.append(call("/report", host, json.dumps({"url": op["url"]}).encode()))
    elif kind == "wait":
        deadline = time.monotonic() + op.get("timeout", 60)
        visit = None
        while time.monotonic() < deadline:
            status = call("/bot-status", host)[1]
            visit = next((v for v in status["visits"] if v["id"] == op["id"]), None)
            if visit and visit["state"] in ("done", "failed"):
                break
            time.sleep(0.5)
        out.append(visit)
    elif kind == "status":
        out.append(call("/bot-status", host)[1])
    elif kind == "state":
        out.append(call("/debug/state", host)[1])
    elif kind == "sleep":
        time.sleep(op["seconds"])
        out.append(None)
print(json.dumps(out))
