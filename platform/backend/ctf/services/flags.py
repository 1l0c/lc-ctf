"""Flag derivation and validation (docs/contracts.md, "Flags").

flag = "FLAG{" + hex(HMAC_SHA256(CTF_FLAG_SECRET, f"{team_id}:{lab_slug}:{stage_key}"))[:32] + "}"
"""

import hashlib
import hmac
import re
from collections.abc import Iterable

from django.conf import settings
from django.core.exceptions import ImproperlyConfigured

_WRAPPED = re.compile(r"^flag\{(?P<body>[^{}]*)\}$", re.IGNORECASE)
_BODY = re.compile(r"^[0-9a-f]{32}$")


def _secret(secret: str | None) -> bytes:
    value = settings.CTF_FLAG_SECRET if secret is None else secret
    if not value:
        raise ImproperlyConfigured("CTF_FLAG_SECRET is not set.")
    return value.encode()


def flag_body(team_id: int, lab_slug: str, stage_key: str, secret: str | None = None) -> str:
    """Return the 32 hex characters inside the flag's braces."""
    message = f"{team_id}:{lab_slug}:{stage_key}".encode()
    return hmac.new(_secret(secret), message, hashlib.sha256).hexdigest()[:32]


def derive_flag(team_id: int, lab_slug: str, stage_key: str, secret: str | None = None) -> str:
    """Return the flag of a team for one stage of a lab, for example ``FLAG{0123...}``."""
    return "FLAG{" + flag_body(team_id, lab_slug, stage_key, secret) + "}"


def lab_flags(team_id: int, lab_slug: str, stage_keys: Iterable[str], secret: str | None = None) -> dict[str, str]:
    """Return ``{stage_key: flag}`` for a lab: the ``flags`` body sent to the spawner."""
    return {key: derive_flag(team_id, lab_slug, key, secret) for key in stage_keys}


def extract_body(submitted: str) -> str | None:
    """Return the lowercase hex body of a submitted flag, with or without ``FLAG{}``.

    Returns None when the text cannot be a flag at all.
    """
    text = submitted.strip()
    match = _WRAPPED.match(text)
    if match:
        text = match.group("body").strip()
    text = text.lower()
    return text if _BODY.match(text) else None


def is_valid_flag(submitted: str, team_id: int, lab_slug: str, stage_key: str, secret: str | None = None) -> bool:
    """True when ``submitted`` is this team's flag for the stage (wrapper optional)."""
    body = extract_body(submitted)
    if body is None:
        return False
    return hmac.compare_digest(body, flag_body(team_id, lab_slug, stage_key, secret))


def find_flag_owner(
    submitted: str,
    team_ids: Iterable[int],
    lab_slug: str,
    stage_keys: Iterable[str],
    secret: str | None = None,
) -> tuple[int, str] | None:
    """Return ``(team_id, stage_key)`` of the team whose flag this is, among the given teams.

    Used to detect a team submitting another team's flag. Returns None if nobody owns it.
    """
    body = extract_body(submitted)
    if body is None:
        return None
    keys = list(stage_keys)
    for team_id in team_ids:
        for key in keys:
            if hmac.compare_digest(body, flag_body(team_id, lab_slug, key, secret)):
                return team_id, key
    return None
