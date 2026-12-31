"""Facilitator tools: most common wrong answers, "accept and regrade", foreign flag submissions."""

import re
from dataclasses import dataclass
from datetime import datetime

from django.db import IntegrityError, transaction
from django.db.models import Count, Max
from django.utils import timezone

from ctf.models import Attempt, Completion, Task
from ctf.services import answers
from ctf.services.results import Result


@dataclass(frozen=True)
class WrongAnswer:
    """A wrong answer to a question with the number of teams that gave it (maps to ``WrongAnswer``)."""

    task_id: int
    lab_slug: str
    prompt: str
    answer: str
    count: int


@dataclass(frozen=True)
class AcceptResult(Result):
    """Outcome of accepting an answer: ``regraded`` is the number of teams newly awarded."""

    regraded: int = 0


@dataclass(frozen=True)
class ForeignFlag:
    """A team submitted a valid flag that belongs to another team."""

    team_id: int
    team_name: str
    owner_team_id: int | None
    owner_team_name: str | None
    lab_slug: str
    created_at: datetime
    stage_key: str = ""


def common_wrong_answers(limit: int = 50) -> list[WrongAnswer]:
    """Return the most common wrong answers to guiding questions, most teams first.

    Answers are grouped by their normalised form; answers that are accepted now (after an
    "accept and regrade") are left out.
    """
    limit = max(1, min(limit, 500))
    grouped = (
        Attempt.objects.filter(correct=False, task__kind=Task.Kind.QUESTION)
        .exclude(normalized="")
        .values("task_id", "normalized")
        .annotate(teams=Count("team_id", distinct=True), last=Max("created_at"))
        .order_by("-teams", "-last")
    )
    tasks = {}
    result: list[WrongAnswer] = []
    for row in grouped:
        task = tasks.get(row["task_id"])
        if task is None:
            task = tasks[row["task_id"]] = Task.objects.select_related("stage__lab").get(pk=row["task_id"])
        if answers.is_correct(task.answer_type, row["normalized"], task.accepted_answers):
            continue
        result.append(WrongAnswer(task.id, task.stage.lab.slug, task.prompt, row["normalized"], row["teams"]))
        if len(result) >= limit:
            break
    return result


def accept_answer(task_id: int | str, answer: str) -> AcceptResult:
    """Add ``answer`` to a question's accepted answers and award teams whose earlier attempt matches.

    For a regex question the answer is added as an escaped literal pattern. Completions are
    recorded now, so a frozen scoreboard does not change. Errors: unknown_task, bad_request.
    """
    try:
        task = Task.objects.select_related("stage__lab").get(pk=int(task_id))
    except TypeError, ValueError, Task.DoesNotExist:
        return AcceptResult.failure("unknown_task", "This task does not exist.")
    if task.kind != Task.Kind.QUESTION:
        return AcceptResult.failure("bad_request", "Only guiding questions take extra answers.")
    value = answers.canonical(task.answer_type, answer or "")
    if not value:
        return AcceptResult.failure("bad_request", "The answer is empty.")
    entry = re.escape(value) if task.answer_type == "regex" else value
    with transaction.atomic():
        if not answers.is_correct(task.answer_type, value, task.accepted_answers):
            task.accepted_answers = [*task.accepted_answers, entry]
            task.save(update_fields=["accepted_answers"])
        regraded = _regrade(task)
    return AcceptResult.success(f"Answer accepted; {regraded} team(s) regraded.", regraded=regraded)


def _regrade(task: Task) -> int:
    solved = set(Completion.objects.filter(task=task).values_list("team_id", flat=True))
    now = timezone.now()
    awarded: set[int] = set()
    for attempt in Attempt.objects.filter(task=task, correct=False).exclude(team_id__in=solved):
        if attempt.team_id in awarded:
            continue
        if answers.is_correct(task.answer_type, attempt.answer, task.accepted_answers):
            try:
                with transaction.atomic():
                    Completion.objects.create(team_id=attempt.team_id, task=task, answer=attempt.answer, created_at=now)
            except IntegrityError:
                continue
            awarded.add(attempt.team_id)
    return len(awarded)


def foreign_flag_attempts(limit: int = 100) -> list[ForeignFlag]:
    """Return the latest submissions of another team's valid flag, newest first."""
    attempts = (
        Attempt.objects.filter(task__kind=Task.Kind.FLAG, flag_owner__isnull=False)
        .select_related("team", "flag_owner", "task__stage__lab")
        .order_by("-created_at")[:limit]
    )
    return [
        ForeignFlag(
            team_id=a.team_id,
            team_name=a.team.name,
            owner_team_id=a.flag_owner_id,
            owner_team_name=a.flag_owner.name if a.flag_owner else None,
            lab_slug=a.task.stage.lab.slug,
            created_at=a.created_at,
            stage_key=a.task.stage.key,
        )
        for a in attempts
    ]
