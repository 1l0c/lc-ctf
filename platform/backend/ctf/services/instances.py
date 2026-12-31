"""Lab instances: start, extend, restart and stop through the spawner, with the backend's limits.

Limits enforced here, not by the spawner (docs/contracts.md, "Spawner API"): the event must be
running, the lab enabled, at most 3 running instances per team, and a 10-second cooldown per
team and lab between container changes (start after a stop, restart). Extend adds 10 minutes.
A per-team file lock serialises start and restart so parallel requests cannot exceed the limit.

A facilitator who is not in a team gets test instances instead (``Facilitator``): any lab on disk,
in any event state, under a reserved owner id that is not a team, so nothing reaches the scores.
"""

import contextlib
import fcntl
import logging
import os
import time
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from django.conf import settings

from ctf.models import Event, Lab, Team
from ctf.services import event as event_service
from ctf.services import flags, ratelimit, spawner_client
from ctf.services.results import Result
from ctf.services.spawner_client import SpawnedInstance, SpawnerError

logger = logging.getLogger("ctf.instances")


def max_instances() -> int:
    """How many instances one team may run at once (a session setting, 1 by default)."""
    return max(1, Event.load().max_instances)


# Owner id of the facilitators' test instances, shared by all of them. Far above any real team id;
# no team can own its flags, so a flag from a test instance is worth nothing to a team.
FACILITATOR_ID = 999_999
FACILITATOR_NAME = "Facilitator test"
FACILITATOR_MAX_INSTANCES = 3

RESTART_COOLDOWN_SECONDS = 10
EXTEND_SECONDS = 600
COOLDOWN_SCOPE = "instance"
LOCK_TIMEOUT_SECONDS = 90


@dataclass(frozen=True)
class Facilitator:
    """Owner of test instances; stands in for a ``Team`` in this module."""

    id: int = FACILITATOR_ID


Owner = Team | Facilitator


@dataclass(frozen=True)
class InstanceView:
    """What the GraphQL ``Instance`` type shows. ``state`` is lower case (stopped, starting, running)."""

    state: str
    url: str | None = None
    port: int | None = None
    expires_at: datetime | None = None
    remaining_seconds: int | None = None


STOPPED = InstanceView(state="stopped")


@dataclass(frozen=True)
class RunningLab:
    """A lab the team has an instance of (shown when the instance limit is reached)."""

    lab_slug: str
    lab_title: str


@dataclass(frozen=True)
class InstanceResult(Result):
    """Outcome of an instance action: maps to ``InstancePayload``."""

    instance: InstanceView | None = None
    # With ``instance_limit``: the team's running labs, most recently started first, so the
    # page can offer to stop the first one.
    running: tuple[RunningLab, ...] = ()


def view(instance: SpawnedInstance | None, host: str) -> InstanceView:
    """Turn a spawner instance into what participants see (``http://<host>:<port>``)."""
    if instance is None:
        return STOPPED
    return InstanceView(
        state=instance.state,
        url=f"http://{host}:{instance.port}",
        port=instance.port,
        expires_at=instance.expires_at,
        remaining_seconds=instance.remaining_seconds,
    )


def _cooldown_key(team_id: int, lab_slug: str) -> str:
    return f"{team_id}:{lab_slug}"


def cooldown_left(team_id: int, lab_slug: str) -> int:
    """Seconds until the team may start or restart this lab again; 0 when allowed."""
    age = ratelimit.last_hit_age(COOLDOWN_SCOPE, _cooldown_key(team_id, lab_slug))
    if age is None or age >= RESTART_COOLDOWN_SECONDS:
        return 0
    return max(1, int(RESTART_COOLDOWN_SECONDS - age + 0.999))


@contextlib.contextmanager
def team_lock(team_id: int) -> Iterator[None]:
    """Serialise instance changes of one team across Gunicorn workers and threads."""
    directory = Path(settings.CTF_LOCK_DIR)
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(directory / f"team-{int(team_id)}.lock", os.O_RDWR | os.O_CREAT, 0o600)
    try:
        deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() > deadline:
                    raise TimeoutError("instance lock busy") from None
                time.sleep(0.05)
        yield
    finally:
        os.close(fd)  # closing releases the lock


