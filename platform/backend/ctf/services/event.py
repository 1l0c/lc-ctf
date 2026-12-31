"""Event (session) lifecycle: start, pause, resume, end, reset, and the timer.

States: PENDING -> RUNNING <-> PAUSED -> ENDED; reset returns to PENDING from any state, and
extending an ended session reopens it (ENDED -> RUNNING).
A session without a time limit has no timer and runs until the facilitator ends it.
A running event whose timer has run out is ended automatically the next time it is read.
A pending event can have a scheduled start: it is started the next time it is read at or after
that time, as if the facilitator had pressed Start at the scheduled moment.
Near the end of a timed session the public leaderboard freezes (``freeze_percent``): teams keep
scoring, but the ranking they see stays as it was until the session ends.
"""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db import transaction
from django.utils import timezone

from ctf.models import Attempt, Completion, Event, HintTaken, Lab, SolutionOpened
from ctf.services.results import Result

# A session can be as long as the facilitator wants. The only bound is technical: the remaining
# time travels as a 32-bit GraphQL Int of seconds (about 68 years).
MAX_TIMER_SECONDS = 2**31 - 1
TIMER_TOO_LONG = "That is longer than the timer can hold."
MAX_LIFETIME_MINUTES = 240
# Upper bound of the facilitator's "instances per team" setting.
MAX_INSTANCES_LIMIT = 10
MAX_START_AHEAD_DAYS = 30
# Bounds of the "freeze the leaderboard at N% of the time" setting.
MIN_FREEZE_PERCENT = 1
MAX_FREEZE_PERCENT = 99

State = Event.State


@dataclass(frozen=True)
class EventResult(Result):
    """Outcome of an event action: maps to ``EventPayload``."""

    event: Event | None = None


def get_event() -> Event:
    """Return the event after applying what time has decided.

    A scheduled start that is due starts the session; a timer that has run out ends it (which
    stores the final scoreboard); otherwise the leaderboard freezes when its moment has come.
    A start and one of the others can apply in the same read.
    """
    event = Event.load()
    if _start_is_due(event):
        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=1)
            if _start_is_due(event):
                _begin(event, at=event.scheduled_start_at, duration_minutes=event.scheduled_duration_minutes)
    if event.state == State.RUNNING and event.ends_at is not None and timezone.now() >= event.ends_at:
        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=1)
            if event.state == State.RUNNING and event.ends_at is not None and timezone.now() >= event.ends_at:
                _finish(event, ended_at=event.ends_at)
    if _freeze_is_due(event):
        with transaction.atomic():
            event = Event.objects.select_for_update().get(pk=1)
            if _freeze_is_due(event):
                event.leaderboard_frozen_at = timezone.now() + timedelta(seconds=_seconds_to_freeze(event))
                event.save(update_fields=["leaderboard_frozen_at"])
    return event


def is_running(event: Event | None = None) -> bool:
    """True when teams can submit answers and start instances."""
    event = event or get_event()
    if event.state != State.RUNNING:
        return False
    return event.ends_at is None or timezone.now() < event.ends_at


def is_frozen(event: Event | None = None) -> bool:
    """True when the public leaderboard no longer moves: near the end of the session, and after it."""
    event = event or get_event()
    return event.state == State.ENDED or event.leaderboard_frozen_at is not None


def freezes_in_seconds(event: Event | None = None) -> int | None:
    """Seconds until the leaderboard freezes; None when it is frozen already or never will be."""
    event = event or get_event()
    if event.leaderboard_frozen_at is not None:
        return None
    left = _seconds_to_freeze(event)
    return None if left is None else max(0, math.ceil(left))


def remaining_seconds(event: Event | None = None) -> int | None:
    """Seconds left on the timer; None when there is no timer or the event has not started."""
    event = event or get_event()
    if event.state == State.RUNNING:
        if event.ends_at is None:
            return None
        return max(0, math.ceil((event.ends_at - timezone.now()).total_seconds()))
    if event.state == State.PAUSED:
        return event.paused_remaining_seconds
    if event.state == State.ENDED:
        return 0
    return None


def starts_in_seconds(event: Event | None = None) -> int | None:
    """Seconds until the scheduled start; None when nothing is scheduled or the event has started."""
    event = event or get_event()
    if event.state != State.PENDING or event.scheduled_start_at is None:
        return None
    return max(0, math.ceil((event.scheduled_start_at - timezone.now()).total_seconds()))


