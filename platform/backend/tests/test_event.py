from datetime import timedelta

import pytest
from django.utils import timezone

from ctf.models import Attempt, Completion, Event, HintTaken, Lab, Team
from ctf.services import event as event_service
from ctf.services import hints, submissions
from tests.helpers import flag_of, task

pytestmark = pytest.mark.django_db


def test_initial_state(clock):
    event = event_service.get_event()
    assert event.state == Event.State.PENDING
    assert not event_service.is_running()
    assert event_service.remaining_seconds() is None
    assert not event_service.is_frozen()


def test_start_with_duration(clock):
    result = event_service.start_event(30)
    assert result.ok
    assert result.event.state == Event.State.RUNNING
    assert event_service.is_running()
    assert event_service.remaining_seconds() == 1800
    clock.advance(100.5)
    assert event_service.remaining_seconds() == 1700


def test_start_without_timer(clock):
    assert event_service.start_event(None).ok
    assert event_service.remaining_seconds() is None
    clock.advance(10**6)
    assert event_service.is_running()


@pytest.mark.parametrize("minutes", [0, -5, 2**31])
def test_start_invalid_duration(clock, minutes):
    result = event_service.start_event(minutes)
    assert not result.ok
    assert result.error == "invalid_duration"


def test_cannot_start_twice(running):
    result = event_service.start_event(10)
    assert result.error == "invalid_state"


def test_pause_and_resume_keep_remaining_time(running, clock):
    clock.advance(600)
    assert event_service.pause_event().ok
    assert not event_service.is_running()
    assert event_service.remaining_seconds() == 3000
    clock.advance(10_000)
    assert event_service.get_event().state == Event.State.PAUSED
    assert event_service.remaining_seconds() == 3000
    assert event_service.resume_event().ok
    assert event_service.remaining_seconds() == 3000
    assert event_service.is_running()


def test_invalid_transitions(clock):
    assert event_service.pause_event().error == "invalid_state"
    assert event_service.resume_event().error == "invalid_state"
    assert event_service.end_event().error == "invalid_state"
    event_service.start_event(10)
    assert event_service.resume_event().error == "invalid_state"
    event_service.end_event()
    assert event_service.pause_event().error == "invalid_state"
    assert event_service.start_event(10).error == "invalid_state"


def test_end_freezes(running, clock):
    result = event_service.end_event()
    assert result.ok
    event = event_service.get_event()
    assert event.state == Event.State.ENDED
    assert event.ended_at == clock.now
    assert event.frozen_scoreboard is not None
    assert event_service.is_frozen()
    assert event_service.remaining_seconds() == 0


def test_end_from_paused(running):
    event_service.pause_event()
    assert event_service.end_event().ok


def test_timer_expiry_ends_event_automatically(running, clock):
    ends_at = running.ends_at
    clock.advance(3600)
    assert not event_service.is_running()
    event = event_service.get_event()
    assert event.state == Event.State.ENDED
    assert event.ended_at == ends_at
    assert event.frozen_scoreboard is not None


def test_reset_wipes_progress_but_keeps_teams_and_labs(labs, team, running):
    submissions.submit_answer(team, task("guided-demo", "main", "flag").id, flag_of(team.id, "guided-demo"))
    submissions.submit_answer(team, task("guided-demo", "main", "q1").id, "wrong")
    hints.take_hint(team, "guided-demo", "main")
    event_service.end_event()

    result = event_service.reset_event()

    assert result.ok
    assert Completion.objects.count() == 0
    assert Attempt.objects.count() == 0
    assert HintTaken.objects.count() == 0
    assert Team.objects.count() == 1
    assert Lab.objects.count() == 2
    event = event_service.get_event()
    assert event.state == Event.State.PENDING
    assert event.frozen_scoreboard is None
    assert event.started_at is None
    assert event_service.start_event(10).ok


@pytest.mark.parametrize(
    ("action", "state"),
    [("START", "running"), ("PAUSE", "paused"), ("RESUME", "running"), ("END", "ended"), ("RESET", "pending")],
)
def test_event_action_dispatch_sequence(clock, action, state):
    for step in ["START", "PAUSE", "RESUME", "END", "RESET"]:
        result = event_service.event_action(step, 30)
        assert result.ok, (step, result)
        if step == action:
            assert result.event.state == state
            break


def test_event_action_unknown(clock):
    assert event_service.event_action("explode").error == "bad_request"
    assert event_service.event_action("start", 5).ok


