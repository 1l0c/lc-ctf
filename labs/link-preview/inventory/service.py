"""IT inventory API. Internal only: reachable from the services that need it, never from
the office network, so it has no authentication.

    python service.py seed    # read CTF_FLAGS, write the data file under /tmp
    python service.py serve   # serve the API on port 8080
"""
import json
import os
import re
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DATA_FILE = "/tmp/inventory.json"
PORT = 8080

STOCK = [
    {"sku": "LT-1402", "name": "Laptop, 14 inch", "in_stock": 6},
    {"sku": "LT-1601", "name": "Laptop, 16 inch", "in_stock": 2},
    {"sku": "MN-2701", "name": "Monitor, 27 inch", "in_stock": 11},
    {"sku": "DK-0300", "name": "USB-C dock", "in_stock": 9},
    {"sku": "HS-0120", "name": "Headset", "in_stock": 0},
]

ENDPOINTS = ["/healthz", "/api/stock/", "/api/stock/<sku>/", "/api/admin/suppliers/"]


def seed():
    try:
        flag = json.loads(os.environ["CTF_FLAGS"])["main"]
    except (KeyError, ValueError, TypeError):
        sys.exit('CTF_FLAGS must be a JSON object like {"main": "FLAG{...}"}')
    if not isinstance(flag, str) or not flag.startswith("FLAG{"):
        sys.exit("CTF_FLAGS['main'] is not a flag")
    suppliers = [
        {"supplier": "Northwind Hardware", "account": "NW-2231", "api_key": flag},
        {"supplier": "Contoso Displays", "account": "CD-0918",
         "api_key": "cd_live_4f9a1c77e2b04d3a"},
    ]
    with open(DATA_FILE, "w") as fh:
        json.dump({"stock": STOCK, "suppliers": suppliers}, fh)
    print("Seeded inventory.")


class Handler(BaseHTTPRequestHandler):
    server_version = "inventory/1.8"
    sys_version = ""

    def send_json(self, status, payload):
        body = json.dumps(payload, indent=1).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        with open(DATA_FILE) as fh:
            data = json.load(fh)
        path = self.path.split("?", 1)[0]

        if path == "/healthz":
            self.send_json(200, {"ok": True})
        elif path == "/":
            self.send_json(200, {"service": "inventory", "endpoints": ENDPOINTS})
        elif path == "/api/stock/":
            self.send_json(200, {"items": data["stock"]})
        elif m := re.fullmatch(r"/api/stock/([A-Z0-9-]+)/", path):
            item = next((i for i in data["stock"] if i["sku"] == m.group(1)), None)
            self.send_json(200 if item else 404, item or {"error": "unknown sku"})
        elif path == "/api/admin/suppliers/":
            self.send_json(200, {"suppliers": data["suppliers"]})
        else:
            self.send_json(404, {"error": "not found"})


def serve():
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    {"seed": seed, "serve": serve}[sys.argv[1]]()
