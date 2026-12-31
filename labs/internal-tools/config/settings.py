import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent

SECRET_KEY = os.environ["DJANGO_SECRET_KEY"]
DEBUG = False
ALLOWED_HOSTS = ["*"]

INSTALLED_APPS = [
    "django.contrib.sessions",
    "django.contrib.messages",
    "tools",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": os.environ.get("DATABASE_PATH", "/tmp/tools.sqlite3"),
    }
}

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

SESSION_COOKIE_NAME = "internal-tools_session"
CSRF_COOKIE_NAME = "internal-tools_csrf"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
MESSAGE_STORAGE = "django.contrib.messages.storage.session.SessionStorage"

# This dashboard's canonical name on the company intranet. The status checker only fetches
# pages on this host, so colleagues cannot use it to reach arbitrary sites.
INTRANET_HOST = "intranet.corp"
CHECK_ALLOWED_HOSTS = ["intranet.corp"]

# The admin console verifies its access token with a signing key that the provisioning
# service hands out at deploy time; it is written to this file by `manage.py seed` and is
# never part of the source or the settings.
ADMIN_KEY_FILE = os.environ.get("ADMIN_KEY_FILE", "/tmp/admin_signing_key")
ADMIN_TOKEN_COOKIE = "internal-tools_admin"

# Status checker (link preview of an internal service's status page).
CHECK_TIMEOUT = 3  # seconds
CHECK_MAX_BYTES = 64 * 1024
