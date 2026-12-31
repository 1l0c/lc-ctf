"""Submitting answers to tasks (QUESTION, FLAG, FIX) and the per-team task state.

Rules (labs.md): the event must be running; wrong answers are limited to 5 per minute per task,
then a 30-second cooldown, with no penalty; a FIX task is locked until the stage's flag is
captured and allows one attempt; FIX options are shuffled deterministically per team.
"""

import hashlib
import logging
import math
import random
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta

from django.db import IntegrityError, transaction
from django.db.models import Count
from django.utils import timezone

from ctf.models import Attempt, Completion, FixOption, Task, Team
from ctf.services import answers, flags, scoring
from ctf.services import event as event_service
from ctf.services.results import Result

logger = logging.getLogger("ctf.submissions")

RATE_LIMIT_COUNT = 5
RATE_LIMIT_WINDOW = timedelta(seconds=60)
COOLDOWN = timedelta(seconds=30)
MAX_ANSWER_LENGTH = 200
# A guiding question accepts this many wrong answers per team, then it is closed (no guessing).
MAX_QUESTION_ATTEMPTS = scoring.MAX_QUESTION_ATTEMPTS


@dataclass(frozen=True)
class AnswerResult(Result):
    """Outcome of a submission: maps to ``AnswerPayload`` (``task.stage.lab`` gives ``lab``)."""

    correct: bool | None = None
    points_awarded: int | None = None
    cooldown_seconds: int | None = None
    task: Task | None = None


@dataclass(frozen=True)
class TaskStatus:
    """A team's state on one task (the per-team fields of the GraphQL ``Task``)."""

    done: bool
    locked: bool
    can_attempt: bool
    cooldown_seconds: int
    # QUESTION and FLAG: the answer the team gave, once the task is done.
    answer: str | None = None
    # QUESTION only: wrong answers the team may still give; None for other kinds.
    attempts_left: int | None = None
    # FIX only: the option the team picked, once it has answered.
    chosen_option_id: int | None = None

    @property
    def answered(self) -> bool:
        """FIX only: the team used its attempt, so ``why``, ``correct`` and ``explanation`` may be shown."""
        return self.chosen_option_id is not None


def find_task(task_id: int | str) -> Task | None:
    """Return a task of an enabled lab by id (accepts a GraphQL ID string), else None."""
    try:
        pk = int(task_id)
    except TypeError, ValueError:
        return None
    return (
        Task.objects.select_related("stage__lab")
        .filter(pk=pk, stage__lab__enabled=True, stage__lab__present=True)
        .first()
    )


def cooldown_seconds(team_id: int, task_id: int, now: datetime | None = None) -> int:
    """Seconds until the team may answer this task again; 0 when not rate-limited.

    After 5 wrong answers within one minute, the team waits 30 seconds after the last one.
    """
    now = now or timezone.now()
    recent = list(
        Attempt.objects.filter(team_id=team_id, task_id=task_id, correct=False, option__isnull=True)
        .order_by("-created_at", "-id")
        .values_list("created_at", flat=True)[:RATE_LIMIT_COUNT]
    )
    return _cooldown_from(recent, now)


def _cooldown_from(recent: list[datetime], now: datetime) -> int:
    """Cooldown from a task's latest wrong-answer times, newest first."""
    recent = recent[:RATE_LIMIT_COUNT]
    if len(recent) < RATE_LIMIT_COUNT or recent[-1] < recent[0] - RATE_LIMIT_WINDOW:
        return 0
    left = (recent[0] + COOLDOWN - now).total_seconds()
    return max(0, math.ceil(left))


def _cooldowns(team_id: int, task_ids: list[int], now: datetime) -> dict[int, int]:
    """``cooldown_seconds`` for many tasks in one query.

    Only attempts newer than COOLDOWN + RATE_LIMIT_WINDOW can produce a cooldown: the newest one
    must be younger than COOLDOWN and the fifth newest within RATE_LIMIT_WINDOW of it.
    """
    recent: dict[int, list[datetime]] = {}
    rows = (
        Attempt.objects.filter(
            team_id=team_id,
            task_id__in=task_ids,
            correct=False,
            option__isnull=True,
            created_at__gte=now - COOLDOWN - RATE_LIMIT_WINDOW,
        )
        .order_by("-created_at", "-id")
        .values_list("task_id", "created_at")
    )
    for task_id, created_at in rows:
        recent.setdefault(task_id, []).append(created_at)
    return {task_id: _cooldown_from(times, now) for task_id, times in recent.items()}


