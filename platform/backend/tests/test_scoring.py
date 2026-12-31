import pytest

from ctf.models import Completion, Event, HintTaken
from ctf.services import event as event_service
from ctf.services import hints, scoring, submissions
from tests.helpers import flag_of, task


def test_task_points():
    assert scoring.task_points("question") == 10
    score = scoring.StageScore(stage_id=1, value=321, solves=0, fix=40)
    assert scoring.task_points("fix", score) == 40
    assert scoring.task_points("flag", score) == 321
    assert scoring.task_points("question", score) == 10


pytestmark = pytest.mark.django_db


def capture(team, slug="guided-demo", stage="main"):
    result = submissions.submit_answer(team, task(slug, stage, "flag").id, flag_of(team.id, slug, stage))
    assert result.correct, result
    return result


@pytest.fixture
def six_teams(make_team):
    return [make_team(f"Team {i}") for i in range(6)]


def test_flag_points_are_fixed_however_many_teams_solve(labs, six_teams, running, clock):
    a, b = six_teams[:2]
    # guided-demo is easy (100 in total) with 3 questions and 1 fix: its flag is 100 - 30 - 20 = 50.
    first = capture(a)
    assert first.points_awarded == 50
    clock.advance(10)
    second = capture(b)
    assert second.points_awarded == 50
    assert scoring.team_score(a.id) == 50
    assert scoring.team_score(b.id) == 50
    stage = labs["guided-demo"].stages.get()
    assert scoring.stage_scores()[stage.id].solves == 2
    assert scoring.stage_scores()[stage.id].value == 50


def test_each_chain_stage_has_its_own_value(labs, six_teams, running):
    capture(six_teams[0], "chained-demo", "log")
    capture(six_teams[1], "chained-demo", "log")
    capture(six_teams[0], "chained-demo", "idor")
    scores = scoring.stage_scores()
    stages = {s.key: s for s in labs["chained-demo"].stages.all()}
    for key, stage in stages.items():
        fixes = stage.tasks.filter(kind="fix").count()
        # chained-demo is hard (500 a stage) and has no questions: 500 minus 100 per fix.
        assert scores[stage.id].value == 500 - 100 * fixes, key
    assert scoring.team_score(six_teams[0].id) == scores[stages["log"].id].value + scores[stages["idor"].id].value


def test_team_score_components(labs, six_teams, running):
    team = six_teams[0]
    capture(team)
    submissions.submit_answer(team, task("guided-demo", "main", "q1").id, "price")
    submissions.submit_answer(team, task("guided-demo", "main", "q2").id, "checkout")
    fix = task("guided-demo", "main", "fix1")
    correct = fix.options.get(correct=True)
    submissions.submit_fix(team, fix.id, correct.id)
    hints.take_hint(team, "chained-demo", "log")
    assert scoring.team_score(team.id) == 50 + 10 + 10 + 20 - 10
    row = scoring.team_row(team.id)
    assert (row.flags, row.fixes, row.hints) == (1, 1, 1)
    progress = scoring.lab_progress(team.id, labs["guided-demo"])
    assert progress == scoring.LabProgress(points=50 + 20 + 20, tasks_done=4, tasks_total=5)
    chained = scoring.lab_progress(team.id, labs["chained-demo"])
    assert chained == scoring.LabProgress(points=-10, tasks_done=0, tasks_total=4)
    assert scoring.lab_progress(None, labs["guided-demo"]).tasks_total == 5


