"""Helpers shared by the tests."""

from ctf.models import Task
from ctf.services import flags


def task(slug: str, stage: str, key: str) -> Task:
    """Return a task by lab slug, stage key and task key (q1, flag, fix1...)."""
    return Task.objects.get(stage__lab__slug=slug, stage__key=stage, key=key)


def flag_of(team_id: int, slug: str, stage: str = "main") -> str:
    """Return a team's flag for a stage."""
    return flags.derive_flag(team_id, slug, stage)
