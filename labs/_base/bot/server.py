"""Admin bot API (standard library only). Listens on the lab's private network, port 8080.

  POST /visit   {"url": "<absolute URL or /path>", "origin": "<host:port>" (optional),
                 "login": {"<field>": "<value>", ...} (optional), "cookies": {...} (optional)}
                -> 202 {"id", "state": "queued", "position"} | 400 | 413 | 415 | 429
  GET  /status  -> {"state", "reason", "queued", "visits": [Visit, ...]}  (newest first)
  GET  /status?id=<n> -> Visit
  GET  /healthz -> 200 ok

One visit at a time; each visit is a child process (visit.py) that starts Chromium, logs in,
visits, and exits. Nothing but this small server runs while idle. See README.md.
"""
import ipaddress
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

HOST_RE = re.compile(r"^(?=.{1,253}$)([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)(\.[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?)*$")
MAX_BODY = 8 * 1024
MAX_URL = 2048
HISTORY = 10


def env_int(name, default):
    return int(os.environ.get(name) or default)


def env_json(name, default):
    raw = os.environ.get(name)
    return json.loads(raw) if raw else default


def parse_upstream(text):
    host, _, port = text.strip().rpartition(":")
    return [host, int(port)]


class Config:
    def __init__(self):
        self.public_port = env_int("BOT_PUBLIC_PORT", 0)
        if not 1 <= self.public_port <= 65535:
            sys.exit("BOT_PUBLIC_PORT must be set to the lab's public port (CTF_PUBLIC_PORT)")
        self.public_hosts = [h.strip().lower() for h in
                             os.environ.get("BOT_PUBLIC_HOSTS", "").split(",") if h.strip()]
        self.default_host = (os.environ.get("BOT_DEFAULT_HOST") or
                             (self.public_hosts[0] if self.public_hosts else "127.0.0.1")).lower()
        self.upstream = parse_upstream(os.environ.get("BOT_UPSTREAM", "app:8000"))
        # Extra origins a lab opts in to: "http://exploit.test:20130=app:8000,..." Each one is
        # served by an upstream on the private network (no other route exists).
        self.extra = {}
        for item in os.environ.get("BOT_EXTRA_ORIGINS", "").split(","):
            if item.strip():
                origin, _, upstream = item.strip().partition("=")
                parts = urlsplit(origin)
                if parts.scheme != "http" or not parts.hostname:
                    sys.exit(f"BOT_EXTRA_ORIGINS: bad origin {origin!r}")
                self.extra[f"{parts.hostname.lower()}:{parts.port or 80}"] = parse_upstream(upstream)
        self.login = {
            "mode": os.environ.get("BOT_LOGIN_MODE", "none"),
            "path": os.environ.get("BOT_LOGIN_PATH", "/login/"),
            "fields": env_json("BOT_LOGIN_FIELDS", {}),
            "submit": os.environ.get("BOT_LOGIN_SUBMIT", "[type=submit]"),
            "check_path": os.environ.get("BOT_LOGIN_CHECK_PATH", ""),
            "check_status": env_int("BOT_LOGIN_CHECK_STATUS", 200),
            "cookies": env_json("BOT_LOGIN_COOKIES", {}),
        }
        if self.login["mode"] not in ("none", "form", "cookie"):
            sys.exit("BOT_LOGIN_MODE must be none, form or cookie")
        self.dwell_ms = int(float(os.environ.get("BOT_DWELL_SECONDS", "5")) * 1000)
        self.timeout = env_int("BOT_VISIT_TIMEOUT", 30)
        self.queue_max = env_int("BOT_QUEUE_MAX", 3)
        self.rate = env_int("BOT_RATE_PER_MINUTE", 6)
        self.port = env_int("BOT_PORT", 8080)


CFG = None


class BadRequest(Exception):
    pass


def check_host(host):
    host = host.lower()
    if re.fullmatch(r"[0-9.]+", host):
        try:
            if str(ipaddress.IPv4Address(host)) != host:
                raise ValueError
        except ValueError:
            raise BadRequest("not a canonical IPv4 address")
        return host
    if not HOST_RE.match(host):
        raise BadRequest("bad host name")
    # Browsers parse a host whose last label is numeric or hex (0x7f000001, 1.0x7f) as an
    # IPv4 address (WHATWG URL "ends in a number"); only canonical dotted quads are accepted.
    if re.fullmatch(r"0x[0-9a-f]*|[0-9]+", host.rsplit(".", 1)[-1]):
        raise BadRequest("not a canonical IPv4 address")
    return host