def test_leaderboard_ordering_and_tie_breaks(labs, make_team, running, clock):
    early = make_team("Early")
    late = make_team("Late")
    hinted = make_team("Hinted")
    nothing = make_team("Nothing")
    hint_only = make_team("HintOnly")

    capture(early)
    clock.advance(60)
    capture(late)
    capture(hinted)  # same time as "late"
    hints.take_hint(hinted, "chained-demo", "log")
    submissions.submit_answer(hinted, task("guided-demo", "main", "q1").id, "price")
    submissions.submit_answer(early, task("guided-demo", "main", "q1").id, "price")
    submissions.submit_answer(late, task("guided-demo", "main", "q1").id, "price")
    hints.take_hint(late, "chained-demo", "idor")
    hints.take_hint(hint_only, "chained-demo", "idor")

    board = scoring.leaderboard()
    names = [r.team_name for r in board.rows]
    # Early: v + 20. Late and Hinted: v + 20 - 10, captured at the same time with one hint
    # each, so they share rank 2. Nothing: 0. HintOnly: -10.
    assert names[0] == "Early"
    assert {names[1], names[2]} == {"Late", "Hinted"}
    assert names[3:] == ["Nothing", "HintOnly"]
    ranks = {r.team_name: r.rank for r in board.rows}
    assert ranks == {"Early": 1, "Late": 2, "Hinted": 2, "Nothing": 4, "HintOnly": 5}
    assert board.rows[0].last_flag_at < board.rows[1].last_flag_at
    assert scoring.team_rank(nothing.id) == 4
    assert board.frozen is False


def test_fewer_hints_breaks_tie(labs, make_team, running, clock):
    a = make_team("A")
    b = make_team("B")
    capture(b)
    capture(a)  # same clock time as B
    # B: flag + 10 - 10 = flag, with 1 hint; A: flag with 0 hints.
    submissions.submit_answer(b, task("guided-demo", "main", "q1").id, "price")
    hints.take_hint(b, "chained-demo", "log")
    rows = scoring.leaderboard().rows
    assert rows[0].score == rows[1].score
    assert rows[0].last_flag_at == rows[1].last_flag_at
    assert [r.team_name for r in rows] == ["A", "B"]
    assert [r.rank for r in rows] == [1, 2]


def test_leaderboard_labs_lists_enabled_labs(labs, team, running):
    labs["chained-demo"].enabled = False
    labs["chained-demo"].save()
    board = scoring.leaderboard()
    assert [lab.slug for lab in board.labs] == ["guided-demo"]
    assert board.labs[0].stages[0].key == "main"
    assert board.labs[0].stages[0].value == 50


def test_frozen_scoreboard_after_end(labs, six_teams, running, clock):
    a, b, c = six_teams[:3]
    capture(a)
    event_service.end_event()
    frozen = scoring.leaderboard()
    assert frozen.frozen is True
    assert frozen.rows[0].team_name == a.name
    assert scoring.team_score(a.id) == 50

    # Nothing after the end changes the frozen result: a late completion (forced, since
    # submissions are closed), a new team, a deleted team, a hint.
    assert submissions.submit_answer(b, task("guided-demo", "main", "flag").id, flag_of(b.id, "guided-demo")).error
    clock.advance(5)
    Completion.objects.create(team=b, task=task("guided-demo", "main", "flag"), created_at=clock.now)
    stage = labs["guided-demo"].stages.get()
    HintTaken.objects.create(team=a, stage=stage, task=stage.tasks.get(key="flag"))
    c.delete()

    again = scoring.leaderboard()
    assert again == frozen
    assert scoring.team_score(a.id) == 50
    assert scoring.team_score(b.id) == 0
    stage = labs["guided-demo"].stages.get()
    assert scoring.stage_scores()[stage.id].value == 50
    assert scoring.lab_progress(a.id, labs["guided-demo"]).points == 50


def test_frozen_snapshot_survives_roundtrip(labs, six_teams, running, clock):
    capture(six_teams[0])
    event_service.end_event()
    event = Event.load()
    board = scoring.leaderboard(event)
    assert board.rows[0].last_flag_at == clock.now
    assert len(board.rows) == 6
    assert event.frozen_scoreboard["teams"] == 6


def test_frozen_without_snapshot_uses_cutoff(labs, six_teams, running, clock):
    capture(six_teams[0])
    event_service.end_event()
    event = Event.load()
    event.frozen_scoreboard = None
    event.save()
    clock.advance(5)
    Completion.objects.create(team=six_teams[1], task=task("guided-demo", "main", "flag"), created_at=clock.now)
    board = scoring.leaderboard()
    assert board.frozen
    assert [r.flags for r in board.rows][:2] == [1, 0]


