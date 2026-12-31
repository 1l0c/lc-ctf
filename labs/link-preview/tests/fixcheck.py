"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

The container is attached to the lab's private network with the alias news.internal (the
running `app` is stopped first), next to the real inventory service. It serves the patched
app on port 8000 in a background thread, so previews are real HTTP fetches, including the
app fetching itself. Prints a JSON object; the host-side test asserts on it.
"""
import json
import os
import socket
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

FLAG = json.loads(os.environ["CTF_FLAGS"])["main"]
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
SECRET = "http://inventory.internal:8080/api/admin/suppliers/"
inventory_ip = socket.gethostbyname("inventory.internal")


def page(url):
    try:
        return urllib.request.urlopen(f"{BASE}/?" + urllib.parse.urlencode({"url": url}),
                                      timeout=20).read().decode()
    except urllib.error.HTTPError as exc:
        return exc.read().decode(errors="replace")


attempts = {
    "host name": SECRET,
    "IP address": f"http://{inventory_ip}:8080/api/admin/suppliers/",
    "upper-case host": "http://INVENTORY.INTERNAL:8080/api/admin/suppliers/",
    "through the app's own preview": "http://news.internal:8000/?"
                                     + urllib.parse.urlencode({"url": SECRET}),
    "honest sample post": "http://news.internal:8000/blog/welcome/",
}
results = {"flag_obtained": {name: FLAG in page(url) for name, url in attempts.items()}}

sample = page("http://news.internal:8000/blog/laptop-refresh/")
results["sample_preview_works"] = ('class="card preview"' in sample
                                   and "Laptop refresh starts next month" in sample)
equipment = urllib.request.urlopen(f"{BASE}/equipment/", timeout=10).read().decode()
results["equipment_works"] = "LT-1402" in equipment
results["file_refused"] = "root:" not in page("file:///etc/passwd")
print(json.dumps(results))
