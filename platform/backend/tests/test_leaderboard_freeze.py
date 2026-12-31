"""The leaderboard freeze near the end of a session: when it happens and what it hides."""

from datetime import timedelta

import pytest

from ctf.models import Event, Task, Team
from ctf.services import event as event_service
from ctf.services import scoring, submissions, wrong_answers
from tests.helpers import flag_of, task

MINUTE = 60


def frozen_at() -> object:
    return event_service.get_event().leaderboard_frozen_at


def capture_flag(team: Team) -> None:
    result = submissions.submit_answer(team, task("guided-demo", "main", "flag").id, flag_of(team.id, "guided-demo"))
    assert result.correct, result


def solve_lab(team: Team) -> None:
    capture_flag(team)
    for key, value in (("q1", "price"), ("q2", "checkout"), ("q3", "400")):
        assert submissions.submit_answer(team, task("guided-demo", "main", key).id, value).correct
    fix = Task.objects.get(stage__lab__slug="guided-demo", kind="fix")
    assert submissions.submit_fix(team, fix.id, fix.options.get(correct=True).id).correct


# ---- when ----


def test_freezes_by_default_at_90_percent(running, clock):
    start = clock.now
    assert event_service.get_event().freeze_percent == 90
    assert event_service.freezes_in_seconds() == 54 * MINUTE
    clock.advance(54 * MINUTE - 1)
    assert not event_service.is_frozen() and event_service.freezes_in_seconds() == 1
    # Read late: it still froze at the 54th minute.
    clock.advance(121)
    assert frozen_at() == start + timedelta(minutes=54)
    assert event_service.is_frozen() and event_service.is_running()
    assert event_service.freezes_in_seconds() is None


def test_pauses_do_not_count(running, clock):
    clock.advance(30 * MINUTE)
    event_service.pause_event()
    clock.advance(5 * 3600)
    assert event_service.freezes_in_seconds() == 24 * MINUTE
    event_service.resume_event()
    clock.advance(24 * MINUTE - 1)
    assert not event_service.is_frozen()
    clock.advance(1)
    assert frozen_at() == clock.now


def test_a_pause_after_the_freeze_keeps_its_moment(running, clock):
    clock.advance(54 * MINUTE)
    moment = frozen_at()
    clock.advance(2 * MINUTE)
    event_service.pause_event()
    clock.advance(3600)
    assert event_service.is_frozen()
    event_service.resume_event()
    clock.advance(MINUTE)
    assert frozen_at() == moment


def test_extending_follows_the_new_length(running, clock):
    clock.advance(55 * MINUTE)
    moment = frozen_at()
    event_service.extend_event(1)  # 90% of 61 minutes is still behind
    assert frozen_at() == moment
    event_service.extend_event(39)  # 90 of 100 minutes is ahead again
    assert not event_service.is_frozen()
    assert event_service.freezes_in_seconds() == 35 * MINUTE


def test_extending_a_paused_session(running, clock):
    clock.advance(55 * MINUTE)
    event_service.pause_event()
    event_service.extend_event(40)
    assert event_service.freezes_in_seconds() == 35 * MINUTE


def test_the_end_and_a_reopened_session(running, clock):
    clock.advance(61 * MINUTE)
    event = event_service.get_event()
    assert event.state == Event.State.ENDED and event.leaderboard_frozen_at is None
    event_service.extend_event(20)
    assert not event_service.is_frozen() and event_service.freezes_in_seconds() == 18 * MINUTE


def test_reset_keeps_the_setting(running, clock):
    event_service.set_leaderboard_freeze(80)
    clock.advance(50 * MINUTE)
    assert event_service.is_frozen()
    event_service.reset_event()
    event = event_service.get_event()
    assert event.freeze_percent == 80 and event.leaderboard_frozen_at is None and event.timer_seconds is None
    event_service.start_event(10)
    assert event_service.freezes_in_seconds() == 8 * MINUTE


def test_no_freeze_without_a_timer_or_when_off(clock, db):
    event_service.start_event(None)
    clock.advance(10 * 3600)
    assert not event_service.is_frozen() and event_service.freezes_in_seconds() is None
    event_service.reset_event()
    event_service.set_leaderboard_freeze(None)
    event_service.start_event(60)
    clock.advance(59 * MINUTE)
    assert not event_service.is_frozen()


def test_changing_the_setting_during_a_session(running, clock):
    clock.advance(40 * MINUTE)
    event_service.set_leaderboard_freeze(50)  # already past: freezes now, not ten minutes ago
    assert frozen_at() == clock.now
    event_service.set_leaderboard_freeze(75)
    assert not event_service.is_frozen()
    clock.advance(5 * MINUTE)
    assert event_service.is_frozen()
    event_service.set_leaderboard_freeze(None)
    assert not event_service.is_frozen()