def test_timer_expiry_freezes_at_end_time(labs, six_teams, running, clock):
    capture(six_teams[0])
    clock.advance(3601)
    board = scoring.leaderboard()
    assert board.frozen
    assert board.rows[0].score == 50


def test_stage_totals_follow_the_difficulty(labs):
    tops = scoring.flag_tops()
    for lab, total, fix in ((labs["guided-demo"], 100, 20), (labs["chained-demo"], 500, 100)):
        assert scoring.stage_total(lab.difficulty) == total
        for stage in lab.stages.all():
            questions = stage.tasks.filter(kind="question").count()
            fixes = stage.tasks.filter(kind="fix").count()
            assert tops[stage.id] + 10 * questions + fix * fixes == total
            assert scoring.stage_scores()[stage.id].fix == fix
            # The flag is the largest single part.
            assert tops[stage.id] > fix


def test_stage_total_by_difficulty():
    assert [scoring.stage_total(d) for d in ("easy", "medium", "hard", "insane")] == [100, 300, 500, 700]
    assert scoring.fix_points(700) == 140
    assert scoring.flag_top(3, 1, 700) == 530
    assert [scoring.fix_points(t) for t in (100, 300, 500)] == [20, 60, 100]
    assert scoring.flag_top(3, 1, 100) == 50
    assert scoring.flag_top(3, 1, 300) == 210
    assert scoring.flag_top(3, 1, 500) == 370
    assert scoring.flag_top(4, 3, 100) == 10


def test_lab_total_points(labs):
    assert scoring.lab_total_points(labs["guided-demo"]) == 100
    assert scoring.lab_total_points(labs["chained-demo"]) == 500 * labs["chained-demo"].stages.count()


def test_refresh_snapshot_recalculates_an_ended_session(labs, six_teams, running):
    assert scoring.refresh_snapshot() is False  # nothing has ended yet
    capture(six_teams[0])
    event_service.end_event()
    event = Event.load()
    # A result stored under an older rule: wrong flag value and score.
    stage = labs["guided-demo"].stages.get()
    event.frozen_scoreboard["stages"][str(stage.id)]["value"] = 999
    event.frozen_scoreboard["rows"][0]["score"] = 999
    event.save()
    # Task values follow the current rule even before the refresh.
    assert scoring.stage_scores()[stage.id].value == 50
    assert scoring.refresh_snapshot() is True
    assert scoring.leaderboard().rows[0].score == 50
    assert scoring.leaderboard().frozen is True


def test_closed_tasks_are_counted_apart_from_done_ones(labs, team, running):
    lab = labs["guided-demo"]
    assert scoring.lab_progress(team.id, lab).tasks_closed == 0
    q1 = task("guided-demo", "main", "q1")
    for i in range(2):
        submissions.submit_answer(team, q1.id, f"wrong{i}")
    assert scoring.lab_progress(team.id, lab).tasks_closed == 0  # still one attempt left
    submissions.submit_answer(team, q1.id, "wrong2")
    assert scoring.lab_progress(team.id, lab).tasks_closed == 1

    capture(team)
    fix = task("guided-demo", "main", "fix1")
    submissions.submit_fix(team, fix.id, fix.options.filter(correct=False).first().id)
    progress = scoring.lab_progress(team.id, lab)
    assert (progress.tasks_done, progress.tasks_closed, progress.tasks_total) == (1, 2, 5)

    # A question answered correctly after wrong tries is done, not closed.
    q2 = task("guided-demo", "main", "q2")
    submissions.submit_answer(team, q2.id, "nope")
    submissions.submit_answer(team, q2.id, "checkout")
    progress = scoring.lab_progress(team.id, lab)
    assert (progress.tasks_done, progress.tasks_closed) == (2, 2)
