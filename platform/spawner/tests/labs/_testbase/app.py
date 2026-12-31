"""Minimal HTTP lab for the spawner tests: /healthz and a page that prints the flag."""

import http.server
import json
import os
import signal
import sys

ROLE = sys.argv[1] if len(sys.argv) > 1 else "app"


class Handler(http.server.BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/healthz":
            body = "ok\n"
        elif ROLE == "secret":
            body = "internal-secret\n"
        else:
            with open("/tmp/flags.json") as fh:
                flags = json.load(fh)
            body = (f"lab={os.environ.get('LAB_SLUG')} team={os.environ.get('CTF_TEAM_ID')} "
                    f"host={self.headers.get('Host')} flag={flags.get('main')} "
                    f"env_has_flags={'CTF_FLAGS' in os.environ}\n")
        data = body.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/plain")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


# PID 1 ignores SIGTERM by default; exit promptly like Gunicorn does.
signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
http.server.ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
