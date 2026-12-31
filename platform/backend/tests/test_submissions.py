import pytest

from ctf.models import Attempt, Completion
from ctf.services import event as event_service
from ctf.services import submissions
from tests.helpers import flag_of, task

pytestmark = pytest.mark.django_db


def q1():
    return task("guided-demo", "main", "q1")


def flag_task():
    return task("guided-demo", "main", "flag")


def fix_task():
    return task("guided-demo", "main", "fix1")


# ---- Questions and flags ----


def test_correct_question(labs, team, running):
    result = submissions.submit_answer(team, q1().id, " `Price` ")
    assert result.ok and result.correct
    assert result.points_awarded == 10
    assert result.cooldown_seconds == 0
    assert result.task == q1()
    assert result.task.stage.lab.slug == "guided-demo"
    assert Completion.objects.filter(team=team, task=q1()).exists()


def test_task_id_may_be_a_string(labs, team, running):
    assert submissions.submit_answer(team, str(q1().id), "price").correct


def test_wrong_question_records_attempt(labs, team, running):
    result = submissions.submit_answer(team, q1().id, "  Amount ")
    assert result.ok
    assert result.correct is False
    assert result.points_awarded == 0
    attempt = Attempt.objects.get()
    assert attempt.answer == "  Amount "
    assert attempt.normalized == "amount"
    assert not attempt.correct


def test_already_done(labs, team, running):
    submissions.submit_answer(team, q1().id, "price")
    result = submissions.submit_answer(team, q1().id, "price")
    assert result.error == "already_done"
    assert not result.ok


def test_flag_with_and_without_wrapper(labs, make_team, running):
    a, b = make_team("A"), make_team("B")
    flag = flag_of(a.id, "guided-demo")
    assert submissions.submit_answer(a, flag_task().id, flag).correct
    body = flag_of(b.id, "guided-demo")[5:-1]
    result = submissions.submit_answer(b, flag_task().id, body)
    assert result.correct
    assert result.points_awarded == 50  # fixed, however many teams solved it


def test_flag_of_another_team_is_rejected_and_logged(labs, make_team, running, mocker):
    a, b = make_team("A"), make_team("B")
    warning = mocker.patch.object(submissions.logger, "warning")
    result = submissions.submit_answer(a, flag_task().id, flag_of(b.id, "guided-demo"))
    assert result.ok and result.correct is False
    attempt = Attempt.objects.get()
    assert attempt.flag_owner == b
    warning.assert_called_once()
    assert warning.call_args.args[1:4] == (a.id, a.name, b.id)
    assert not Completion.objects.exists()


def test_flag_of_another_stage_is_wrong(labs, team, running):
    flag = flag_of(team.id, "chained-demo", "idor")
    result = submissions.submit_answer(team, task("chained-demo", "log", "flag").id, flag)
    assert result.correct is False
    assert Attempt.objects.get().flag_owner is None


def test_answer_is_truncated(labs, team, running):
    submissions.submit_answer(team, q1().id, "x" * 5000)
    assert len(Attempt.objects.get().answer) == submissions.MAX_ANSWER_LENGTH


@pytest.mark.parametrize("task_id", [999999, "abc", None, ""])
def test_unknown_task(labs, team, running, task_id):
    assert submissions.submit_answer(team, task_id, "x").error == "unknown_task"


def test_disabled_lab_task_is_unknown(labs, team, running):
    labs["guided-demo"].enabled = False
    labs["guided-demo"].save()
    assert submissions.submit_answer(team, q1().id, "price").error == "unknown_task"


def test_no_team(labs, running):
    assert submissions.submit_answer(None, q1().id, "price").error == "no_team"
    assert submissions.submit_fix(None, fix_task().id, 1).error == "no_team"


def test_event_must_be_running(labs, team, clock):
    assert submissions.submit_answer(team, q1().id, "price").error == "event_not_running"
    event_service.start_event(30)
    event_service.pause_event()
    assert submissions.submit_answer(team, q1().id, "price").error == "event_not_running"
    event_service.resume_event()
    assert submissions.submit_answer(team, q1().id, "price").ok
    event_service.end_event()
    assert submissions.submit_answer(team, task("guided-demo", "main", "q2").id, "checkout").error == (
        "event_not_running"
    )


