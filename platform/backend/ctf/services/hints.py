"""Hints: one per task that has one (a question's own hint; the flag task carries its stage's hint).

Each costs 10 points once; taking it again is free and returns the same hint.
"""

from dataclasses import dataclass

from django.db import IntegrityError, transaction

from ctf.models import Completion, HintTaken, Stage, Task, Team
from ctf.services import event as event_service
from ctf.services.results import Result
from ctf.services.scoring import hint_cost


@dataclass(frozen=True)
class HintResult(Result):
    """Outcome of taking a hint: maps to ``HintPayload``."""

    hint: str | None = None
    # True when this call took the hint (and its cost); False when it was already taken.
    charged: bool = False


def find_stage(lab_slug: str, stage_key: str) -> Stage | None:
    """Return a stage of an enabled lab, else None."""
    return (
        Stage.objects.select_related("lab")
        .filter(lab__slug=lab_slug, key=stage_key, lab__enabled=True, lab__present=True)
        .first()
    )


def hint_taken(team_id: int, stage_id: int) -> bool:
    """True when the team has taken the stage's hint (the hint of its flag task)."""
    return HintTaken.objects.filter(team_id=team_id, stage_id=stage_id, task__kind=Task.Kind.FLAG).exists()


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


def take_task_hint(team: Team | None, task: Task | None) -> HintResult:
    """Take the hint of a task. Idempotent: the cost applies once.

    Errors: no_team, unknown_task, no_hint, already_done (a first take on a finished task),
    event_not_running (for a first take).
    """
    if team is None:
        return HintResult.failure("no_team", "Join a team first.")
    if task is None:
        return HintResult.failure("unknown_task", "This task does not exist.")
    if not task.hint:
        return HintResult.failure("no_hint", "This task has no hint.")
    if HintTaken.objects.filter(team=team, task=task).exists():
        return HintResult.success("Hint already taken.", hint=task.hint)
    if Completion.objects.filter(team=team, task=task).exists():
        # Nothing left to hint at: do not charge for a hint on a task that is already done.
        return HintResult.failure("already_done", "This task is already done.")
    if not event_service.is_running():
        return HintResult.failure("event_not_running", "The session is not running.")
    try:
        with transaction.atomic():
            HintTaken.objects.create(team=team, stage_id=task.stage_id, task=task)
    except IntegrityError:
        return HintResult.success("Hint already taken.", hint=task.hint)
    return HintResult.success(f"Hint taken (-{hint_cost(task.kind)} points).", hint=task.hint, charged=True)


def take_hint(team: Team | None, lab_slug: str, stage_key: str) -> HintResult:
    """Take the hint of a stage, which is the hint of its flag task.

    Errors: no_team, event_not_running (for a first take), unknown_stage.
    """
    if team is None:
        return HintResult.failure("no_team", "Join a team first.")
    stage = find_stage(lab_slug, stage_key)
    flag_task = stage.tasks.filter(kind=Task.Kind.FLAG).first() if stage else None
    if flag_task is None:
        return HintResult.failure("unknown_stage", "This stage does not exist.")
    return take_task_hint(team, flag_task)
