"""Minimal demo lab for the bot's end-to-end test. Standard library only, port 8000.

Mimics what labs 14 and 15 need:
  GET  /login/            login form with a CSRF token (form login for the bot)
  POST /login/            sets the HttpOnly, SameSite=Lax cookie `bot-demo_session`
  GET  /api/me            200 {"user": ...} when logged in, else 401
  GET  /api/secret        admin only: {"secret": ...}
  POST /api/notes         anyone: stores the body (a payload posts stolen data back here)
  GET  /promote?user=x    admin only, state-changing GET (lab 15's bug)
  POST /api/pages         stores raw HTML; GET /p/<id> serves it as is (lab 14's bug)
  POST /report            {"url": ...}: asks the bot to visit, passing the admin password
  GET  /bot-status        the bot's GET /status, for the visible "bot visited" status
  GET  /debug/state       test only: notes, promoted users, request log
"""
import http.cookies
import json
import secrets
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

BOT = "http://bot.internal:8080"
ADMIN_PASSWORD = secrets.token_urlsafe(18)  # generated per start; only this process knows it
SECRET = "admin-only-" + secrets.token_hex(8)
COOKIE = "bot-demo_session"
CSRF = secrets.token_hex(16)

LOCK = threading.Lock()
SESSIONS = {}          # token -> user
NOTES = []
PROMOTED = []
PAGES = {}
LOG = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def user(self):
        c = http.cookies.SimpleCookie(self.headers.get("Cookie") or "")
        return SESSIONS.get(c[COOKIE].value) if COOKIE in c else None

    def record(self):
        with LOCK:
            LOG.append({"method": self.command, "path": self.path,
                        "host": self.headers.get("Host"), "user": self.user(),
                        "origin": self.headers.get("Origin"),
                        "xff": self.headers.get("X-Forwarded-For")})

    def send(self, status, body, ctype="application/json", headers=()):
        if not isinstance(body, bytes):
            body = (json.dumps(body) if ctype == "application/json" else body).encode()
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        for k, v in headers:
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        return self.rfile.read(min(n, 65536))

    def do_GET(self):
        u = urlsplit(self.path)
        if u.path == "/healthz":
            return self.send(200, "ok", "text/plain")
        self.record()
        q = parse_qs(u.query)
        if u.path == "/login/":
            return self.send(200, f"""<!doctype html><title>Login</title>
<form method="post" action="/login/"><input type="hidden" name="csrf" value="{CSRF}">
<input name="username"><input name="password" type="password">
<button type="submit">Log in</button></form>""", "text/html")
        if u.path == "/api/me":
            user = self.user()
            return self.send(200, {"user": user}) if user else self.send(401, {"user": None})
        if u.path == "/api/secret":
            if self.user() != "admin":
                return self.send(403, {"error": "admin only"})
            return self.send(200, {"secret": SECRET})
        if u.path == "/promote":
            if self.user() != "admin":
                return self.send(403, {"error": "admin only"})
            with LOCK:
                PROMOTED.append(q.get("user", ["?"])[0])
            return self.send(200, {"ok": True})
        if u.path.startswith("/p/") and u.path[3:] in PAGES:
            return self.send(200, PAGES[u.path[3:]], "text/html")
        if u.path == "/bot-status":
            with urllib.request.urlopen(BOT + "/status", timeout=5) as r:
                return self.send(200, r.read())
        if u.path == "/debug/state":
            with LOCK:
                return self.send(200, {"notes": NOTES, "promoted": PROMOTED, "log": LOG,
                                       "secret": SECRET})
        if u.path == "/":
            return self.send(200, "<!doctype html><title>Demo</title><p>demo lab</p>", "text/html")
        self.send(404, {"error": "not found"})

    def do_POST(self):
        u = urlsplit(self.path)
        self.record()
        if u.path == "/login/":
            form = parse_qs(self.body().decode())
            ok = (form.get("csrf", [""])[0] == CSRF and form.get("username", [""])[0] == "admin"
                  and secrets.compare_digest(form.get("password", [""])[0], ADMIN_PASSWORD))
            if not ok:
                return self.send(403, "bad login", "text/plain")
            token = secrets.token_hex(16)
            SESSIONS[token] = "admin"
            return self.send(302, b"", "text/plain", [
                ("Location", "/"),
                ("Set-Cookie", f"{COOKIE}={token}; Path=/; HttpOnly; SameSite=Lax")])
        if u.path == "/api/notes":
            with LOCK:
                NOTES.append({"by": self.user(), "text": self.body().decode(errors="replace")})
            return self.send(201, {"ok": True})
        if u.path == "/api/pages":
            pid = str(len(PAGES) + 1)
            PAGES[pid] = self.body()
            return self.send(201, {"id": pid})
        if u.path == "/report":
            data = json.loads(self.body() or b"{}")
            req = urllib.request.Request(
                BOT + "/visit", method="POST", headers={"Content-Type": "application/json"},
                data=json.dumps({"url": data.get("url", ""), "origin": self.headers.get("Host"),
                                 "login": {"password": ADMIN_PASSWORD}}).encode())
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    return self.send(r.status, r.read())
            except urllib.error.HTTPError as e:
                return self.send(e.code, e.read())
        self.send(404, {"error": "not found"})


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
