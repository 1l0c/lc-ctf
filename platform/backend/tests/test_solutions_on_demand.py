"""Solutions on demand: a team opens a lab's solution and gives up the lab's points."""

import pytest

from ctf.models import SolutionOpened, Task, Team
from ctf.services import event as event_service
from ctf.services import hints, scoring, solutions, submissions
from tests.helpers import flag_of, task

SLUG = "guided-demo"
LAB = """
query($slug: String!) {
  lab(slug: $slug) {
    solution takeaway solutionAnswers { answer } solutionFixes { diff }
    canOpenSolution solutionOpened teamPoints tasksDone solvers { teamName }
  }
}
"""
OPEN = 'mutation { openSolution(labSlug: "guided-demo") { ok error } }'


@pytest.fixture
def on_demand(running):
    event_service.set_solutions_on_demand(True)


def solve(team: Team) -> None:
    assert submissions.submit_answer(team, task(SLUG, "main", "flag").id, flag_of(team.id, SLUG)).correct
    for key, value in (("q1", "price"), ("q2", "checkout"), ("q3", "400")):
        assert submissions.submit_answer(team, task(SLUG, "main", key).id, value).correct
    fix = Task.objects.get(stage__lab__slug=SLUG, kind="fix")
    assert submissions.submit_fix(team, fix.id, fix.options.get(correct=True).id).correct


def row(team: Team, board: scoring.Leaderboard | None = None) -> scoring.LeaderboardRow:
    return next(r for r in (board or scoring.leaderboard()).rows if r.team_id == team.id)


def test_off_by_default(labs, team, running):
    result = solutions.open_solution(team, labs[SLUG])
    assert result.error == "solutions_off"
    assert not SolutionOpened.objects.exists()


def test_opening_takes_every_point_of_the_lab(labs, team, on_demand):
    solve(team)
    before = row(team)
    assert before.score == 100 and before.flags == 1 and before.fixes == 1
    assert solutions.open_solution(team, labs[SLUG]).ok
    after = row(team)
    assert (after.score, after.flags, after.fixes, after.last_flag_at) == (0, 0, 0, None)
    assert scoring.team_score(team.id) == 0
    progress = scoring.lab_progress(team.id, labs[SLUG])
    assert progress.points == 0 and progress.tasks_done == progress.tasks_total
    stage_id = labs[SLUG].stages.get().id
    assert scoring.stage_scores()[stage_id].solves == 0
    assert stage_id not in scoring.stage_solvers()


def test_hints_do_not_push_the_lab_below_zero(labs, team, on_demand):
    hinted = Task.objects.filter(stage__lab__slug=SLUG).exclude(hint="").first()
    assert hints.take_task_hint(team, hinted).ok
    assert row(team).score < 0
    solutions.open_solution(team, labs[SLUG])
    assert row(team).score == 0 and row(team).hints == 0
    assert scoring.lab_progress(team.id, labs[SLUG]).points == 0


def test_later_answers_are_accepted_for_no_points(labs, team, on_demand):
    solutions.open_solution(team, labs[SLUG])
    result = submissions.submit_answer(team, task(SLUG, "main", "q1").id, "price")
    assert result.correct and result.points_awarded == 0
    solve_flag = submissions.submit_answer(team, task(SLUG, "main", "flag").id, flag_of(team.id, SLUG))
    assert solve_flag.correct and solve_flag.points_awarded == 0
    assert row(team).score == 0


def test_other_teams_and_other_labs_keep_their_points(labs, team, make_team, on_demand):
    other = make_team("Bravo")
    solve(team)
    solve(other)
    elsewhere = Task.objects.filter(kind="flag").exclude(stage__lab__slug=SLUG).order_by("id").first()
    stage = elsewhere.stage
    assert submissions.submit_answer(team, elsewhere.id, flag_of(team.id, stage.lab.slug, stage.key)).correct
    both = row(team).score
    solutions.open_solution(team, labs[SLUG])
    assert row(team).score == both - 100 > 0
    assert row(other).score == 100
    assert [s.team_name for s in scoring.stage_solvers()[labs[SLUG].stages.get().id]] == ["Bravo"]