def test_a_session_started_before_the_upgrade_still_freezes(running, clock):
    Event.objects.update(timer_seconds=None)
    clock.advance(55 * MINUTE)
    assert event_service.is_frozen()


@pytest.mark.parametrize("percent", [0, 100, -1, 1000])
def test_setting_rejects_bad_values(db, percent):
    assert event_service.set_leaderboard_freeze(percent).error == "invalid_freeze"
    assert event_service.get_event().freeze_percent == 90


# ---- what it hides ----


def test_scores_after_the_freeze_show_at_the_end(labs, make_team, running, clock):
    a, b = make_team("First"), make_team("Second")
    capture_flag(a)
    clock.advance(55 * MINUTE)
    solve_lab(b)
    board = scoring.leaderboard()
    assert board.frozen and board.frozen_at is not None
    assert [(r.team_name, r.score) for r in board.rows[:2]] == [(a.name, 50), (b.name, 0)]
    guided = next(lab for lab in board.labs if lab.slug == "guided-demo")
    assert guided.stages[0].solves == 1
    assert scoring.team_score(b.id) == 100 and scoring.team_rank(a.id) == 1
    # An answer accepted by the facilitator during the freeze does not move it either.
    question = task("guided-demo", "main", "q1")
    submissions.submit_answer(a, question.id, "the price field")
    assert wrong_answers.accept_answer(question.id, "the price field").ok
    assert scoring.leaderboard() == board

    clock.advance(10 * MINUTE)
    final = scoring.leaderboard()
    assert final.frozen and final.frozen_at is None
    assert [(r.team_name, r.score) for r in final.rows[:2]] == [(b.name, 100), (a.name, 60)]


EVERYTHING = """{ viewer { team { score rank } } event { frozen freezesInSeconds }
  leaderboard { frozen frozenAt rows { teamName score rank isViewer } labs { stages { solves } } }
  labs { slug teamPoints solvers { teamName } stages { solves solvers { teamName } } } }"""


def test_no_query_of_a_team_shows_what_others_did_after_the_freeze(team_api, other_api, api, running, clock):
    clock.advance(55 * MINUTE)
    before = team_api(EVERYTHING)
    bystander = api(EVERYTHING)
    solve_lab(Team.objects.get(name="Bravo"))
    assert team_api(EVERYTHING) == before
    assert api(EVERYTHING) == bystander
    assert before["event"] == {"frozen": True, "freezesInSeconds": None}
    assert before["leaderboard"]["frozenAt"] == "2026-11-12T10:54:00+00:00"


def test_a_team_sees_its_own_progress_during_the_freeze(team_api, other_api, running, clock):
    clock.advance(55 * MINUTE)
    solve_lab(Team.objects.get(name="Bravo"))
    data = other_api(EVERYTHING)
    assert data["viewer"]["team"]["score"] == 100
    assert [r["score"] for r in data["leaderboard"]["rows"]] == [0, 0]
    lab = next(lab for lab in data["labs"] if lab["slug"] == "guided-demo")
    assert lab["teamPoints"] == 100 and lab["solvers"] == [{"teamName": "Bravo"}]
    assert lab["stages"][0]["solves"] == 1


def test_control_stays_live_but_the_staff_leaderboard_is_frozen(team_api, staff_api, running, clock):
    clock.advance(55 * MINUTE)
    solve_lab(Team.objects.get(name="Alpha"))
    data = staff_api("{ control { freezePercent teams { score flags } } leaderboard { frozen rows { score } } }")
    assert data["control"] == {"freezePercent": 90, "teams": [{"score": 100, "flags": 1}]}
    assert data["leaderboard"] == {"frozen": True, "rows": [{"score": 0}]}


MUTATION = "mutation ($p: Int) { setLeaderboardFreeze(percent: $p) { ok error } }"


def test_only_staff_change_the_setting(team_api, api, staff_api, running):
    for browser in (team_api, api):
        assert browser(MUTATION, {"p": 50})["setLeaderboardFreeze"] == {"ok": False, "error": "not_staff"}
    assert event_service.get_event().freeze_percent == 90
    assert staff_api(MUTATION, {"p": 75})["setLeaderboardFreeze"]["ok"]
    assert event_service.get_event().freeze_percent == 75
    assert staff_api(MUTATION, {"p": 100})["setLeaderboardFreeze"]["error"] == "invalid_freeze"
    assert staff_api(MUTATION, {"p": None})["setLeaderboardFreeze"]["ok"]
    assert staff_api("{ control { freezePercent } }")["control"]["freezePercent"] is None