def wrong_answer_counts(team_id: int, task_ids: Iterable[int]) -> dict[int, int]:
    """Return ``{task_id: wrong answers the team gave}`` for the given tasks."""
    rows = (
        Attempt.objects.filter(team_id=team_id, task_id__in=list(task_ids), correct=False, option__isnull=True)
        .values_list("task_id")
        .annotate(n=Count("id"))
        .values_list("task_id", "n")
    )
    return dict(rows)


def flag_captured(team_id: int, stage_id: int) -> bool:
    """True when the team has captured the flag of the stage."""
    return Completion.objects.filter(team_id=team_id, task__stage_id=stage_id, task__kind=Task.Kind.FLAG).exists()


def task_statuses(team: Team | None, tasks: Iterable[Task]) -> dict[int, TaskStatus]:
    """Return ``{task_id: TaskStatus}`` for a team (all locked/undone when ``team`` is None)."""
    tasks = list(tasks)
    if team is None:
        return {
            t.id: TaskStatus(done=False, locked=t.kind == Task.Kind.FIX, can_attempt=False, cooldown_seconds=0)
            for t in tasks
        }
    ids = [t.id for t in tasks]
    given = dict(Completion.objects.filter(team=team, task_id__in=ids).values_list("task_id", "answer"))
    done = set(given)
    captured = set(
        Completion.objects.filter(
            team=team, task__kind=Task.Kind.FLAG, task__stage_id__in={t.stage_id for t in tasks}
        ).values_list("task__stage_id", flat=True)
    )
    chosen = dict(
        Attempt.objects.filter(team=team, task_id__in=ids, option__isnull=False).values_list("task_id", "option_id")
    )
    now = timezone.now()
    waits = _cooldowns(team.id, [t.id for t in tasks if t.kind != Task.Kind.FIX and t.id not in done], now)
    wrong = wrong_answer_counts(team.id, [t.id for t in tasks if t.kind == Task.Kind.QUESTION])
    statuses = {}
    for task in tasks:
        if task.kind == Task.Kind.FIX:
            locked = task.stage_id not in captured
            statuses[task.id] = TaskStatus(
                done=task.id in done,
                locked=locked,
                can_attempt=task.id not in chosen,
                cooldown_seconds=0,
                chosen_option_id=chosen.get(task.id),
            )
        else:
            wait = waits.get(task.id, 0)
            left = None
            if task.kind == Task.Kind.QUESTION:
                left = max(0, MAX_QUESTION_ATTEMPTS - wrong.get(task.id, 0))
            statuses[task.id] = TaskStatus(
                done=task.id in done,
                locked=False,
                can_attempt=task.id not in done and wait == 0 and left != 0,
                cooldown_seconds=wait,
                attempts_left=left,
                answer=given.get(task.id) or None,
            )
    return statuses


def task_status(team: Team | None, task: Task) -> TaskStatus:
    """Return a team's state on one task."""
    return task_statuses(team, [task])[task.id]


def fix_options_for_team(task: Task, team_id: int | None) -> list[FixOption]:
    """Return the options of a FIX task in this team's deterministic shuffled order."""
    # .all() uses a prefetch_related cache when there is one (the GraphQL lab list).
    options = sorted(task.options.all(), key=lambda option: (option.order, option.pk))
    if team_id is None:
        return options
    seed = int.from_bytes(hashlib.sha256(f"fix:{team_id}:{task.pk}".encode()).digest()[:8], "big")
    random.Random(seed).shuffle(options)
    return options


def _precheck(team: Team | None, task_id: int | str) -> tuple[Task | None, AnswerResult | None]:
    if team is None:
        return None, AnswerResult.failure("no_team", "Join a team first.")
    if not event_service.is_running():
        return None, AnswerResult.failure("event_not_running", "The session is not running.")
    task = find_task(task_id)
    if task is None:
        return None, AnswerResult.failure("unknown_task", "This task does not exist.")
    return task, None