def _available_lab(slug: str, owner: Owner) -> Lab | None:
    """The lab, if this owner may run it: enabled ones for a team, any lab on disk for a facilitator."""
    if not isinstance(slug, str) or len(slug) > 64:
        return None
    labs = Lab.objects.filter(slug=slug, present=True)
    if not isinstance(owner, Facilitator):
        labs = labs.filter(enabled=True)
    return labs.prefetch_related("stages").first()


def _limit(owner: Owner) -> int:
    return FACILITATOR_MAX_INSTANCES if isinstance(owner, Facilitator) else max_instances()


def _limit_message(owner: Owner, limit: int) -> str:
    who = "You already run" if isinstance(owner, Facilitator) else "Your team already runs"
    return f"{who} {limit} instance(s); stop one first."


def _flags(team: Owner, lab: Lab) -> dict[str, str]:
    return flags.lab_flags(team.id, lab.slug, [stage.key for stage in lab.stages.all()])


def _lifetime_seconds(lab: Lab) -> int:
    return event_service.lab_lifetime_minutes(lab) * 60


def _precheck(team: Owner | None, lab_slug: str) -> tuple[Lab | None, InstanceResult | None]:
    if team is None:
        return None, InstanceResult.failure("no_team", "Join a team first.")
    if not isinstance(team, Facilitator) and not event_service.is_running():
        return None, InstanceResult.failure("event_not_running", "The session is not running.")
    lab = _available_lab(lab_slug, team)
    if lab is None:
        return None, InstanceResult.failure("lab_disabled", "This lab is not available.")
    return lab, None


def _spawner_failure(exc: SpawnerError) -> InstanceResult:
    if exc.code == "not_running":
        return InstanceResult.failure("not_running", exc.user_message, instance=STOPPED)
    return InstanceResult.failure("spawner_error", exc.user_message)


def _busy() -> InstanceResult:
    return InstanceResult.failure("spawner_error", "Another instance action of your team is in progress; try again.")


def team_instances(team_id: int) -> list[SpawnedInstance]:
    """Running instances of a team. Raises ``SpawnerError``."""
    return spawner_client.get_client().list_instances(team_id)


def _running_labs(team_id: int, running: list[SpawnedInstance]) -> tuple[RunningLab, ...]:
    """The team's running labs, most recently started (or restarted) first."""
    titles = dict(Lab.objects.filter(slug__in=[i.lab for i in running]).values_list("slug", "title"))

    def age(instance: SpawnedInstance) -> float:
        seconds = ratelimit.last_hit_age(COOLDOWN_SCOPE, _cooldown_key(team_id, instance.lab))
        return seconds if seconds is not None else float("inf")

    ordered = sorted(running, key=lambda instance: (age(instance), instance.lab))
    return tuple(RunningLab(i.lab, titles.get(i.lab, i.lab)) for i in ordered)


def start_instance(team: Owner | None, lab_slug: str, host: str) -> InstanceResult:
    """Start the team's instance of a lab. Returns the running one if it already exists.

    Errors: no_team, event_not_running, lab_disabled, instance_limit, cooldown, spawner_error.
    """
    lab, error = _precheck(team, lab_slug)
    if error:
        return error
    client = spawner_client.get_client()
    try:
        with team_lock(team.id):
            running = client.list_instances(team.id)
            current = next((i for i in running if i.lab == lab.slug), None)
            if current is not None:
                return InstanceResult.success("The instance is already running.", instance=view(current, host))
            limit = _limit(team)
            if len(running) >= limit:
                return InstanceResult.failure(
                    "instance_limit",
                    _limit_message(team, limit),
                    running=_running_labs(team.id, running),
                )
            wait = cooldown_left(team.id, lab.slug)
            if wait:
                return InstanceResult.failure("cooldown", f"Wait {wait} seconds before starting this lab again.")
            ratelimit.touch(COOLDOWN_SCOPE, _cooldown_key(team.id, lab.slug))
            instance = client.start(lab.slug, team.id, _flags(team, lab), _lifetime_seconds(lab))
    except SpawnerError as exc:
        return _spawner_failure(exc)
    except TimeoutError:
        return _busy()
    return InstanceResult.success("Instance started.", instance=view(instance, host))


