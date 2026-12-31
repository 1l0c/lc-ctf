"""Project setup: dependencies, settings, admin and management commands."""

import os
import subprocess
import sys
from pathlib import Path

import pytest
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management import CommandError, call_command

BACKEND = Path(__file__).resolve().parent.parent


def test_graphene_django_works_on_this_stack():
    """graphene_django 2.16.0 must import and run a query on Python 3.14 with Django 6.0.6."""
    import django
    import graphene
    import graphene_django
    from graphene_django import DjangoObjectType

    from ctf.models import Team

    assert graphene_django.__version__ == "2.16.0"
    assert django.get_version() == "6.0.6"
    assert sys.version_info[:2] == (3, 14)

    class TeamType(DjangoObjectType):
        class Meta:
            model = Team
            fields = ("id", "name")

    class Query(graphene.ObjectType):
        hello = graphene.String()

        def resolve_hello(self, info):
            return "world"

    schema = graphene.Schema(query=Query, types=[TeamType])
    result = schema.execute("{ hello }")
    assert result.errors is None
    assert result.data == {"hello": "world"}


def test_cookie_and_security_settings():
    assert settings.SESSION_COOKIE_NAME == "ctf_platform_session"
    assert settings.CSRF_COOKIE_NAME == "ctf_platform_csrf"
    assert settings.SESSION_COOKIE_HTTPONLY is True
    assert settings.DEBUG is False
    assert "axes" in settings.INSTALLED_APPS
    assert settings.MIDDLEWARE[-1] == "axes.middleware.AxesMiddleware"
    assert "whitenoise.middleware.WhiteNoiseMiddleware" in settings.MIDDLEWARE
    assert settings.LABS_DIR.name == "labs"


def _run_settings(env: dict[str, str], code: str) -> subprocess.CompletedProcess:
    base = {k: v for k, v in os.environ.items() if not k.startswith(("CTF_", "LABS_DIR", "DJANGO_"))}
    return subprocess.run(
        [sys.executable, "-c", f"import django, os; os.environ['DJANGO_SETTINGS_MODULE']='config.settings'; {code}"],
        cwd=BACKEND,
        env={**base, **env},
        capture_output=True,
        text=True,
        check=False,
    )


def test_settings_require_secrets_outside_debug():
    result = _run_settings({}, "django.setup()")
    assert result.returncode != 0
    assert "CTF_DJANGO_SECRET_KEY" in result.stderr


def test_settings_from_environment(tmp_path):
    env = {
        "CTF_DJANGO_SECRET_KEY": "k",
        "CTF_FLAG_SECRET": "f",
        "CTF_DB_PATH": str(tmp_path / "x.sqlite3"),
        "LABS_DIR": str(tmp_path),
        "CTF_PUBLIC_HOST": "10.0.0.5",
    }
    code = (
        "from django.conf import settings as s; django.setup(); "
        "print(s.DEBUG, s.DATABASES['default']['NAME'], s.LABS_DIR, '10.0.0.5' in s.ALLOWED_HOSTS)"
    )
    result = _run_settings(env, code)
    assert result.returncode == 0, result.stderr
    assert result.stdout.split() == ["False", str(tmp_path / "x.sqlite3"), str(tmp_path), "True"]
    debug = _run_settings({"CTF_DEBUG": "1"}, "from django.conf import settings as s; django.setup(); print(s.DEBUG)")
    assert debug.stdout.strip() == "True"


@pytest.mark.django_db
def test_ensure_admin_creates_and_updates(monkeypatch):
    monkeypatch.setenv("CTF_ADMIN_PASSWORD", "first-password")
    call_command("ensure_admin")
    user = get_user_model().objects.get(username="admin")
    assert user.is_superuser and user.is_staff
    assert user.check_password("first-password")

    monkeypatch.setenv("CTF_ADMIN_PASSWORD", "second-password")
    user.is_staff = False
    user.save()
    call_command("ensure_admin")
    user.refresh_from_db()
    assert user.is_staff
    assert user.check_password("second-password")
    assert get_user_model().objects.count() == 1


@pytest.mark.django_db
def test_ensure_admin_keeps_hash_when_password_unchanged(monkeypatch):
    # A new hash would invalidate the facilitator's session at every backend restart.
    monkeypatch.setenv("CTF_ADMIN_PASSWORD", "same-password")
    call_command("ensure_admin")
    first = get_user_model().objects.get(username="admin").password
    call_command("ensure_admin")
    assert get_user_model().objects.get(username="admin").password == first


@pytest.mark.django_db
def test_ensure_admin_needs_password(monkeypatch):
    monkeypatch.delenv("CTF_ADMIN_PASSWORD", raising=False)
    with pytest.raises(CommandError):
        call_command("ensure_admin")


@pytest.mark.django_db
def test_admin_pages_load(admin_client, labs):
    for url in ["/admin/", "/admin/ctf/lab/", "/admin/ctf/team/", "/admin/ctf/attempt/", "/admin/ctf/event/"]:
        assert admin_client.get(url).status_code == 200, url


@pytest.mark.django_db
def test_admin_login_locked_out_by_axes(client, django_user_model):
    django_user_model.objects.create_superuser("admin", password="right-password")
    for _ in range(5):
        client.post("/admin/login/", {"username": "admin", "password": "wrong"})
    response = client.post("/admin/login/", {"username": "admin", "password": "right-password"})
    assert response.status_code == 429


@pytest.mark.django_db
def test_axes_lockout_ignores_forged_forwarded_for(client, django_user_model, settings):
    # Behind nginx, X-Forwarded-For is "<whatever the client sent>, <real address>".
    settings.CTF_PROXY_COUNT = 1
    django_user_model.objects.create_superuser("admin", password="right-password")
    for i in range(5):
        client.post(
            "/admin/login/", {"username": "admin", "password": "wrong"}, HTTP_X_FORWARDED_FOR=f"6.6.6.{i}, 172.16.0.5"
        )
    response = client.post(
        "/admin/login/", {"username": "admin", "password": "right-password"}, HTTP_X_FORWARDED_FOR="7.7.7.7, 172.16.0.5"
    )
    assert response.status_code == 429


@pytest.mark.django_db
def test_no_missing_migrations():
    call_command("makemigrations", "--check", "--dry-run", verbosity=0)
