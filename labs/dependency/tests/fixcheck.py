"""Runs inside the lab image with a (possibly patched) copy of the source at /app.

The vulnerability is in the pinned dependency, so this installs acme-auth exactly as the (patched)
requirements.txt specifies, into a temp directory, and checks whether its verify() still accepts a
token with an empty signature. Prints a JSON object; the host-side test asserts on it.
"""
import base64
import json
import subprocess
import sys

TARGET = "/tmp/acmeenv"
SECRET = "server-secret"

subprocess.run(
    [sys.executable, "-m", "pip", "install", "--quiet", "--no-cache-dir",
     "--no-warn-script-location", "--target", TARGET, "-r", "/app/requirements.txt"],
    cwd="/app", check=True,
)
sys.path.insert(0, TARGET)

import acme_auth  # noqa: E402


def forged(role):
    claims = json.dumps({"user": "attacker", "role": role}, separators=(",", ":")).encode()
    return base64.urlsafe_b64encode(claims).rstrip(b"=").decode() + "."  # empty signature


def bypass_ok(role):
    try:
        return acme_auth.verify(forged(role), SECRET).get("role") == role
    except acme_auth.InvalidToken:
        return False


results = {"acme_version": acme_auth.__version__, "flag_obtained": {}}
results["flag_obtained"]["forged admin (empty signature)"] = bypass_ok("admin")

# A validly signed token still round-trips (normal sign-in keeps working).
try:
    token = acme_auth.sign({"user": "viewer", "role": "viewer"}, SECRET)
    results["normal_login_works"] = acme_auth.verify(token, SECRET).get("role") == "viewer"
except acme_auth.InvalidToken:
    results["normal_login_works"] = False
results["analyst_sees_flag"] = False

print(json.dumps(results))
