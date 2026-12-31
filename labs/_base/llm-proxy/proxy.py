"""Model proxy sidecar for the AI labs (17-20).

The lab `app` talks to this proxy over an internal app<->proxy network and never sees the model
providers or their credentials. The proxy:

  * holds one or more upstream providers (OpenAI-compatible chat endpoints) and tries them in
    order, falling back to the next on a rate limit, server error or timeout, so several free
    tiers can be combined for capacity,
  * pins the model per upstream (the app cannot choose another model),
  * caps the input size and the output length,
  * enforces a per-team message limit that persists across a lab *restart*, because the counter
    lives in a named volume mounted at /data, outside the lab's tmpfs (a facilitator reset removes
    that volume, or POSTs /admin/reset with the admin token).

Upstreams are configured with LLM_UPSTREAMS, a JSON array of objects, highest priority first:

    [{"url": "https://models.github.ai/inference/chat/completions",
      "key_env": "GITHUB_TOKEN", "model": "openai/gpt-4o-mini"},
     {"url": "https://api.groq.com/openai/v1/chat/completions",
      "key_env": "GROQ_API_KEY", "model": "openai/gpt-oss-20b"}]

Each `key_env` names the environment variable holding that provider's key (so keys stay out of the
compose file's literal text). If LLM_UPSTREAMS is unset, a single upstream is built from
LLM_UPSTREAM_BASE + GROQ_API_KEY for backward compatibility.
"""
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx

MODEL = os.environ.get("LLM_MODEL", "openai/gpt-oss-20b")
MSG_LIMIT = int(os.environ.get("LLM_MSG_LIMIT", "500"))
INPUT_CAP_CHARS = int(os.environ.get("LLM_INPUT_CAP_CHARS", "6000"))
OUTPUT_CAP_TOKENS = int(os.environ.get("LLM_OUTPUT_CAP_TOKENS", "512"))
COUNTER_PATH = os.environ.get("LLM_COUNTER_PATH", "/data/count")
ADMIN_TOKEN = os.environ.get("LLM_ADMIN_TOKEN", "")
UPSTREAM_TIMEOUT = float(os.environ.get("LLM_UPSTREAM_TIMEOUT", "120"))

_lock = threading.Lock()


def _load_upstreams():
    """Return [{url, key, model}], highest priority first."""
    raw = os.environ.get("LLM_UPSTREAMS")
    ups = []
    if raw:
        for u in json.loads(raw):
            if not u.get("url"):
                continue
            key = os.environ.get(u["key_env"], "") if u.get("key_env") else u.get("key", "")
            ups.append({"url": u["url"], "key": key, "model": u.get("model") or MODEL})
    if not ups:
        base = (os.environ.get("LLM_UPSTREAM_BASE") or "https://api.groq.com/openai").rstrip("/")
        key = (os.environ.get("LLM_API_KEY") or os.environ.get("GROQ_API_KEY")
               or os.environ.get("OPENROUTER_API_KEY", ""))
        ups.append({"url": base + "/v1/chat/completions", "key": key, "model": MODEL})
    return ups


UPSTREAMS = _load_upstreams()


def _read_count():
    try:
        with open(COUNTER_PATH) as fh:
            return int(fh.read().strip() or "0")
    except (OSError, ValueError):
        return 0


def _write_count(value):
    tmp = COUNTER_PATH + ".tmp"
    try:
        os.makedirs(os.path.dirname(COUNTER_PATH), exist_ok=True)
        with open(tmp, "w") as fh:
            fh.write(str(value))
        os.replace(tmp, COUNTER_PATH)
    except OSError:
        pass


def _is_completion(data):
    """True if the body is a chat completion (not a bare 'OK' or an error page)."""
    try:
        obj = json.loads(data)
    except (ValueError, TypeError):
        return False
    return isinstance(obj, dict) and isinstance(obj.get("choices"), list)


def _content_len(messages):
    total = 0
    for m in messages or []:
        c = m.get("content")
        if isinstance(c, str):
            total += len(c)
        elif isinstance(c, list):
            for part in c:
                if isinstance(part, dict):
                    total += len(str(part.get("text", "")))
    return total


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):  # keep stdout clean
        pass

    def _json(self, status, obj):
        self._respond(status, json.dumps(obj).encode(), "application/json")

    def _respond(self, status, data, ctype):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/healthz":
            self._respond(200, b"ok", "text/plain")
            return
        self._json(404, {"error": {"message": "not found"}})

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0") or "0")
        raw = self.rfile.read(length) if length else b""

        if self.path == "/admin/reset":
            if ADMIN_TOKEN and self.headers.get("X-Admin-Token") == ADMIN_TOKEN:
                with _lock:
                    _write_count(0)
                self._json(200, {"ok": True})
            else:
                self._json(403, {"error": {"message": "forbidden"}})
            return

        if self.path == "/v1/chat/completions":
            self._chat(raw)
            return
        self._json(404, {"error": {"message": "not found"}})

    def _chat(self, raw):
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            self._json(400, {"error": {"message": "invalid JSON"}})
            return

        if _content_len(body.get("messages")) > INPUT_CAP_CHARS:
            self._json(413, {"error": {"message": "input too long", "type": "input_cap"}})
            return

        with _lock:
            count = _read_count()
            if count >= MSG_LIMIT:
                self._json(429, {"error": {"message": "message limit reached for this team",
                                           "type": "message_limit"}})
                return
            _write_count(count + 1)

        requested = body.get("max_tokens")
        capped = min(requested, OUTPUT_CAP_TOKENS) if requested else OUTPUT_CAP_TOKENS

        # Try each upstream in priority order; fall back on a rate limit, server error, timeout,
        # or a 200 that is not a valid chat completion (some free endpoints answer non-chat
        # requests with a bare "OK").
        last = (502, b'{"error":{"message":"no upstream reachable","type":"upstream"}}',
                "application/json")
        for up in UPSTREAMS:
            out = dict(body)
            out["model"] = up["model"]
            out["max_tokens"] = capped
            status, data, ctype = self._send(up, json.dumps(out).encode())
            if status == 200 and _is_completion(data):
                self._respond(status, data, ctype)
                return
            last = (status, data, ctype)
        self._respond(*last)

    def _send(self, up, payload):
        headers = {"Content-Type": "application/json"}
        if up["key"]:
            headers["Authorization"] = f"Bearer {up['key']}"
        try:
            with httpx.Client(timeout=UPSTREAM_TIMEOUT) as client:
                resp = client.post(up["url"], content=payload, headers=headers)
            return resp.status_code, resp.content, resp.headers.get("Content-Type", "application/json")
        except httpx.HTTPError as e:
            return 599, json.dumps({"error": {"message": f"upstream error: {e}",
                                              "type": "upstream"}}).encode(), "application/json"


def main():
    port = int(os.environ.get("LLM_PROXY_PORT", "9000"))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    summary = ", ".join(f"{u['model']}@{u['url'].split('/')[2]}" for u in UPSTREAMS)
    print(f"llm-proxy listening on :{port} -> [{summary}] "
          f"(msg_limit={MSG_LIMIT}, input_cap={INPUT_CAP_CHARS}, output_cap={OUTPUT_CAP_TOKENS})",
          flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