def restart_instance(team: Owner | None, lab_slug: str, host: str) -> InstanceResult:
    """Replace the team's instance with a fresh one (same flags, full lifetime).

    Errors: no_team, event_not_running, lab_disabled, cooldown, instance_limit, spawner_error.
    """
    lab, error = _precheck(team, lab_slug)
    if error:
        return error
    client = spawner_client.get_client()
    try:
        with team_lock(team.id):
            wait = cooldown_left(team.id, lab.slug)
            if wait:
                return InstanceResult.failure("cooldown", f"Wait {wait} seconds before restarting again.")
            running = client.list_instances(team.id)
            others = [i for i in running if i.lab != lab.slug]
            limit = _limit(team)
            if len(others) >= limit:
                return InstanceResult.failure(
                    "instance_limit",
                    _limit_message(team, limit),
                )
            ratelimit.touch(COOLDOWN_SCOPE, _cooldown_key(team.id, lab.slug))
            instance = client.restart(lab.slug, team.id, _flags(team, lab), _lifetime_seconds(lab))
    except SpawnerError as exc:
        return _spawner_failure(exc)
    except TimeoutError:
        return _busy()
    return InstanceResult.success("Instance restarted.", instance=view(instance, host))


def extend_instance(team: Owner | None, lab_slug: str, host: str) -> InstanceResult:
    """Add 10 minutes to the team's running instance.

    Errors: no_team, event_not_running, lab_disabled, not_running, spawner_error.
    """
    lab, error = _precheck(team, lab_slug)
    if error:
        return error
    client = spawner_client.get_client()
    try:
        running = client.list_instances(team.id)
        if not any(i.lab == lab.slug for i in running):
            return InstanceResult.failure("not_running", "No instance is running for this lab.", instance=STOPPED)
        instance = client.extend(lab.slug, team.id, EXTEND_SECONDS)
    except SpawnerError as exc:
        return _spawner_failure(exc)
    return InstanceResult.success("Instance extended by 10 minutes.", instance=view(instance, host))


def stop_instance(team: Owner | None, lab_slug: str) -> InstanceResult:
    """Stop the team's instance of a lab (allowed in any event state, also for disabled labs).

    Errors: no_team, lab_disabled (no such lab), spawner_error.
    """
    if team is None:
        return InstanceResult.failure("no_team", "Join a team first.")
    if not isinstance(lab_slug, str) or not Lab.objects.filter(slug=lab_slug).exists():
        return InstanceResult.failure("lab_disabled", "This lab is not available.")
    try:
        with team_lock(team.id):
            spawner_client.get_client().stop(lab_slug, team.id)
            ratelimit.touch(COOLDOWN_SCOPE, _cooldown_key(team.id, lab_slug))
    except SpawnerError as exc:
        return _spawner_failure(exc)
    except TimeoutError:
        return _busy()
    return InstanceResult.success("Instance stopped.", instance=STOPPED)


def stop_team_instance(lab_slug: str, team_id: int) -> Result:
    """Facilitator: stop one team's instance of a lab. Errors: unknown_lab, unknown_team, spawner_error."""
    if not isinstance(lab_slug, str) or not Lab.objects.filter(slug=lab_slug).exists():
        return Result.failure("unknown_lab", "No such lab.")
    if team_id != FACILITATOR_ID and not Team.objects.filter(pk=team_id).exists():
        return Result.failure("unknown_team", "No such team.")
    try:
        spawner_client.get_client().stop(lab_slug, team_id)
    except SpawnerError as exc:
        return Result.failure("spawner_error", exc.user_message)
    return Result.success("Instance stopped.")


def stop_all_team_instances(team_id: int) -> bool:
    """Stop every instance of a team. Returns False if the spawner could not be reached."""
    client = spawner_client.get_client()
    try:
        for instance in client.list_instances(team_id):
            client.stop(instance.lab, team_id)
    except SpawnerError as exc:
        logger.warning("Could not stop the instances of team %s: %s", team_id, exc)
        return False
    return True