def test_default_lifetime(labs):
    assert event_service.set_default_lifetime(20).ok
    assert Event.load().default_lifetime_minutes == 20
    assert event_service.set_default_lifetime(0).error == "invalid_lifetime"
    lab = labs["guided-demo"]
    assert event_service.lab_lifetime_minutes(lab) == 15
    lab.lifetime_minutes = None
    assert event_service.lab_lifetime_minutes(lab) == 20


def test_event_is_a_singleton(db):
    Event(state=Event.State.RUNNING).save()
    Event().save()
    assert Event.objects.count() == 1


# ---- scheduled start ----


def _in(minutes: float):
    return timezone.now() + timedelta(minutes=minutes)


def test_schedule_shows_countdown_and_starts_itself(clock):
    scheduled = _in(5)
    result = event_service.schedule_start(scheduled, 30)
    assert result.ok
    assert result.event.scheduled_start_at == scheduled
    assert event_service.get_event().state == Event.State.PENDING
    assert event_service.starts_in_seconds() == 300
    clock.advance(120.5)
    assert event_service.starts_in_seconds() == 180
    assert not event_service.is_running()

    clock.advance(200)
    event = event_service.get_event()
    assert event.state == Event.State.RUNNING
    # The timer counts from the scheduled moment, not from the read that noticed it.
    assert event.started_at == scheduled
    assert event.scheduled_start_at is None
    assert event_service.starts_in_seconds() is None
    assert 1770 <= event_service.remaining_seconds() <= 1780


def test_scheduled_start_without_timer(clock):
    assert event_service.schedule_start(_in(1), None).ok
    clock.advance(61)
    event = event_service.get_event()
    assert event.state == Event.State.RUNNING
    assert event.ends_at is None


def test_scheduled_session_read_long_after_it_would_have_ended(clock):
    event_service.schedule_start(_in(1), 10)
    clock.advance(3600)
    event = event_service.get_event()
    assert event.state == Event.State.ENDED
    assert event.frozen_scoreboard is not None


@pytest.mark.parametrize(
    ("minutes_ahead", "duration"),
    [(None, 30), (0, 30), (-3, 30), (31 * 24 * 60, 30), (5, 0)],
)
def test_schedule_rejects_bad_values(clock, minutes_ahead, duration):
    start_at = None if minutes_ahead is None else _in(minutes_ahead)
    assert not event_service.schedule_start(start_at, duration).ok
    assert event_service.starts_in_seconds() is None


def test_schedule_reads_a_naive_time_in_the_server_time_zone(clock):
    naive = timezone.make_naive(_in(5))
    result = event_service.schedule_start(naive, 30)
    assert result.ok
    assert result.event.scheduled_start_at == _in(5)


def test_unschedule(clock):
    assert event_service.unschedule_start().error == "invalid_state"
    event_service.schedule_start(_in(5), 30)
    assert event_service.unschedule_start().ok
    clock.advance(600)
    assert event_service.get_event().state == Event.State.PENDING
    assert event_service.starts_in_seconds() is None


def test_manual_start_and_reset_clear_the_schedule(clock):
    event_service.schedule_start(_in(5), 30)
    assert event_service.start_event(30).ok
    assert event_service.get_event().scheduled_start_at is None
    assert event_service.schedule_start(_in(5), 30).error == "invalid_state"

    event_service.reset_event()
    event_service.schedule_start(_in(5), 30)
    event_service.reset_event()
    clock.advance(600)
    assert event_service.get_event().state == Event.State.PENDING


# ---- extend ----


def test_extend_adds_time_to_a_running_session(clock):
    event_service.start_event(30)
    clock.advance(600)
    result = event_service.extend_event(15)
    assert result.ok
    assert event_service.remaining_seconds() == 20 * 60 + 15 * 60
    # The session now outlives its first end time.
    clock.advance(21 * 60)
    assert event_service.is_running()
    clock.advance(15 * 60)
    assert event_service.get_event().state == Event.State.ENDED


def test_extend_a_paused_session_keeps_it_paused(clock):
    event_service.start_event(30)
    event_service.pause_event()
    assert event_service.extend_event(10).ok
    event = event_service.get_event()
    assert event.state == Event.State.PAUSED
    assert event_service.remaining_seconds() == 40 * 60
    event_service.resume_event()
    assert event_service.remaining_seconds() == 40 * 60


def test_a_session_has_no_length_limit(clock):
    week = 7 * 24 * 60
    assert event_service.start_event(week).ok
    assert event_service.remaining_seconds() == week * 60
    assert event_service.extend_event(week).ok
    assert event_service.remaining_seconds() == 2 * week * 60
    event_service.pause_event()
    assert event_service.extend_event(week).ok
    event_service.resume_event()
    assert event_service.remaining_seconds() == 3 * week * 60
    event_service.end_event()
    assert event_service.extend_event(week).ok
    assert event_service.remaining_seconds() == week * 60