def schedule_start(start_at: datetime | None, duration_minutes: int | None) -> EventResult:
    """Plan the start of a PENDING session at ``start_at``; teams see a countdown to it."""
    if start_at is None:
        return EventResult.failure("invalid_start", "Choose the date and time of the start.")
    if timezone.is_naive(start_at):
        start_at = timezone.make_aware(start_at)
    now = timezone.now()
    if start_at <= now:
        return EventResult.failure("invalid_start", "The start must be in the future.")
    if start_at > now + timedelta(days=MAX_START_AHEAD_DAYS):
        return EventResult.failure("invalid_start", f"The start must be within {MAX_START_AHEAD_DAYS} days.")
    if duration_minutes is not None and duration_minutes < 1:
        return EventResult.failure("invalid_duration", "Duration must be at least 1 minute.")
    if duration_minutes is not None and duration_minutes * 60 > MAX_TIMER_SECONDS:
        return EventResult.failure("invalid_duration", TIMER_TOO_LONG)
    event = get_event()
    if event.state != State.PENDING:
        return EventResult.failure("invalid_state", "Only a session that has not started can be scheduled.")
    event.scheduled_start_at = start_at
    event.scheduled_duration_minutes = duration_minutes
    event.save()
    return EventResult.success("Start scheduled.", event=event)


def unschedule_start() -> EventResult:
    """Cancel a scheduled start; the session stays PENDING until it is started by hand."""
    event = get_event()
    if event.state != State.PENDING or event.scheduled_start_at is None:
        return EventResult.failure("invalid_state", "No start is scheduled.")
    event.scheduled_start_at = None
    event.scheduled_duration_minutes = None
    event.save()
    return EventResult.success("Scheduled start cancelled.", event=event)


def start_event(duration_minutes: int | None) -> EventResult:
    """Start the session from PENDING. ``duration_minutes`` None means no timer."""
    if duration_minutes is not None and duration_minutes < 1:
        return EventResult.failure("invalid_duration", "Duration must be at least 1 minute.")
    if duration_minutes is not None and duration_minutes * 60 > MAX_TIMER_SECONDS:
        return EventResult.failure("invalid_duration", TIMER_TOO_LONG)
    event = get_event()
    if event.state != State.PENDING:
        return EventResult.failure("invalid_state", "The session can only be started once; reset it first.")
    _begin(event, at=timezone.now(), duration_minutes=duration_minutes)
    return EventResult.success("Session started.", event=event)


def pause_event() -> EventResult:
    """Pause a running session; the remaining time is kept."""
    event = get_event()
    if event.state != State.RUNNING:
        return EventResult.failure("invalid_state", "Only a running session can be paused.")
    event.paused_remaining_seconds = remaining_seconds(event)
    event.state = State.PAUSED
    event.save()
    return EventResult.success("Session paused.", event=event)


def resume_event() -> EventResult:
    """Resume a paused session with the time it had left."""
    event = get_event()
    if event.state != State.PAUSED:
        return EventResult.failure("invalid_state", "Only a paused session can be resumed.")
    left = event.paused_remaining_seconds
    event.ends_at = timezone.now() + timedelta(seconds=left) if left is not None else None
    event.paused_remaining_seconds = None
    event.state = State.RUNNING
    event.save()
    return EventResult.success("Session resumed.", event=event)


def extend_event(minutes: int | None) -> EventResult:
    """Add ``minutes`` to the timer of a running or paused session, or reopen an ended one.

    A session without a time limit gets one: it ends ``minutes`` from now.

    An ended session runs again for ``minutes`` from now: results are kept, teams can submit
    again and the scoreboard is live. The freeze follows the new length: a frozen leaderboard is
    live again when the extended session has not used that share of its time yet.
    """
    if minutes is None or minutes < 1:
        return EventResult.failure("invalid_duration", "Add at least 1 minute.")
    event = get_event()
    # The time left before the change; none when the session ended or has no timer.
    left = 0 if event.state == State.ENDED else remaining_seconds(event) or 0
    if left + minutes * 60 > MAX_TIMER_SECONDS:
        return EventResult.failure("invalid_duration", TIMER_TOO_LONG)
    if event.state == State.ENDED:
        event.state = State.RUNNING
        event.ends_at = timezone.now() + timedelta(minutes=minutes)
        event.timer_seconds = minutes * 60
        event.ended_at = None
        event.frozen_scoreboard = None
        event.save()
        return EventResult.success(f"Session reopened for {minutes} minutes.", event=event)
    if event.state not in (State.RUNNING, State.PAUSED):
        return EventResult.failure("invalid_state", "A session that has not started cannot be extended.")
    if remaining_seconds(event) is None:
        if event.state == State.RUNNING:
            event.ends_at = timezone.now() + timedelta(minutes=minutes)
        else:
            event.paused_remaining_seconds = minutes * 60
        event.timer_seconds = minutes * 60
        _apply_freeze_rule(event)
        event.save()
        return EventResult.success(f"Time limit set: {minutes} minutes from now.", event=event)
    total = _timer_total(event)
    if event.state == State.RUNNING:
        event.ends_at += timedelta(minutes=minutes)
    else:
        event.paused_remaining_seconds += minutes * 60
    event.timer_seconds = None if total is None else total + minutes * 60
    _apply_freeze_rule(event)
    event.save()
    return EventResult.success(f"Session extended by {minutes} minutes.", event=event)


