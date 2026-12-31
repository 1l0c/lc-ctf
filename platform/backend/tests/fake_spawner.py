"""A tiny in-memory spawner implementing the Spawner API of docs/contracts.md, for end-to-end tests.

It runs a real HTTP server on 127.0.0.1 (random port) in a thread. It checks the token, accepts
only known lab slugs and integer team ids, hands out ports from 20000-20199 and records every
request so tests can assert what the backend sent.
"""

import json
import re
import threading
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

PORTS = range(20000, 20200)
_PATH = re.compile(r"^/instances/(?P<lab>[a-z0-9-]+)/(?P<team>\d+)(?P<action>/extend|/restart)?$")


class FakeSpawner:
    """In-memory spawner state plus the HTTP server."""

    def __init__(self, token: str, labs: list[str]) -> None:
        self.token = token
        self.labs = set(labs)
        self.instances: dict[tuple[str, int], dict] = {}
        self.requests: list[tuple[str, str, dict | None]] = []
        self.fail_with: tuple[int, str] | None = None
        self.lock = threading.Lock()
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), self._handler())
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        self.thread = threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.02}, daemon=True)

    def __enter__(self) -> FakeSpawner:
        self.thread.start()
        return self

    def __exit__(self, *exc) -> None:
        self.server.shutdown()
        self.server.server_close()

    # ---- state ----

    def _free_port(self) -> int | None:
        used = {i["port"] for i in self.instances.values()}
        return next((p for p in PORTS if p not in used), None)

    def _make(self, lab: str, team_id: int, lifetime: int, port: int | None = None) -> dict:
        expires = datetime.now(UTC) + timedelta(seconds=lifetime)
        return {
            "lab": lab,
            "team_id": team_id,
            "state": "running",
            "port": port or self._free_port(),
            "expires_at": expires.isoformat().replace("+00:00", "Z"),
            "remaining_seconds": lifetime,
        }

    def _refresh(self, item: dict) -> dict:
        expires = datetime.fromisoformat(item["expires_at"])
        item["remaining_seconds"] = max(0, int((expires - datetime.now(UTC)).total_seconds()))
        return item

    def handle(self, method: str, path: str, query: dict, body: dict | None) -> tuple[int, dict]:
        """Implement the API; returns (status, JSON body)."""
        if self.fail_with:
            status, code = self.fail_with
            return status, {"error": code, "message": f"internal detail /var/lib/docker for {code}"}
        if method == "GET" and path == "/instances":
            team = query.get("team_id", [None])[0]
            items = [
                self._refresh(i) for (lab, t), i in sorted(self.instances.items()) if team is None or t == int(team)
            ]
            return 200, {"instances": items}
        if method == "POST" and path == "/instances":
            if not isinstance(body, dict) or not isinstance(body.get("team_id"), int):
                return 400, {"error": "bad_request", "message": "bad body"}
            lab, team = body.get("lab"), body["team_id"]
            if lab not in self.labs:
                return 404, {"error": "unknown_lab", "message": "unknown lab"}
            if not isinstance(body.get("flags"), dict) or not isinstance(body.get("lifetime_seconds"), int):
                return 400, {"error": "bad_request", "message": "bad body"}
            existing = self.instances.get((lab, team))
            if existing:
                return 200, self._refresh(existing)
            if self._free_port() is None:
                return 503, {"error": "no_free_port", "message": "no port"}
            item = self._make(lab, team, body["lifetime_seconds"])
            item["flags"] = body["flags"]
            self.instances[(lab, team)] = item
            return 200, {k: v for k, v in item.items() if k != "flags"}
        match = _PATH.match(path)
        if not match:
            return 404, {"error": "bad_request", "message": "no route"}
        lab, team, action = match["lab"], int(match["team"]), match["action"]
        if lab not in self.labs:
            return 404, {"error": "unknown_lab", "message": "unknown lab"}
        key = (lab, team)
        if method == "DELETE" and not action:
            self.instances.pop(key, None)
            return 200, {"ok": True}
        if method == "POST" and action == "/extend":
            item = self.instances.get(key)
            if not item:
                return 404, {"error": "not_running", "message": "not running"}
            expires = datetime.fromisoformat(item["expires_at"])
            item["expires_at"] = (expires + timedelta(seconds=body["seconds"])).isoformat().replace("+00:00", "Z")
            return 200, {k: v for k, v in self._refresh(item).items() if k != "flags"}
        if method == "POST" and action == "/restart":
            self.instances.pop(key, None)
            item = self._make(lab, team, body["lifetime_seconds"])
            item["flags"] = body["flags"]
            self.instances[key] = item
            return 200, {k: v for k, v in item.items() if k != "flags"}
        return 405, {"error": "bad_request", "message": "method"}

    def _handler(self):
        spawner = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args) -> None:
                pass

            def _serve(self, method: str) -> None:
                url = urlparse(self.path)
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                body = json.loads(raw) if raw else None
                if url.path == "/healthz":
                    status, payload = 200, {"ok": True}
                elif self.headers.get("X-Spawner-Token") != spawner.token:
                    status, payload = 401, {"error": "unauthorized", "message": "bad token"}
                else:
                    with spawner.lock:
                        spawner.requests.append((method, self.path, body))
                        status, payload = spawner.handle(method, url.path, parse_qs(url.query), body)
                data = json.dumps(payload).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self) -> None:
                self._serve("GET")

            def do_POST(self) -> None:
                self._serve("POST")

            def do_DELETE(self) -> None:
                self._serve("DELETE")

        return Handler