def test_event_timer_expired(labs, team, running, clock):
    clock.advance(3600)
    assert submissions.submit_answer(team, q1().id, "price").error == "event_not_running"


def test_submit_answer_to_fix_task_is_bad_request(labs, team, running):
    assert submissions.submit_answer(team, fix_task().id, "x").error == "bad_request"


# ---- Rate limit ----


def test_rate_limit_after_five_wrong_answers(labs, team, running, clock):
    # The flag has no attempt limit, so it is the task the rate limit protects.
    right = flag_of(team.id, "guided-demo")
    for i in range(4):
        result = submissions.submit_answer(team, flag_task().id, f"wrong{i}")
        assert result.cooldown_seconds == 0
        clock.advance(1)
    fifth = submissions.submit_answer(team, flag_task().id, "wrong4")
    assert fifth.ok and fifth.correct is False
    assert fifth.cooldown_seconds == 30

    clock.advance(10)
    blocked = submissions.submit_answer(team, flag_task().id, right)
    assert blocked.error == "rate_limited"
    assert blocked.cooldown_seconds == 20
    assert not Completion.objects.exists()
    assert Attempt.objects.count() == 5  # a blocked answer is not recorded

    clock.advance(20)
    assert submissions.submit_answer(team, flag_task().id, right).correct


def test_rate_limit_is_per_task_and_team(labs, make_team, running, clock):
    a, b = make_team("A"), make_team("B")
    for i in range(5):
        submissions.submit_answer(a, flag_task().id, f"wrong{i}")
    assert submissions.submit_answer(a, flag_task().id, flag_of(a.id, "guided-demo")).error == "rate_limited"
    assert submissions.submit_answer(a, task("guided-demo", "main", "q2").id, "checkout").correct
    assert submissions.submit_answer(b, flag_task().id, flag_of(b.id, "guided-demo")).correct


def test_wrong_answers_spread_over_more_than_a_minute_are_not_limited(labs, team, running, clock):
    for i in range(10):
        result = submissions.submit_answer(team, flag_task().id, f"wrong{i}")
        assert result.ok, (i, result)
        assert result.cooldown_seconds == 0
        clock.advance(16)


def test_another_wrong_answer_in_the_window_restarts_cooldown(labs, team, running, clock):
    for i in range(5):
        submissions.submit_answer(team, flag_task().id, f"wrong{i}")
    clock.advance(30)
    result = submissions.submit_answer(team, flag_task().id, "wrong5")
    assert result.cooldown_seconds == 30
    assert submissions.cooldown_seconds(team.id, flag_task().id) == 30


# ---- Three attempts per question ----


def test_question_closes_after_three_wrong_answers(labs, make_team, running, clock):
    a, b = make_team("A"), make_team("B")
    status = submissions.task_status(a, q1())
    assert status.attempts_left == 3 and status.can_attempt
    for i in range(3):
        result = submissions.submit_answer(a, q1().id, f"wrong{i}")
        assert result.ok and result.correct is False
        clock.advance(40)  # well apart: this is not the rate limit
        assert submissions.task_status(a, q1()).attempts_left == 2 - i

    closed = submissions.submit_answer(a, q1().id, "price")
    assert closed.error == "no_attempts_left"
    assert not Completion.objects.filter(team=a).exists()
    assert Attempt.objects.filter(team=a).count() == 3  # the refused answer is not recorded
    status = submissions.task_status(a, q1())
    assert status.attempts_left == 0 and status.can_attempt is False and status.done is False

    # Per team and per question: the other question and the other team are unaffected.
    assert submissions.submit_answer(a, task("guided-demo", "main", "q2").id, "checkout").correct
    assert submissions.submit_answer(b, q1().id, "price").correct


def test_a_correct_answer_within_three_attempts_still_counts(labs, team, running):
    submissions.submit_answer(team, q1().id, "wrong1")
    submissions.submit_answer(team, q1().id, "wrong2")
    assert submissions.submit_answer(team, q1().id, "price").correct
    assert submissions.task_status(team, q1()).done


def test_flag_and_fix_have_no_attempt_counter(labs, team, running):
    assert submissions.task_status(team, flag_task()).attempts_left is None
    assert submissions.task_status(team, fix_task()).attempts_left is None


def test_flag_rate_limit(labs, team, running):
    for i in range(5):
        submissions.submit_answer(team, flag_task().id, f"FLAG{{{i}}}")
    assert submissions.submit_answer(team, flag_task().id, flag_of(team.id, "guided-demo")).error == "rate_limited"


