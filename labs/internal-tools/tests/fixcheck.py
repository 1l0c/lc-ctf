"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

The container is attached to the lab's private network with the alias intranet.corp (the running
`app` is stopped first), next to the real provisioning service. It serves the patched app on port
8000 in a background thread, so the status checker makes real HTTP fetches, including the app
fetching its own open redirect. Prints a JSON object; the host-side test asserts on it.
"""
import http.client
import json
import os
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from socketserver import ThreadingMixIn
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer, make_server

sys.path.insert(0, "/app")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
os.environ.setdefault("DATABASE_PATH", "/tmp/fixcheck.sqlite3")

import django  # noqa: E402

django.setup()

from django.core.management import call_command  # noqa: E402
from django.core.wsgi import get_wsgi_application  # noqa: E402

FLAG = json.loads(os.environ["CTF_FLAGS"])["stage1"]
call_command("migrate", verbosity=0)
call_command("seed", stdout=open(os.devnull, "w"))


class ThreadingServer(ThreadingMixIn, WSGIServer):
    daemon_threads = True


class QuietHandler(WSGIRequestHandler):
    def log_message(self, *args):
        pass


server = make_server("0.0.0.0", 8000, get_wsgi_application(),
                     server_class=ThreadingServer, handler_class=QuietHandler)
threading.Thread(target=server.serve_forever, daemon=True).start()

BASE = "http://127.0.0.1:8000"
CONFIG = "http://provisioning.internal:9000/config"
REDIRECT_CHAIN = ("http://intranet.corp:8000/continue/?"
                  + urllib.parse.urlencode({"next": CONFIG}))


def page(url):
    try:
        return urllib.request.urlopen(f"{BASE}/?" + urllib.parse.urlencode({"url": url}),
                                      timeout=20).read().decode()
    except urllib.error.HTTPError as exc:
        return exc.read().decode(errors="replace")


def continue_relative_works():
    conn = http.client.HTTPConnection("127.0.0.1", 8000, timeout=10)
    try:
        conn.request("GET", "/continue/?next=/console/")
        resp = conn.getresponse()
        loc = resp.getheader("Location") or ""
        resp.read()
        return resp.status in (301, 302, 303, 307) and loc.endswith("/console/")
    finally:
        conn.close()


results = {
    "flag_obtained": {"ssrf via open redirect": FLAG in page(REDIRECT_CHAIN)},
    "status_check_works": "<pre>ok</pre>" in page("http://intranet.corp:8000/healthz"),
    "continue_relative_works": continue_relative_works(),
    "file_refused": "root:" not in page("file:///etc/passwd"),
}
print(json.dumps(results))