def test_a_scheduled_session_has_no_length_limit(clock):
    start = timezone.now() + timedelta(hours=1)
    assert event_service.schedule_start(start, 7 * 24 * 60).ok
    assert event_service.get_event().scheduled_duration_minutes == 7 * 24 * 60


def test_extend_stops_where_the_timer_cannot_hold_more(clock):
    event_service.start_event(30)
    most = (2**31 - 1) // 60
    assert event_service.extend_event(most).error == "invalid_duration"
    assert event_service.remaining_seconds() == 1800
    assert event_service.extend_event(most - 30).ok


@pytest.mark.parametrize("minutes", [None, 0, -5, 2**31])
def test_extend_rejects_bad_values(clock, minutes):
    event_service.start_event(30)
    assert event_service.extend_event(minutes).error == "invalid_duration"
    assert event_service.remaining_seconds() == 1800


def test_extend_needs_a_started_session(clock):
    assert event_service.extend_event(10).error == "invalid_state"  # pending
    assert event_service.event_action("EXTEND", 10).error == "invalid_state"


# ---- no time limit ----


def test_remove_the_time_limit_of_a_running_session(clock):
    assert event_service.remove_time_limit().error == "invalid_state"  # pending
    event_service.start_event(30)
    assert event_service.event_action("NO_LIMIT").ok
    assert event_service.remaining_seconds() is None
    clock.advance(30 * 24 * 3600)
    assert event_service.is_running() and not event_service.is_frozen()
    assert event_service.remove_time_limit().error == "invalid_state"  # nothing to remove
    event_service.end_event()
    assert event_service.remove_time_limit().error == "invalid_state"  # ended


def test_remove_the_time_limit_while_paused(clock):
    event_service.start_event(30)
    event_service.pause_event()
    assert event_service.remove_time_limit().ok
    assert event_service.get_event().state == Event.State.PAUSED
    event_service.resume_event()
    clock.advance(24 * 3600)
    assert event_service.is_running() and event_service.remaining_seconds() is None


def test_removing_the_time_limit_lifts_the_freeze(clock):
    event_service.start_event(60)
    clock.advance(55 * 60)
    assert event_service.is_frozen()
    event_service.remove_time_limit()
    assert not event_service.is_frozen() and event_service.freezes_in_seconds() is None


@pytest.mark.parametrize("paused", [False, True])
def test_extend_sets_a_limit_on_a_session_without_one(clock, paused):
    event_service.start_event(None)
    clock.advance(5 * 3600)
    if paused:
        event_service.pause_event()
    assert event_service.extend_event(20).ok
    assert event_service.remaining_seconds() == 20 * 60
    assert event_service.freezes_in_seconds() == 18 * 60
    if paused:
        event_service.resume_event()
    clock.advance(20 * 60)
    assert event_service.get_event().state == Event.State.ENDED


def test_extend_reopens_an_ended_session(clock):
    event_service.start_event(30)
    clock.advance(31 * 60)
    ended = event_service.get_event()
    assert ended.state == Event.State.ENDED and ended.frozen_scoreboard is not None
    clock.advance(3600)  # reopened an hour after the end: the new time counts from now

    result = event_service.extend_event(20)
    assert result.ok and result.message == "Session reopened for 20 minutes."
    event = event_service.get_event()
    assert event.state == Event.State.RUNNING
    assert event.ended_at is None and event.frozen_scoreboard is None
    assert event_service.is_running() and not event_service.is_frozen()
    assert event_service.remaining_seconds() == 20 * 60
    # It ends again by itself, and can be reopened again.
    clock.advance(20 * 60)
    assert event_service.get_event().state == Event.State.ENDED
    assert event_service.event_action("EXTEND", 5).ok


def test_extend_reopens_a_session_ended_by_hand_without_a_timer(clock):
    event_service.start_event(None)
    event_service.end_event()
    assert event_service.extend_event(15).ok
    assert event_service.get_event().state == Event.State.RUNNING
    assert event_service.remaining_seconds() == 15 * 60


@pytest.mark.parametrize("minutes", [None, 0, 2**31])
def test_reopen_rejects_bad_values(clock, minutes):
    event_service.start_event(None)
    event_service.end_event()
    assert event_service.extend_event(minutes).error == "invalid_duration"
    assert event_service.get_event().state == Event.State.ENDED
