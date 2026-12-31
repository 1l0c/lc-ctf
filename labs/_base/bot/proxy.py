"""Origin-restricted forward proxy for the bot's browser. Standard library only.

Chromium is started with `--proxy-server=http://127.0.0.1:<port>` and
`--proxy-bypass-list=<-loopback>`, so EVERY request it makes (including ones to 127.0.0.1 and
localhost, which Chromium would otherwise send directly) arrives here. A request is forwarded
only when its `host:port` is in `routes`, which maps the public origin(s) of the lab to an
upstream on the lab's private network (normally `app:8000`). The `Host` header is passed
through unchanged, as the platform gateway does, so the app sees exactly what it sees for a
participant. Everything else gets a 403 from the proxy and is counted in `blocked`.

CONNECT (https:// and ws:// tunnels) is always refused.

This is what makes the bot's browser load the lab under the participant's origin
(`http://<public host>:<public port>`) although that address does not exist inside Docker.
"""
import socket
import socketserver
import threading
from urllib.parse import urlsplit

MAX_HEAD = 64 * 1024
IO_TIMEOUT = 30
HOP_BY_HOP = {"connection", "keep-alive", "proxy-connection", "proxy-authorization",
              "proxy-authenticate", "te", "trailer", "upgrade", "x-forwarded-for",
              "x-forwarded-proto", "x-forwarded-port", "forwarded"}


def _pipe(a, b):
    """Copy bytes both ways until either side closes."""
    def pump(src, dst):
        try:
            while data := src.recv(65536):
                dst.sendall(data)
        except OSError:
            pass
        finally:
            for s in (src, dst):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
    t = threading.Thread(target=pump, args=(b, a), daemon=True)
    t.start()
    pump(a, b)
    t.join(IO_TIMEOUT)


class _Handler(socketserver.BaseRequestHandler):
    def handle(self):
        client = self.request
        client.settimeout(IO_TIMEOUT)
        buf = b""
        while b"\r\n\r\n" not in buf:
            chunk = client.recv(65536)
            if not chunk:
                return
            buf += chunk
            if len(buf) > MAX_HEAD:
                return self._refuse(client, 431, "request head too large")
        head, rest = buf.split(b"\r\n\r\n", 1)
        lines = head.decode("latin-1").split("\r\n")
        try:
            method, target, version = lines[0].split(" ")
        except ValueError:
            return self._refuse(client, 400, "bad request line")
        proxy = self.server.owner

        if method == "CONNECT":
            # Tunnels are used for https:// and ws:// through a proxy. The labs are plain
            # http://, so every tunnel is refused (an https:// URL is a different origin anyway).
            proxy.note_blocked("CONNECT " + target.lower()[:80])
            return self._refuse(client, 403, "blocked by the bot: tunnels are not allowed")

        parts = urlsplit(target)
        if parts.scheme != "http" or not parts.hostname:
            proxy.note_blocked(parts.scheme or target[:40])
            return self._refuse(client, 403, "blocked by the bot: scheme not allowed")
        port = parts.port or 80
        key = f"{parts.hostname.lower()}:{port}"
        upstream = proxy.routes.get(key)
        if upstream is None:
            proxy.note_blocked(key)
            return self._refuse(client, 403, "blocked by the bot: not the lab's origin")

        path = parts.path or "/"
        if parts.query:
            path += "?" + parts.query
        out = [f"{method} {path} {version}"]
        for line in lines[1:]:
            name = line.split(":", 1)[0].strip().lower()
            if name not in HOP_BY_HOP:
                out.append(line)
        # Same headers the platform gateway adds in front of a lab.
        out += ["X-Forwarded-For: 127.0.0.1", "X-Forwarded-Proto: http",
                f"X-Forwarded-Port: {port}", "Connection: close"]
        up = self._connect(upstream)
        if up is None:
            return self._refuse(client, 502, "lab not reachable")
        proxy.note_forwarded(method, path)
        up.sendall(("\r\n".join(out) + "\r\n\r\n").encode("latin-1") + rest)
        _pipe(client, up)

    @staticmethod
    def _connect(upstream):
        host, port = upstream
        try:
            s = socket.create_connection((host, port), timeout=5)
            s.settimeout(IO_TIMEOUT)
            return s
        except OSError:
            return None

    @staticmethod
    def _refuse(client, status, text):
        body = (text + "\n").encode()
        reason = {400: "Bad Request", 403: "Forbidden", 431: "Request Header Fields Too Large",
                  502: "Bad Gateway"}[status]
        try:
            client.sendall(f"HTTP/1.1 {status} {reason}\r\nContent-Type: text/plain\r\n"
                           f"Content-Length: {len(body)}\r\nConnection: close\r\n\r\n"
                           .encode() + body)
        except OSError:
            pass


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = True


class OriginProxy:
    """`routes` maps "host:port" (lower case) to an upstream (host, port)."""

    def __init__(self, routes):
        self.routes = dict(routes)
        self.blocked = []
        self.forwarded = 0
        self._lock = threading.Lock()
        self._server = _Server(("127.0.0.1", 0), _Handler)
        self._server.owner = self
        self.port = self._server.server_address[1]

    def note_blocked(self, what):
        with self._lock:
            self.blocked.append(what)

    def note_forwarded(self, method, path):
        with self._lock:
            self.forwarded += 1

    def start(self):
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def stop(self):
        self._server.shutdown()
        self._server.server_close()
