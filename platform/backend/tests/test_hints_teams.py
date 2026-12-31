import pytest

from ctf.models import Completion, HintTaken, Team
from ctf.services import event as event_service
from ctf.services import hints, scoring, submissions, teams
from tests.helpers import flag_of, task

pytestmark = pytest.mark.django_db


# ---- Hints ----


def test_take_hint_costs_once(labs, team, running):
    first = hints.take_hint(team, "guided-demo", "main")
    assert first.ok and first.charged
    assert first.hint == "Look at the hidden fields."
    second = hints.take_hint(team, "guided-demo", "main")
    assert second.ok and not second.charged
    assert second.hint == first.hint
    assert HintTaken.objects.count() == 1
    assert scoring.team_score(team.id) == -10
    assert hints.hint_taken(team.id, labs["guided-demo"].stages.get().id)


def test_hint_errors(labs, team, clock):
    assert hints.take_hint(None, "guided-demo", "main").error == "no_team"
    assert hints.take_hint(team, "guided-demo", "nope").error == "unknown_stage"
    assert hints.take_hint(team, "nope", "main").error == "unknown_stage"
    assert hints.take_hint(team, "guided-demo", "main").error == "event_not_running"
    labs["guided-demo"].enabled = False
    labs["guided-demo"].save()
    event_service.start_event(10)
    assert hints.take_hint(team, "guided-demo", "main").error == "unknown_stage"


def test_taken_hint_is_still_returned_after_the_event(labs, team, running):
    hints.take_hint(team, "chained-demo", "idor")
    event_service.end_event()
    result = hints.take_hint(team, "chained-demo", "idor")
    assert result.ok and result.hint == "Ticket ids are sequential."


# ---- Teams ----


def test_create_team(db):
    result = teams.create_team("  Red   Team ")
    assert result.ok
    assert result.team.name == "Red Team"
    assert len(result.team.join_code) == teams.CODE_LENGTH
    assert set(result.team.join_code) <= set(teams.CODE_ALPHABET)


@pytest.mark.parametrize("name", ["", "   ", "x" * 41, "bad\x00name", "tab\u200bname\x7f"])
def test_invalid_names(db, name):
    assert teams.create_team(name).error == "invalid_name"


def test_name_unique_case_insensitive(db):
    teams.create_team("Blue")
    assert teams.create_team("blue").error == "name_taken"
    assert teams.create_team(" BLUE ").error == "name_taken"


def test_join_codes_are_random_and_unique(db):
    codes = {teams.create_team(f"T{i}").team.join_code for i in range(30)}
    assert len(codes) == 30


def test_join_code_collision_retries(db, mocker):
    first = teams.create_team("One").team
    mocker.patch.object(teams, "new_join_code", side_effect=[first.join_code, "ZZZZZZZZ"])
    second = teams.create_team("Two")
    assert second.ok
    assert second.team.join_code == "ZZZZZZZZ"


def test_join_team(db):
    created = teams.create_team("Green").team
    code = created.join_code
    assert teams.join_team(code).team == created
    assert teams.join_team(f" {code.lower()[:4]}-{code.lower()[4:]} ").team == created
    assert teams.join_team("WRONG123").error == "invalid_code"
    assert teams.join_team("").error == "invalid_code"


def test_get_team(db):
    created = teams.create_team("Green").team
    assert teams.get_team(created.id) == created
    assert teams.get_team(None) is None
    assert teams.get_team(99999) is None


def test_delete_team_removes_progress(labs, team, running):
    submissions.submit_answer(team, task("guided-demo", "main", "flag").id, flag_of(team.id, "guided-demo"))
    hints.take_hint(team, "guided-demo", "main")
    assert teams.delete_team(team.id).ok
    assert not Team.objects.exists()
    assert not Completion.objects.exists()
    assert not HintTaken.objects.exists()
    assert teams.delete_team(team.id).error == "unknown_team"


# ---- Hints per task ----


def test_question_hint_and_flag_hint_are_separate(labs, team, running):
    q1, q2, flag = (task("guided-demo", "main", key) for key in ("q1", "q2", "flag"))
    assert q1.hint == "Open the page source and read the form."
    assert q2.hint == ""
    assert flag.hint == "Look at the hidden fields."

    first = hints.take_task_hint(team, q1)
    assert first.ok and first.charged and first.hint == q1.hint
    assert not hints.take_task_hint(team, q1).charged
    assert scoring.team_score(team.id) == -5  # a question's hint costs half the question
    # The stage's own hint is the flag task's hint, and is charged separately.
    assert not hints.hint_taken(team.id, q1.stage_id)
    assert hints.take_hint(team, "guided-demo", "main").charged
    assert hints.hint_taken(team.id, q1.stage_id)
    assert scoring.team_score(team.id) == -15  # 5 for the question's hint, 10 for the flag's
    assert scoring.team_row(team.id).hints == 2
    assert scoring.lab_progress(team.id, labs["guided-demo"]).points == -15
    assert HintTaken.objects.count() == 2


def test_task_hint_errors(labs, team, clock):
    q1, q2 = task("guided-demo", "main", "q1"), task("guided-demo", "main", "q2")
    assert hints.take_task_hint(None, q1).error == "no_team"
    assert hints.take_task_hint(team, None).error == "unknown_task"
    assert hints.take_task_hint(team, q2).error == "no_hint"
    assert hints.take_task_hint(team, q1).error == "event_not_running"
    assert hints.find_task("nope") is None


def test_answer_mask_shows_only_the_shape():
    from types import SimpleNamespace

    from ctf.services import answers

    def make(kind, answer_type="identifier", accepted=()):
        return SimpleNamespace(kind=kind, answer_type=answer_type, accepted_answers=list(accepted))

    assert answers.answer_mask(make("question", accepted=["price", "cost"])) == "*****"
    assert answers.answer_mask(make("question", "path", ["shop/views.py"])) == "****/*****.**"
    assert answers.answer_mask(make("question", "text", ["two words"])) == "*** *****"
    assert answers.answer_mask(make("question", "regex", ["a.*"])) is None
    assert answers.answer_mask(make("question", accepted=[])) is None
    assert answers.answer_mask(make("flag")) == "FLAG{" + "*" * 32 + "}"
    assert answers.answer_mask(make("fix")) is None


def test_no_charge_for_a_hint_on_a_finished_task(labs, team, running):
    q1 = task("guided-demo", "main", "q1")
    submissions.submit_answer(team, q1.id, "price")
    before = scoring.team_score(team.id)
    assert hints.take_task_hint(team, q1).error == "already_done"
    assert scoring.team_score(team.id) == before
    assert not HintTaken.objects.exists()


def test_a_hint_taken_before_finishing_stays_visible(labs, team, running):
    q1 = task("guided-demo", "main", "q1")
    assert hints.take_task_hint(team, q1).charged
    submissions.submit_answer(team, q1.id, "price")
    again = hints.take_task_hint(team, q1)
    assert again.ok and not again.charged and again.hint == q1.hint