def remove_time_limit() -> EventResult:
    """Drop the timer of a running or paused session: it stays open until it is ended by hand.

    Without a timer there is no freeze, so a frozen leaderboard is live again.
    """
    event = get_event()
    if event.state not in (State.RUNNING, State.PAUSED):
        return EventResult.failure("invalid_state", "Only a running or paused session has a time limit to remove.")
    if remaining_seconds(event) is None:
        return EventResult.failure("invalid_state", "This session has no time limit.")
    event.ends_at = None
    event.paused_remaining_seconds = None
    event.timer_seconds = None
    _apply_freeze_rule(event)
    event.save()
    return EventResult.success("Time limit removed.", event=event)


def end_event() -> EventResult:
    """End a running or paused session now and freeze the scoreboard."""
    event = get_event()
    if event.state not in (State.RUNNING, State.PAUSED):
        return EventResult.failure("invalid_state", "Only a running or paused session can be ended.")
    _finish(event, ended_at=timezone.now())
    return EventResult.success("Session ended; the scoreboard is frozen.", event=event)


def reset_event() -> EventResult:
    """Back to PENDING: wipe completions, attempts, hints and opened solutions; keep teams, labs and settings."""
    with transaction.atomic():
        Completion.objects.all().delete()
        Attempt.objects.all().delete()
        HintTaken.objects.all().delete()
        SolutionOpened.objects.all().delete()
        event = Event.load()
        event.state = State.PENDING
        event.started_at = event.ends_at = event.ended_at = None
        event.scheduled_start_at = None
        event.scheduled_duration_minutes = None
        event.paused_remaining_seconds = None
        event.timer_seconds = None
        event.leaderboard_frozen_at = None
        event.frozen_scoreboard = None
        event.save()
    return EventResult.success("Session reset.", event=event)


_ACTIONS = {
    "NO_LIMIT": remove_time_limit,
    "PAUSE": pause_event,
    "RESUME": resume_event,
    "END": end_event,
    "RESET": reset_event,
    "UNSCHEDULE": unschedule_start,
}


def event_action(action: str, duration_minutes: int | None = None, start_at: datetime | None = None) -> EventResult:
    """Dispatch a GraphQL ``EventAction`` (START, SCHEDULE, UNSCHEDULE, EXTEND, NO_LIMIT, PAUSE...)."""
    name = action.upper()
    if name == "START":
        return start_event(duration_minutes)
    if name == "EXTEND":
        return extend_event(duration_minutes)
    if name == "SCHEDULE":
        return schedule_start(start_at, duration_minutes)
    if name in _ACTIONS:
        return _ACTIONS[name]()
    return EventResult.failure("bad_request", f"Unknown action {action!r}.")


def set_max_instances(count: int) -> Result:
    """Set how many instances one team may run at once. Running instances are not stopped."""
    if not 1 <= count <= MAX_INSTANCES_LIMIT:
        return Result.failure("invalid_limit", f"The limit must be 1 to {MAX_INSTANCES_LIMIT} instances.")
    event = Event.load()
    event.max_instances = count
    event.save(update_fields=["max_instances"])
    return Result.success("Instance limit updated.")


def set_solutions_on_demand(enabled: bool) -> Result:
    """Let teams open a lab's solution (and earn no more on it), or stop that. Opened solutions stay open."""
    event = Event.load()
    event.solutions_on_demand = enabled
    event.save(update_fields=["solutions_on_demand"])
    return Result.success("Teams can open solutions." if enabled else "Teams can no longer open solutions.")