def lab_origin_ok(host, port):
    # An opted-in extra origin is never the lab's origin, even with "any host" on this port.
    if f"{host}:{port}" in CFG.extra:
        return False
    return port == CFG.public_port and (not CFG.public_hosts or host in CFG.public_hosts)


def resolve_target(raw, origin_hint):
    """Returns (url, origin, routes) or raises BadRequest. Only http on the lab's origin."""
    if not isinstance(raw, str) or not raw or len(raw) > MAX_URL:
        raise BadRequest("missing or too long url")
    if re.search(r"[\x00-\x20\x7f\\]", raw):
        raise BadRequest("url contains spaces, control characters or backslashes")
    if raw.startswith("/") and not raw.startswith("//"):
        if origin_hint:
            hint = origin_hint if "://" in origin_hint else "http://" + origin_hint
            hp = urlsplit(hint)
            try:
                host, port = check_host(hp.hostname or ""), hp.port or 80
            except ValueError:
                raise BadRequest("bad origin")
            if hp.scheme != "http" or hp.username or hp.password or hp.path not in ("", "/") \
                    or not lab_origin_ok(host, port):
                raise BadRequest("origin is not the lab's public origin")
        else:
            host, port = CFG.default_host, CFG.public_port
        url = f"http://{host}:{port}{raw}"
    else:
        parts = urlsplit(raw)
        if parts.scheme.lower() != "http":
            raise BadRequest("only http:// URLs on the lab's origin are accepted")
        try:
            port = parts.port or 80
        except ValueError:
            raise BadRequest("bad port")
        if parts.username is not None or parts.password is not None or "@" in parts.netloc:
            raise BadRequest("credentials in the URL are not accepted")
        host = check_host(parts.hostname or "")
        key = f"{host}:{port}"
        if not lab_origin_ok(host, port) and key not in CFG.extra:
            raise BadRequest("URL is not on the lab's origin")
        url = raw
    # The admin logs in on the lab's origin, also when the target is an opted-in extra origin
    # (then on the default host).
    if lab_origin_ok(host, port):
        lab_host = host
    else:
        lab_host = CFG.default_host
    routes = {f"{lab_host}:{CFG.public_port}": CFG.upstream, **CFG.extra}
    return url, f"http://{lab_host}:{CFG.public_port}", routes


