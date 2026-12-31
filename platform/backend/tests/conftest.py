"""Shared fixtures: the fixture labs, teams, a running event and a controllable clock."""

from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from ctf.models import Lab, Team
from ctf.services import event as event_service
from ctf.services import labs_loader, teams

FIXTURE_LABS = Path(__file__).parent / "fixtures" / "labs"


class Clock:
    """A fake ``timezone.now`` that tests move forward explicitly."""

    def __init__(self) -> None:
        self.now = datetime(2026, 11, 12, 10, 0, tzinfo=UTC)

    def __call__(self) -> datetime:
        return self.now

    def advance(self, seconds: float) -> None:
        self.now += timedelta(seconds=seconds)


@pytest.fixture
def clock(mocker) -> Clock:
    """Patch django.utils.timezone.now (used by the services and auto_now fields)."""
    fake = Clock()
    mocker.patch("django.utils.timezone.now", fake)
    return fake


@pytest.fixture
def labs(db) -> dict[str, Lab]:
    """Load the fixture labs and enable all of them."""
    labs_loader.sync_labs(FIXTURE_LABS)
    Lab.objects.update(enabled=True)
    return {lab.slug: lab for lab in Lab.objects.all()}


@pytest.fixture
def make_team(db):
    """Create teams by name."""

    def make(name: str) -> Team:
        result = teams.create_team(name)
        assert result.ok, result
        return result.team

    return make


@pytest.fixture
def team(make_team) -> Team:
    """One team."""
    return make_team("Alpha")


@pytest.fixture
def running(db, clock):
    """A running 60-minute event."""
    result = event_service.start_event(60)
    assert result.ok
    return result.event


# ---- GraphQL layer ----


@pytest.fixture(autouse=True)
def _spawner_settings(settings, tmp_path):
    """Point the spawner client at a closed local port (fails fast) and locks at a temp folder."""
    settings.CTF_SPAWNER_URL = "http://127.0.0.1:9"
    settings.CTF_SPAWNER_TIMEOUT = 2
    settings.CTF_SPAWNER_START_TIMEOUT = 5
    settings.CTF_LOCK_DIR = str(tmp_path / "locks")
    settings.CTF_PUBLIC_HOST = ""


@pytest.fixture
def api(db):
    """An anonymous browser."""
    from tests.gql import Api

    return Api()


@pytest.fixture
def make_api(db):
    """Create more browsers."""
    from tests.gql import Api

    return Api


@pytest.fixture
def team_api(db, labs):
    """A browser that created the team "Alpha"; ``team_api.team`` holds its id, name and code."""
    from tests.gql import Api

    browser = Api()
    browser.team = browser.create_team("Alpha")
    return browser


@pytest.fixture
def other_api(db, labs, team_api):
    """A second browser in another team, "Bravo"."""
    from tests.gql import Api

    browser = Api()
    browser.team = browser.create_team("Bravo")
    return browser


@pytest.fixture
def staff_api(db, django_user_model):
    """A browser logged in as a Django staff user (the facilitator)."""
    from tests.gql import Api

    user = django_user_model.objects.create_user("facilitator", password="x", is_staff=True)
    browser = Api()
    browser.client.force_login(user)
    return browser


@pytest.fixture
def fake_spawner(settings, labs):
    """A running fake spawner that knows the fixture labs; the backend is pointed at it."""
    from tests.fake_spawner import FakeSpawner

    with FakeSpawner(settings.CTF_SPAWNER_TOKEN, list(labs)) as spawner:
        settings.CTF_SPAWNER_URL = spawner.url
        yield spawner