def test_opening_twice_is_recorded_once(labs, team, on_demand):
    assert solutions.open_solution(team, labs[SLUG]).ok
    assert solutions.open_solution(team, labs[SLUG]).ok
    assert SolutionOpened.objects.count() == 1


def test_a_revealed_solution_is_free(labs, team, on_demand):
    lab = labs[SLUG]
    lab.solution_revealed = True
    lab.save()
    assert solutions.open_solution(team, lab).ok
    assert not SolutionOpened.objects.exists()


def test_needs_a_running_session(labs, team, on_demand):
    event_service.pause_event()
    assert solutions.open_solution(team, labs[SLUG]).error == "event_not_running"
    event_service.resume_event()
    event_service.end_event()
    assert solutions.open_solution(team, labs[SLUG]).error == "event_not_running"


def test_the_frozen_leaderboard_does_not_show_it(labs, team, make_team, on_demand, clock):
    viewer = make_team("Bravo")
    solve(team)
    clock.advance(55 * 60)
    assert event_service.is_frozen()
    clock.advance(1)
    solutions.open_solution(team, labs[SLUG])
    stage_id = labs[SLUG].stages.get().id
    assert row(team).score == 100
    assert len(scoring.stage_solvers(viewer_team_id=viewer.id)[stage_id]) == 1
    assert stage_id not in scoring.stage_solvers(viewer_team_id=team.id)
    assert scoring.team_score(team.id) == 0
    event_service.end_event()
    assert row(team).score == 0


def test_reset_closes_opened_solutions_and_keeps_the_setting(labs, team, on_demand):
    solutions.open_solution(team, labs[SLUG])
    event_service.reset_event()
    assert not SolutionOpened.objects.exists()
    assert event_service.get_event().solutions_on_demand is True


# ---- GraphQL ----


def test_api_only_the_team_that_opened_it_sees_the_solution(team_api, other_api, staff_api, running):
    def lab(browser):
        return browser(LAB, {"slug": SLUG})["lab"]

    assert lab(team_api)["canOpenSolution"] is False
    assert team_api(OPEN)["openSolution"] == {"ok": False, "error": "solutions_off"}
    switch = "mutation { setSolutionsOnDemand(enabled: true) { ok error } }"
    assert team_api(switch)["setSolutionsOnDemand"] == {"ok": False, "error": "not_staff"}
    assert staff_api(switch)["setSolutionsOnDemand"]["ok"] is True
    assert staff_api("{ control { solutionsOnDemand } }")["control"]["solutionsOnDemand"] is True

    offered = lab(team_api)
    assert offered["canOpenSolution"] is True and offered["solutionOpened"] is False
    for field in ("solution", "takeaway", "solutionAnswers", "solutionFixes"):
        assert offered[field] is None
    assert team_api(OPEN)["openSolution"] == {"ok": True, "error": None}
    opened = lab(team_api)
    assert opened["solution"] == "Set the price to 0." and opened["solutionAnswers"]
    assert opened["solutionOpened"] is True and opened["canOpenSolution"] is False and opened["teamPoints"] == 0
    assert lab(other_api)["solution"] is None and lab(other_api)["solutionOpened"] is False

    # Switched off again: what is open stays open, nobody can open more.
    staff_api("mutation { setSolutionsOnDemand(enabled: false) { ok } }")
    assert lab(team_api)["solution"] is not None
    assert lab(other_api)["canOpenSolution"] is False


def test_api_refuses_without_a_team_or_for_a_hidden_lab(api, team_api, labs, on_demand):
    assert api(OPEN)["openSolution"] == {"ok": False, "error": "no_team"}
    lab = labs[SLUG]
    lab.enabled = False
    lab.save()
    assert team_api(OPEN)["openSolution"] == {"ok": False, "error": "unknown_lab"}
