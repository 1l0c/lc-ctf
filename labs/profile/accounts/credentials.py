"""The built-in administrator account.

The admin password is derived from the per-start Django secret key, so the seed command and
the running server agree on it without writing it to disk. The server only ever hands it to
the review bot over the private network; participants never see it.
"""
import hashlib

from django.conf import settings

ADMIN_USERNAME = "admin"


def admin_password():
    digest = hashlib.sha256(("profile-admin:" + settings.SECRET_KEY).encode()).hexdigest()
    return digest[:24]
