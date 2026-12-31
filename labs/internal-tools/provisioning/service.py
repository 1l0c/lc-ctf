"""Internal provisioning service. Hands out deploy-time secrets to the internal tools
dashboard. Internal only: reachable from the dashboard, never from the office network, so it
has no authentication.

    python service.py seed    # read CTF_FLAGS, write the secrets file under /tmp
    python service.py serve   # serve the API on port 9000
"""
import hashlib
import json
import os
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DATA_FILE = "/tmp/provisioning.json"
PORT = 9000

ENDPOINTS = ["/healthz", "/config"]


def admin_signing_key(stage2_flag):
    """Must match tools/management/commands/seed.py in the dashboard image."""
    material = "internal-tools:admin-token:" + stage2_flag
    return hashlib.sha256(material.encode()).hexdigest()


def seed():
    try:
        flags = json.loads(os.environ["CTF_FLAGS"])
        stage1 = flags["stage1"]
        stage2 = flags["stage2"]
    except (KeyError, ValueError, TypeError):
        sys.exit('CTF_FLAGS must be a JSON object like {"stage1": "FLAG{...}", "stage2": "FLAG{...}"}')
    if not (isinstance(stage1, str) and stage1.startswith("FLAG{")
            and isinstance(stage2, str) and stage2.startswith("FLAG{")):
        sys.exit("CTF_FLAGS must hold stage1 and stage2 flags")
    # stage2 itself is never stored; only the key derived from it is served.
    config = {
        "service": "provisioning",
        "admin_signing_key": admin_signing_key(stage2),
        "deploy_token": stage1,
    }
    with open(DATA_FILE, "w") as fh:
        json.dump(config, fh)
    print("Seeded provisioning secrets.")


class Handler(BaseHTTPRequestHandler):
    server_version = "provisioning/2.1"
    sys_version = ""

    def send_json(self, status, payload):
        body = json.dumps(payload, indent=1).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        path = self.path.split("?", 1)[0]
        if path == "/healthz":
            self.send_json(200, {"ok": True})
        elif path == "/":
            self.send_json(200, {"service": "provisioning", "endpoints": ENDPOINTS})
        elif path == "/config":
            with open(DATA_FILE) as fh:
                self.send_json(200, json.load(fh))
        else:
            self.send_json(404, {"error": "not found"})


def serve():
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    {"seed": seed, "serve": serve}[sys.argv[1]]()
