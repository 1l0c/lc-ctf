"""Solutions on demand: a team opens a lab's solution and can earn no more points on the lab."""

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


def test_the_team_keeps_what_it_earned_before(labs, team, on_demand, clock):
    solve(team)
    before = row(team)
    assert before.score == 100
    clock.advance(1)
    assert solutions.open_solution(team, labs[SLUG]).ok
    assert row(team) == before
    assert scoring.team_score(team.id) == 100
    assert scoring.lab_progress(team.id, labs[SLUG]).points == 100
    stage_id = labs[SLUG].stages.get().id
    assert scoring.stage_scores()[stage_id].solves == 1
    assert [s.team_id for s in scoring.stage_solvers()[stage_id]] == [team.id]


def test_nothing_more_can_be_earned_after_opening(labs, team, on_demand, clock):
    assert submissions.submit_answer(team, task(SLUG, "main", "q1").id, "price").points_awarded == 10
    clock.advance(1)
    solutions.open_solution(team, labs[SLUG])
    clock.advance(1)
    flag = submissions.submit_answer(team, task(SLUG, "main", "flag").id, flag_of(team.id, SLUG))
    question = submissions.submit_answer(team, task(SLUG, "main", "q2").id, "checkout")
    fix = Task.objects.get(stage__lab__slug=SLUG, kind="fix")
    fixed = submissions.submit_fix(team, fix.id, fix.options.get(correct=True).id)
    for result in (flag, question, fixed):
        assert result.correct and result.points_awarded == 0
    submissions.submit_answer(team, task(SLUG, "main", "q3").id, "400")
    after = row(team)
    assert (after.score, after.flags, after.fixes, after.last_flag_at) == (10, 0, 0, None)
    progress = scoring.lab_progress(team.id, labs[SLUG])
    assert progress.points == 10 and progress.tasks_done == progress.tasks_total
    # Finishing with the solution in hand is not a solve.
    stage_id = labs[SLUG].stages.get().id
    assert stage_id not in scoring.stage_solvers()
    assert scoring.stage_scores()[stage_id].solves == 0


def test_hints_cost_only_before_opening(labs, team, on_demand, clock):
    first, second = Task.objects.filter(stage__lab__slug=SLUG).exclude(hint="")[:2]
    assert hints.take_task_hint(team, first).ok
    paid = row(team)
    assert paid.score < 0 and paid.hints == 1
    clock.advance(1)
    solutions.open_solution(team, labs[SLUG])
    clock.advance(1)
    assert hints.take_task_hint(team, second).ok
    assert row(team) == paid
    assert scoring.lab_progress(team.id, labs[SLUG]).points == paid.score


def test_other_teams_and_other_labs_still_earn(labs, team, make_team, on_demand, clock):
    other = make_team("Bravo")
    solutions.open_solution(team, labs[SLUG])
    clock.advance(1)
    solve(team)
    solve(other)
    assert row(team).score == 0 and row(other).score == 100
    elsewhere = Task.objects.filter(kind="flag").exclude(stage__lab__slug=SLUG).order_by("id").first()
    stage = elsewhere.stage
    result = submissions.submit_answer(team, elsewhere.id, flag_of(team.id, stage.lab.slug, stage.key))
    assert result.points_awarded == row(team).score > 0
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


def test_freeze_and_final_ranking(labs, team, on_demand, clock):
    submissions.submit_answer(team, task(SLUG, "main", "q1").id, "price")
    clock.advance(55 * 60)
    assert event_service.is_frozen()
    solutions.open_solution(team, labs[SLUG])
    clock.advance(1)
    submissions.submit_answer(team, task(SLUG, "main", "q2").id, "checkout")
    assert row(team).score == scoring.team_score(team.id) == 10
    event_service.end_event()
    assert row(team).score == 10
    assert scoring.lab_progress(team.id, labs[SLUG]).points == 10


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


def test_api_unsolved_tasks_are_worth_nothing_after_opening(team_api, labs, on_demand, clock):
    query = '{ lab(slug: "guided-demo") { teamPoints stages { tasks { id kind points hintCost done } } } }'

    def tasks():
        return team_api(query)["lab"]["stages"][0]["tasks"]

    first = tasks()[0]
    assert first["points"] == 10
    answer = 'mutation($t: ID!) { submitAnswer(taskId: $t, answer: "price") { correct } }'
    assert team_api(answer, {"t": first["id"]})["submitAnswer"]["correct"] is True
    clock.advance(1)
    team_api(OPEN)
    solved, *rest = tasks()
    assert solved["done"] is True and solved["points"] == 10
    assert rest and all(t["points"] == 0 and t["hintCost"] == 0 for t in rest)
    assert team_api(query)["lab"]["teamPoints"] == 10