def set_leaderboard_freeze(percent: int | None) -> Result:
    """Freeze the public leaderboard once ``percent`` % of the timer is used; None: never.

    Applies at once to the current session: it freezes now when that share is already used, and is
    live again when it is not (or when the freeze is switched off).
    """
    if percent is not None and not MIN_FREEZE_PERCENT <= percent <= MAX_FREEZE_PERCENT:
        return Result.failure(
            "invalid_freeze", f"The freeze must be at {MIN_FREEZE_PERCENT} to {MAX_FREEZE_PERCENT}% of the time."
        )
    event = get_event()
    event.freeze_percent = percent
    _apply_freeze_rule(event)
    event.save(update_fields=["freeze_percent", "leaderboard_frozen_at"])
    return Result.success("Leaderboard freeze updated.")


def set_default_lifetime(minutes: int) -> Result:
    """Set the facilitator default instance lifetime (used by labs without their own)."""
    if not 1 <= minutes <= MAX_LIFETIME_MINUTES:
        return Result.failure("invalid_lifetime", f"Lifetime must be 1 to {MAX_LIFETIME_MINUTES} minutes.")
    event = Event.load()
    event.default_lifetime_minutes = minutes
    event.save(update_fields=["default_lifetime_minutes"])
    return Result.success("Default lifetime updated.")


def lab_lifetime_minutes(lab: Lab, event: Event | None = None) -> int:
    """Instance lifetime of a lab: its own value from lab.toml, else the event default."""
    if lab.lifetime_minutes:
        return lab.lifetime_minutes
    return (event or Event.load()).default_lifetime_minutes


def _start_is_due(event: Event) -> bool:
    return (
        event.state == State.PENDING
        and event.scheduled_start_at is not None
        and timezone.now() >= event.scheduled_start_at
    )


def _timer_total(event: Event) -> float | None:
    """Length of the timer in seconds, without pauses; None without a timer."""
    if event.timer_seconds is not None:
        return event.timer_seconds
    # A session started before timer_seconds existed.
    if event.state == State.RUNNING and event.ends_at is not None and event.started_at is not None:
        return (event.ends_at - event.started_at).total_seconds()
    return None


def _seconds_to_freeze(event: Event) -> float | None:
    """Session time left before the freeze point, negative once it has passed; None: no freeze."""
    if event.freeze_percent is None:
        return None
    if event.state == State.RUNNING and event.ends_at is not None:
        left = (event.ends_at - timezone.now()).total_seconds()
    elif event.state == State.PAUSED and event.paused_remaining_seconds is not None:
        left = event.paused_remaining_seconds
    else:
        return None
    total = _timer_total(event)
    return None if total is None else left - total * (100 - event.freeze_percent) / 100


def _freeze_is_due(event: Event) -> bool:
    if event.leaderboard_frozen_at is not None:
        return False
    left = _seconds_to_freeze(event)
    return left is not None and left <= 0


def _apply_freeze_rule(event: Event) -> None:
    """Freeze or unfreeze after the setting or the timer changed (the caller saves).

    A leaderboard that stays frozen keeps its moment. One that freezes because of the change
    freezes now: what teams have already seen cannot be hidden again.
    """
    left = _seconds_to_freeze(event)
    if left is None or left > 0:
        event.leaderboard_frozen_at = None
    elif event.leaderboard_frozen_at is None:
        event.leaderboard_frozen_at = timezone.now()


def _begin(event: Event, at, duration_minutes: int | None) -> None:
    """Mark the event running since ``at``, with a timer of ``duration_minutes`` (None: no timer)."""
    event.state = State.RUNNING
    event.started_at = at
    event.ends_at = at + timedelta(minutes=duration_minutes) if duration_minutes else None
    event.timer_seconds = duration_minutes * 60 if duration_minutes else None
    event.leaderboard_frozen_at = None
    event.ended_at = None
    event.scheduled_start_at = None
    event.scheduled_duration_minutes = None
    event.paused_remaining_seconds = None
    event.frozen_scoreboard = None
    event.save()


def _finish(event: Event, ended_at) -> None:
    """Mark the event ended at ``ended_at`` and store the frozen scoreboard."""
    from ctf.services import scoring

    event.state = State.ENDED
    event.ended_at = ended_at
    event.paused_remaining_seconds = None
    event.leaderboard_frozen_at = None
    event.frozen_scoreboard = scoring.snapshot(cutoff=ended_at)
    event.save()
