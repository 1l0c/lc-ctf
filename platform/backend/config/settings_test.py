"""Settings for the test suite: fixed test secrets and the fixture labs folder."""

import os
from pathlib import Path

os.environ.setdefault("CTF_DJANGO_SECRET_KEY", "test-only-django-secret-key-not-for-production")
os.environ.setdefault("CTF_FLAG_SECRET", "test-only-flag-secret")
os.environ.setdefault("CTF_SPAWNER_TOKEN", "test-only-spawner-token")
os.environ.setdefault("LABS_DIR", str(Path(__file__).resolve().parent.parent / "tests" / "fixtures" / "labs"))

from config.settings import *
from config.settings import STORAGES

DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
STORAGES = {**STORAGES, "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"}}
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
