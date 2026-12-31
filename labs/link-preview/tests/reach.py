"""TCP reachability probe, read from stdin by `python - HOST:PORT ...` inside a lab container.

Prints {"HOST:PORT": "open" | <exception name>} for each target.
"""
import json
import socket
import sys

out = {}
for target in sys.argv[1:]:
    host, port = target.rsplit(":", 1)
    try:
        socket.create_connection((host, int(port)), timeout=2).close()
        out[target] = "open"
    except OSError as exc:
        out[target] = type(exc).__name__
print(json.dumps(out))
