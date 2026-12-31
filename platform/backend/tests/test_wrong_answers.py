import pytest

from ctf.models import Completion, Task
from ctf.services import event as event_service
from ctf.services import scoring, submissions, wrong_answers
from tests.helpers import flag_of, task

pytestmark = pytest.mark.django_db


def q(key="q1"):
    return task("guided-demo", "main", key)


def test_common_wrong_answers_grouped_by_normalised_form(labs, make_team, running, clock):
    a, b, c = make_team("A"), make_team("B"), make_team("C")
    submissions.submit_answer(a, q().id, "Amount")
    submissions.submit_answer(a, q().id, "amount.")  # same team twice: counted once
    submissions.submit_answer(b, q().id, "`amount`")
    submissions.submit_answer(c, q().id, "cost")
    submissions.submit_answer(c, q("q3").id, "200")
    submissions.submit_answer(c, task("guided-demo", "main", "flag").id, "FLAG{nope}")  # flags excluded

    result = wrong_answers.common_wrong_answers()
    pairs = [(w.answer, w.count) for w in result]
    assert pairs[0] == ("amount", 2)
    assert sorted(pairs[1:]) == [("200", 1), ("cost", 1)]
    first = result[0]
    assert first.task_id == q().id
    assert first.lab_slug == "guided-demo"
    assert first.prompt == q().prompt
    assert len(wrong_answers.common_wrong_answers(limit=1)) == 1


def test_accept_answer_and_regrade(labs, make_team, running, clock):
    a, b, c = make_team("A"), make_team("B"), make_team("C")
    submissions.submit_answer(a, q().id, "Amount")
    submissions.submit_answer(a, q().id, "amount")
    submissions.submit_answer(b, q().id, "'amount'")
    submissions.submit_answer(c, q().id, "cost")

    result = wrong_answers.accept_answer(q().id, "AMOUNT")

    assert result.ok
    assert result.regraded == 2
    assert "amount" in Task.objects.get(pk=q().id).accepted_answers
    assert set(Completion.objects.filter(task=q()).values_list("team__name", flat=True)) == {"A", "B"}
    assert scoring.team_score(a.id) == 10
    assert scoring.team_score(c.id) == 0
    assert [w.answer for w in wrong_answers.common_wrong_answers()] == ["cost"]
    # Accepting again is harmless.
    again = wrong_answers.accept_answer(q().id, "amount")
    assert again.ok and again.regraded == 0
    assert Task.objects.get(pk=q().id).accepted_answers.count("amount") == 1
    # The new answer is now accepted for new submissions.
    d = make_team("D")
    assert submissions.submit_answer(d, q().id, "amount").correct


def test_accept_answer_skips_teams_that_already_solved(labs, make_team, running):
    a = make_team("A")
    submissions.submit_answer(a, q().id, "amount")
    submissions.submit_answer(a, q().id, "price")
    assert wrong_answers.accept_answer(q().id, "amount").regraded == 0
    assert Completion.objects.filter(team=a, task=q()).count() == 1


def test_accept_answer_for_number_and_regex(labs, make_team, running):
    a = make_team("A")
    submissions.submit_answer(a, q("q3").id, "403")
    assert wrong_answers.accept_answer(q("q3").id, "403.0").regraded == 1

    regex_task = q("q2")
    regex_task.answer_type = "regex"
    regex_task.accepted_answers = ["check.*"]
    regex_task.save()
    submissions.submit_answer(a, regex_task.id, "pay(1)")
    assert wrong_answers.accept_answer(regex_task.id, "pay(1)").regraded == 1
    regex_task.refresh_from_db()
    assert regex_task.accepted_answers[-1] == r"pay\(1\)"


def test_accept_answer_errors(labs):
    assert wrong_answers.accept_answer(999999, "x").error == "unknown_task"
    assert wrong_answers.accept_answer("abc", "x").error == "unknown_task"
    flag = task("guided-demo", "main", "flag")
    assert wrong_answers.accept_answer(flag.id, "x").error == "bad_request"
    assert wrong_answers.accept_answer(q().id, "  ").error == "bad_request"


def test_regrade_after_end_does_not_change_frozen_board(labs, make_team, running, clock):
    a = make_team("A")
    submissions.submit_answer(a, q().id, "amount")
    event_service.end_event()
    clock.advance(60)
    assert wrong_answers.accept_answer(q().id, "amount").regraded == 1
    assert scoring.team_score(a.id) == 0
    assert scoring.leaderboard().rows[0].score == 0


def test_foreign_flag_attempts(labs, make_team, running):
    a, b = make_team("A"), make_team("B")
    submissions.submit_answer(a, task("guided-demo", "main", "flag").id, flag_of(b.id, "guided-demo"))
    submissions.submit_answer(a, task("guided-demo", "main", "flag").id, "FLAG{wrong}")
    result = wrong_answers.foreign_flag_attempts()
    assert len(result) == 1
    assert (result[0].team_name, result[0].owner_team_name, result[0].lab_slug) == ("A", "B", "guided-demo")