def submit_answer(team: Team | None, task_id: int | str, answer: str) -> AnswerResult:
    """Submit an answer to a QUESTION task or a flag to a FLAG task.

    Errors: no_team, event_not_running, unknown_task, bad_request (FIX task), already_done,
    rate_limited, no_attempts_left (a question after MAX_QUESTION_ATTEMPTS wrong answers).
    A wrong answer returns ``ok=True, correct=False``.
    """
    task, error = _precheck(team, task_id)
    if error:
        return error
    if task.kind == Task.Kind.FIX:
        return AnswerResult.failure("bad_request", "Fix questions are answered by choosing an option.", task=task)
    answer = (answer or "")[:MAX_ANSWER_LENGTH]
    with transaction.atomic():
        if Completion.objects.filter(team=team, task=task).exists():
            return AnswerResult.failure("already_done", "Already solved.", task=task)
        if task.kind == Task.Kind.QUESTION:
            used = wrong_answer_counts(team.id, [task.id]).get(task.id, 0)
            if used >= MAX_QUESTION_ATTEMPTS:
                return AnswerResult.failure("no_attempts_left", "No attempts left for this question.", task=task)
        wait = cooldown_seconds(team.id, task.id)
        if wait:
            return AnswerResult.failure(
                "rate_limited", f"Too many wrong answers; wait {wait} seconds.", cooldown_seconds=wait, task=task
            )
        if task.kind == Task.Kind.FLAG:
            correct, owner = _check_flag(team, task, answer)
            normalized = flags.extract_body(answer) or answers.normalize(answer)
        else:
            correct, owner = answers.is_correct(task.answer_type, answer, task.accepted_answers), None
            normalized = answers.canonical(task.answer_type, answer)
        now = timezone.now()
        if not correct:
            Attempt.objects.create(
                team=team,
                task=task,
                answer=answer,
                normalized=normalized[:MAX_ANSWER_LENGTH],
                flag_owner=owner,
                created_at=now,
            )
            wait = cooldown_seconds(team.id, task.id, now)
            return AnswerResult.success(
                "That is not correct.", correct=False, points_awarded=0, cooldown_seconds=wait, task=task
            )
        try:
            with transaction.atomic():
                Completion.objects.create(team=team, task=task, answer=answer.strip(), created_at=now)
        except IntegrityError:
            return AnswerResult.failure("already_done", "Already solved.", task=task)
    points = scoring.awarded_points(team.id, task)
    return AnswerResult.success("Correct!", correct=True, points_awarded=points, cooldown_seconds=0, task=task)


def _check_flag(team: Team, task: Task, answer: str) -> tuple[bool, Team | None]:
    lab = task.stage.lab
    if flags.is_valid_flag(answer, team.id, lab.slug, task.stage.key):
        return True, None
    stage_keys = lab.stages.values_list("key", flat=True)
    others = Team.objects.exclude(pk=team.pk).values_list("id", flat=True)
    found = flags.find_flag_owner(answer, others, lab.slug, stage_keys)
    if found is None:
        return False, None
    owner_id, stage_key = found
    logger.warning(
        "Team %s (%s) submitted the flag of team %s for %s/%s", team.id, team.name, owner_id, lab.slug, stage_key
    )
    return False, Team.objects.filter(pk=owner_id).first()


def submit_fix(team: Team | None, task_id: int | str, option_id: int | str) -> AnswerResult:
    """Answer a FIX task by choosing one option. One attempt, unlocked by the stage's flag.

    Errors: no_team, event_not_running, unknown_task, bad_request (not a FIX task or an option
    of another task), locked, already_done, no_attempts_left.
    """
    task, error = _precheck(team, task_id)
    if error:
        return error
    if task.kind != Task.Kind.FIX:
        return AnswerResult.failure("bad_request", "This task is not a fix question.", task=task)
    try:
        option = task.options.filter(pk=int(option_id)).first()
    except TypeError, ValueError:
        option = None
    if option is None:
        return AnswerResult.failure("bad_request", "This option does not belong to the task.", task=task)
    with transaction.atomic():
        if not flag_captured(team.id, task.stage_id):
            return AnswerResult.failure("locked", "Capture the flag first.", task=task)
        if Completion.objects.filter(team=team, task=task).exists():
            return AnswerResult.failure("already_done", "Already answered.", task=task)
        if Attempt.objects.filter(team=team, task=task, option__isnull=False).exists():
            return AnswerResult.failure("no_attempts_left", "The single attempt has been used.", task=task)
        now = timezone.now()
        try:
            with transaction.atomic():
                Attempt.objects.create(
                    team=team,
                    task=task,
                    option=option,
                    answer=str(option.pk),
                    normalized=str(option.pk),
                    correct=option.correct,
                    created_at=now,
                )
                if option.correct:
                    Completion.objects.create(team=team, task=task, created_at=now)
        except IntegrityError:
            return AnswerResult.failure("no_attempts_left", "The single attempt has been used.", task=task)
    if option.correct:
        return AnswerResult.success(
            "Correct fix!",
            correct=True,
            points_awarded=scoring.awarded_points(team.id, task),
            task=task,
        )
    return AnswerResult.success("That is not the right fix.", correct=False, points_awarded=0, task=task)
