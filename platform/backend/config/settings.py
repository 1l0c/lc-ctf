"""Django settings for the CTF platform backend.

Every secret comes from the environment (see docs/contracts.md). Nothing secret is hard-coded.
"""

import os
import tempfile
from datetime import timedelta
from pathlib import Path

from django.core.exceptions import ImproperlyConfigured
from django.core.management.utils import get_random_secret_key

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BASE_DIR.parent.parent


def _env_list(name: str) -> list[str]:
    """Return a comma-separated environment variable as a list of non-empty items."""
    return [item.strip() for item in os.environ.get(name, "").split(",") if item.strip()]


DEBUG = os.environ.get("CTF_DEBUG") == "1"

SECRET_KEY = os.environ.get("CTF_DJANGO_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("CTF_DJANGO_SECRET_KEY must be set (or CTF_DEBUG=1 for development).")
    # Development only: a random key per process, so sessions do not survive a restart.
    SECRET_KEY = get_random_secret_key()

CTF_FLAG_SECRET = os.environ.get("CTF_FLAG_SECRET", "")
if not CTF_FLAG_SECRET and not DEBUG:
    raise ImproperlyConfigured("CTF_FLAG_SECRET must be set (or CTF_DEBUG=1 for development).")

CTF_SPAWNER_TOKEN = os.environ.get("CTF_SPAWNER_TOKEN", "")
CTF_SPAWNER_URL = os.environ.get("CTF_SPAWNER_URL", "http://spawner:9000")
CTF_PUBLIC_HOST = os.environ.get("CTF_PUBLIC_HOST", "")
# Spawner call timeouts in seconds: listing and extending are quick; start, restart and stop
# wait for `docker compose up --wait` / `down`.
CTF_SPAWNER_TIMEOUT = float(os.environ.get("CTF_SPAWNER_TIMEOUT", "5"))
CTF_SPAWNER_START_TIMEOUT = float(os.environ.get("CTF_SPAWNER_START_TIMEOUT", "60"))
# Per-team lock files that serialise instance starts across Gunicorn workers.
CTF_LOCK_DIR = os.environ.get("CTF_LOCK_DIR", os.path.join(tempfile.gettempdir(), "ctf-locks"))

# Lab definitions: one folder per lab with a lab.toml.
LABS_DIR = Path(os.environ.get("LABS_DIR", str(REPO_DIR / "labs"))).resolve()

ALLOWED_HOSTS = ["localhost", "127.0.0.1", "[::1]", "backend"]
if CTF_PUBLIC_HOST:
    ALLOWED_HOSTS.append(CTF_PUBLIC_HOST)
ALLOWED_HOSTS += _env_list("CTF_ALLOWED_HOSTS")
CSRF_TRUSTED_ORIGINS = _env_list("CTF_CSRF_TRUSTED_ORIGINS")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "graphene_django",
    "axes",
    "ctf",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    # Must be last, as documented by django-axes.
    "axes.middleware.AxesMiddleware",
]

AUTHENTICATION_BACKENDS = [
    "axes.backends.AxesStandaloneBackend",
    "django.contrib.auth.backends.ModelBackend",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.environ.get("CTF_DB_PATH", str(BASE_DIR / "db.sqlite3")),
        "OPTIONS": {
            # Take the write lock at the start of a transaction: avoids "database is locked"
            # upgrades under several Gunicorn workers.
            "transaction_mode": "IMMEDIATE",
            "timeout": 20,
            "init_command": "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL;",
        },
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True

STATIC_URL = "static/"
STATIC_ROOT = Path(os.environ.get("CTF_STATIC_ROOT", str(BASE_DIR / "staticfiles")))
STORAGES = {
    "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if DEBUG
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        )
    },
}

# Cookies: own names, because browsers share cookies across ports on one host (labs).
SESSION_COOKIE_NAME = "ctf_platform_session"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_AGE = 60 * 60 * 12
CSRF_COOKIE_NAME = "ctf_platform_csrf"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = os.environ.get("CTF_SECURE_COOKIES") == "1"

SECURE_CONTENT_TYPE_NOSNIFF = True
X_FRAME_OPTIONS = "DENY"
SECURE_REFERRER_POLICY = "same-origin"

# django-axes: lock the admin login after repeated failures, per user name and client IP.
AXES_FAILURE_LIMIT = 5
AXES_COOLOFF_TIME = timedelta(minutes=15)
AXES_LOCKOUT_PARAMETERS = [["username", "ip_address"]]
AXES_RESET_ON_SUCCESS = True
# Number of reverse proxies in front of Django (the `web` nginx container: 1). With 0, the
# client IP is REMOTE_ADDR; X-Forwarded-For is only trusted when a proxy count is set.
CTF_PROXY_COUNT = int(os.environ.get("CTF_PROXY_COUNT", "0"))
# Axes uses the same rule as the rate limits: the X-Forwarded-For entry added by our own proxy
# (counted from the right). ipware's proxy count took the left-most, client-supplied entry, so
# a forged header gave every login attempt a fresh address and bypassed the lockout.
AXES_CLIENT_IP_CALLABLE = "ctf.graphql.context.client_ip"

# GraphQL (ctf/graphql). GraphiQL and introspection only in debug mode; see ctf/graphql/limits.py.
GRAPHENE = {"SCHEMA": "ctf.graphql.schema.schema", "ATOMIC_MUTATIONS": False}
# Request bodies are small JSON documents; the admin has no uploads.
DATA_UPLOAD_MAX_MEMORY_SIZE = 512 * 1024

# Rate limits (count per window in seconds), stored in the database so all workers share them.
CTF_RATE_LIMITS = {
    # Failed join-code guesses.
    "join_session": (10, 600),
    "join_ip": (30, 600),
    # Team creation.
    "create_session": (5, 3600),
    "create_ip": (30, 3600),
}

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "loggers": {
        "ctf": {"handlers": ["console"], "level": "INFO", "propagate": False},
        "axes": {"handlers": ["console"], "level": "WARNING", "propagate": False},
        # graphql-core logs every resolver exception with its traceback; ctf.graphql logs them already.
        "graphql": {"handlers": ["console"], "level": "CRITICAL", "propagate": False},
    },
}
