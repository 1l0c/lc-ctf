"""Teams: create with a unique name and a random join code, join by code, delete."""

import re
import secrets
from dataclasses import dataclass

from django.db import IntegrityError, transaction

from ctf.models import Team
from ctf.services.results import Result

NAME_MAX_LENGTH = 40
CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O or 1/I
CODE_LENGTH = 8

_SPACES = re.compile(r"\s+")


@dataclass(frozen=True)
class TeamResult(Result):
    """Outcome of creating or joining a team: maps to ``TeamPayload``."""

    team: Team | None = None


def new_join_code() -> str:
    """Return a random join code such as ``K7QF2MZX``."""
    return "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))


def clean_name(name: str) -> str:
    """Trim and collapse spaces in a team name."""
    return _SPACES.sub(" ", name or "").strip()


def create_team(name: str) -> TeamResult:
    """Create a team. Errors: invalid_name, name_taken."""
    name = clean_name(name)
    if not name or len(name) > NAME_MAX_LENGTH or not name.isprintable():
        return TeamResult.failure("invalid_name", f"Team names have 1 to {NAME_MAX_LENGTH} printable characters.")
    if Team.objects.filter(name__iexact=name).exists():
        return TeamResult.failure("name_taken", "That team name is taken.")
    for _ in range(10):
        try:
            with transaction.atomic():
                team = Team.objects.create(name=name, join_code=new_join_code())
        except IntegrityError:
            if Team.objects.filter(name__iexact=name).exists():
                return TeamResult.failure("name_taken", "That team name is taken.")
            continue  # join code collision: try another one
        return TeamResult.success("Team created.", team=team)
    return TeamResult.failure("server_error", "Could not create the team; try again.")


def normalize_code(code: str) -> str:
    """Upper-case a join code and drop spaces and dashes."""
    return re.sub(r"[\s-]", "", code or "").upper()


def join_team(code: str) -> TeamResult:
    """Find the team for a join code. Errors: invalid_code."""
    code = normalize_code(code)
    team = Team.objects.filter(join_code=code).first() if code else None
    if team is None:
        return TeamResult.failure("invalid_code", "No team has that join code.")
    return TeamResult.success("Joined the team.", team=team)


def get_team(team_id: int | None) -> Team | None:
    """Return a team by id (for example the id stored in the session), or None."""
    if team_id is None:
        return None
    return Team.objects.filter(pk=team_id).first()


def delete_team(team_id: int) -> Result:
    """Delete a team with its completions, attempts and hints. Errors: unknown_team.

    The caller must also stop the team's instances through the spawner.
    """
    deleted, _ = Team.objects.filter(pk=team_id).delete()
    if not deleted:
        return Result.failure("unknown_team", "No such team.")
    return Result.success("Team deleted.")