# ---- Fix questions ----


def test_fix_locked_until_flag(labs, team, running):
    option = fix_task().options.get(correct=True)
    result = submissions.submit_fix(team, fix_task().id, option.id)
    assert result.error == "locked"
    assert not Attempt.objects.exists()


def test_fix_correct(labs, team, running):
    submissions.submit_answer(team, flag_task().id, flag_of(team.id, "guided-demo"))
    option = fix_task().options.get(correct=True)
    result = submissions.submit_fix(team, str(fix_task().id), str(option.id))
    assert result.ok and result.correct
    assert result.points_awarded == 20
    assert Completion.objects.filter(team=team, task=fix_task()).exists()
    assert submissions.submit_fix(team, fix_task().id, option.id).error == "already_done"


def test_fix_one_attempt_only(labs, team, running):
    submissions.submit_answer(team, flag_task().id, flag_of(team.id, "guided-demo"))
    wrong = fix_task().options.filter(correct=False).first()
    result = submissions.submit_fix(team, fix_task().id, wrong.id)
    assert result.ok and result.correct is False
    assert result.points_awarded == 0
    correct = fix_task().options.get(correct=True)
    assert submissions.submit_fix(team, fix_task().id, correct.id).error == "no_attempts_left"
    assert not Completion.objects.filter(task=fix_task()).exists()


def test_fix_option_of_other_task_rejected(labs, team, running):
    submissions.submit_answer(team, flag_task().id, flag_of(team.id, "guided-demo"))
    other = task("chained-demo", "log", "fix1").options.first()
    assert submissions.submit_fix(team, fix_task().id, other.id).error == "bad_request"
    assert submissions.submit_fix(team, fix_task().id, "x").error == "bad_request"
    assert submissions.submit_fix(team, q1().id, other.id).error == "bad_request"


def test_fix_requires_running_event(labs, team, running):
    submissions.submit_answer(team, flag_task().id, flag_of(team.id, "guided-demo"))
    event_service.end_event()
    option = fix_task().options.get(correct=True)
    assert submissions.submit_fix(team, fix_task().id, option.id).error == "event_not_running"


def test_fix_options_shuffled_deterministically_per_team(labs, make_team):
    fix = fix_task()
    teams = [make_team(f"T{i}") for i in range(12)]
    orders = [tuple(o.id for o in submissions.fix_options_for_team(fix, t.id)) for t in teams]
    for t, order in zip(teams, orders, strict=True):
        assert tuple(o.id for o in submissions.fix_options_for_team(fix, t.id)) == order
        assert sorted(order) == sorted(o.id for o in fix.options.all())
    assert len(set(orders)) > 1
    assert [o.order for o in submissions.fix_options_for_team(fix, None)] == [0, 1, 2, 3]


# ---- Task status ----


def test_task_statuses(labs, team, running, clock):
    tasks = list(labs["guided-demo"].stages.get().tasks.all())
    status = submissions.task_statuses(team, tasks)
    fix = fix_task()
    assert status[fix.id] == submissions.TaskStatus(done=False, locked=True, can_attempt=True, cooldown_seconds=0)
    assert status[q1().id].can_attempt

    for i in range(3):
        submissions.submit_answer(team, q1().id, f"wrong{i}")
    submissions.submit_answer(team, flag_task().id, flag_of(team.id, "guided-demo"))
    wrong = fix.options.filter(correct=False).first()
    submissions.submit_fix(team, fix.id, wrong.id)

    status = submissions.task_statuses(team, tasks)
    assert status[q1().id].attempts_left == 0
    assert status[q1().id].can_attempt is False
    assert status[flag_task().id].done
    assert status[flag_task().id].can_attempt is False
    assert status[fix.id].locked is False
    assert status[fix.id].can_attempt is False
    assert status[fix.id].chosen_option_id == wrong.id
    assert status[fix.id].answered
    assert status[fix.id].done is False
    assert submissions.task_status(team, fix) == status[fix.id]


def test_task_statuses_without_team(labs):
    tasks = list(labs["guided-demo"].stages.get().tasks.all())
    status = submissions.task_statuses(None, tasks)
    assert status[fix_task().id].locked
    assert not any(s.done or s.can_attempt for s in status.values())
