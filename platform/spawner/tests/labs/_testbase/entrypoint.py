"""Test-lab entrypoint: store the flags, drop CTF_FLAGS from the environment, exec the server."""

import os
import sys

flags = os.environ.get("CTF_FLAGS", "{}")
with open("/tmp/flags.json", "w") as fh:
    fh.write(flags)
env = {k: v for k, v in os.environ.items() if k != "CTF_FLAGS"}
os.execve(sys.executable, [sys.executable, "/app/app.py", *sys.argv[1:]], env)