class Bot:
    def __init__(self):
        self.lock = threading.Lock()
        self.wake = threading.Condition(self.lock)
        self.queue = deque()
        self.visits = deque(maxlen=HISTORY)
        self.accepted = deque()
        self.next_id = 1
        self.current = None

    def submit(self, body):
        url, origin, routes = resolve_target(body.get("url"), body.get("origin"))
        login = dict(CFG.login)
        fields = body.get("login")
        if fields is not None:
            if not isinstance(fields, dict) or not all(isinstance(v, str) for v in fields.values()):
                raise BadRequest("login must be an object of strings")
            login["fields"] = {**login["fields"], **fields}
        cookies = body.get("cookies", login["cookies"])
        if not isinstance(cookies, (dict, list)):
            raise BadRequest("cookies must be an object or a list")
        if isinstance(cookies, dict):
            cookies = [{"name": k, "value": str(v)} for k, v in cookies.items()]
        login["cookies"] = cookies
        now = time.monotonic()
        with self.lock:
            while self.accepted and now - self.accepted[0] > 60:
                self.accepted.popleft()
            pending = len(self.queue) + (1 if self.current else 0)
            if pending >= CFG.queue_max:
                return 429, {"error": "queue_full", "message": "the bot is busy, try again later"}
            if len(self.accepted) >= CFG.rate:
                retry = int(60 - (now - self.accepted[0])) + 1
                return 429, {"error": "rate_limited", "retry_after": retry,
                             "message": f"too many visits, try again in {retry} s"}
            self.accepted.append(now)
            visit = {"id": self.next_id, "url": url, "state": "queued", "reason": "waiting",
                     "queued_at": time.time(), "started_at": None, "finished_at": None,
                     "duration_s": None}
            self.next_id += 1
            job = {"url": url, "origin": origin, "routes": routes, "login": login,
                   "dwell_ms": CFG.dwell_ms,
                   "nav_timeout_ms": max(2000, min(10000, (CFG.timeout - 8) * 1000))}
            self.queue.append((visit, job))
            self.visits.appendleft(visit)
            self.wake.notify()
            return 202, {"id": visit["id"], "state": "queued", "position": pending + 1}

    def status(self, visit_id=None):
        with self.lock:
            if visit_id is not None:
                for v in self.visits:
                    if v["id"] == visit_id:
                        return dict(v)
                return None
            last = self.visits[0] if self.visits else None
            return {"state": last["state"] if last else "idle",
                    "reason": last["reason"] if last else "no visit yet",
                    "queued": len(self.queue), "visits": [dict(v) for v in self.visits]}

    def worker(self):
        while True:
            with self.lock:
                while not self.queue:
                    self.wake.wait()
                visit, job = self.queue.popleft()
                self.current = visit
                visit.update(state="visiting", reason="the admin is looking at the page",
                             started_at=time.time())
            state, reason, detail = self.run(job)
            del job  # credentials live only for the duration of the visit
            with self.lock:
                visit.update(state=state, reason=reason, finished_at=time.time())
                visit["duration_s"] = round(visit["finished_at"] - visit["started_at"], 2)
                self.current = None
            log({"visit": visit["id"], "state": state, "reason": reason, **detail})

    def run(self, job):
        proc = subprocess.Popen(
            [sys.executable, "/srv/bot/visit.py"], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, start_new_session=True, cwd="/srv/bot",
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": "/tmp",
                 "TMPDIR": "/tmp", "PYTHONDONTWRITEBYTECODE": "1",
                 "PLAYWRIGHT_BROWSERS_PATH": os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "")})
        try:
            out, err = proc.communicate(json.dumps(job), timeout=CFG.timeout)
        except subprocess.TimeoutExpired:
            kill_group(proc)
            proc.communicate()
            return "failed", "timed out", {"timeout_s": CFG.timeout}
        kill_group(proc)  # anything the visit left behind
        try:
            res = json.loads(out.strip().splitlines()[-1])
        except (ValueError, IndexError):
            return "failed", "browser error", {"stderr": err[-500:]}
        detail = {k: res.get(k) for k in ("status", "blocked", "forwarded", "timing", "debug")}
        # The reason is a fixed string: nothing a payload controls (page text, console output,
        # blocked host names or their number) reaches /status, so the status cannot be used as
        # a side channel to read data out of the admin's session. Details go to the log only.
        if res.get("ok"):
            return "done", res["reason"], detail
        return "failed", res.get("reason", "browser error"), detail


def kill_group(proc):
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


def log(obj):
    print(json.dumps(obj), flush=True)


BOT = None


class Handler(BaseHTTPRequestHandler):
    server_version = "ctf-bot"
    sys_version = ""

    def log_message(self, fmt, *args):
        pass

    def reply(self, status, obj):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parts = urlsplit(self.path)
        if parts.path == "/healthz":
            body = b"ok"
            self.send_response(200)
            self.send_header("Content-Length", "2")
            self.end_headers()
            return self.wfile.write(body)
        if parts.path == "/status":
            q = parse_qs(parts.query)
            if "id" in q:
                try:
                    v = BOT.status(int(q["id"][0]))
                except ValueError:
                    v = None
                return self.reply(200, v) if v else self.reply(404, {"error": "unknown_visit"})
            return self.reply(200, BOT.status())
        self.reply(404, {"error": "not_found"})

    def do_POST(self):
        if urlsplit(self.path).path != "/visit":
            return self.reply(404, {"error": "not_found"})
        if "json" not in (self.headers.get("Content-Type") or ""):
            return self.reply(415, {"error": "bad_request", "message": "send JSON"})
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            length = -1
        if not 0 < length <= MAX_BODY:
            return self.reply(413, {"error": "bad_request", "message": "body missing or too large"})
        try:
            body = json.loads(self.rfile.read(length))
            if not isinstance(body, dict):
                raise ValueError
        except ValueError:
            return self.reply(400, {"error": "bad_request", "message": "body is not a JSON object"})
        try:
            status, obj = BOT.submit(body)
        except BadRequest as exc:
            return self.reply(400, {"error": "bad_url", "message": str(exc)})
        self.reply(status, obj)


def main():
    global CFG, BOT
    CFG = Config()
    BOT = Bot()
    threading.Thread(target=BOT.worker, daemon=True).start()
    server = ThreadingHTTPServer(("0.0.0.0", CFG.port), Handler)
    server.daemon_threads = True
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    log({"listening": CFG.port, "public_port": CFG.public_port,
         "public_hosts": CFG.public_hosts or "any", "login_mode": CFG.login["mode"]})
    server.serve_forever()


if __name__ == "__main__":
    main()
