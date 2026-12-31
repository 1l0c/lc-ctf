"""Answer checking for guiding questions (labs.md, "Answer checking").

Normalisation: trim, ignore case, collapse spaces, strip surrounding quotes and backticks and a
trailing full stop. Then a per-type rule, compared against a list of accepted answers. No fuzzy
matching.
"""

import re
from collections.abc import Callable, Iterable
from decimal import Decimal, InvalidOperation

ANSWER_TYPES = ("identifier", "number", "path", "regex", "text")

_SPACES = re.compile(r"\s+")
_QUOTES = "\"'`"
_SCHEME_HOST = re.compile(r"^[a-z][a-z0-9+.-]*://[^/?#]*")


def normalize(text: str) -> str:
    """Apply the common normalisation shared by every answer type."""
    value = _SPACES.sub(" ", text).strip().lower()
    previous = None
    while value != previous:
        previous = value
        value = value.strip()
        value = value.removesuffix(".")
        if len(value) >= 1 and (value[0] in _QUOTES or value[-1] in _QUOTES):
            value = value.strip(_QUOTES)
    return value


def _identifier(text: str) -> str:
    value = normalize(text)
    if value.endswith("()"):
        value = value[:-2].rstrip()
    if "." in value:
        value = value.rsplit(".", 1)[1]
    return value.strip()


def _number(text: str) -> str:
    value = normalize(text)
    try:
        number = Decimal(value)
    except InvalidOperation:
        return value
    if not number.is_finite() or abs(number.adjusted()) > 64:
        # Not a plain number (or absurdly large): compare as text, never expand it.
        return value
    # Canonical form so that 200, 200.0 and +200 compare equal.
    return format(number.normalize(), "f") if number != 0 else "0"


def _path(text: str) -> str:
    value = normalize(text)
    value = _SCHEME_HOST.sub("", value)
    if value.startswith("//"):
        # Scheme-relative URL: //host/path
        value = value[2:].split("/", 1)[1] if "/" in value[2:] else ""
    return value.strip("/")


_CANONICAL: dict[str, Callable[[str], str]] = {
    "identifier": _identifier,
    "number": _number,
    "path": _path,
    "regex": normalize,
    "text": normalize,
}


def canonical(answer_type: str, text: str) -> str:
    """Return the canonical form of an answer for the given type (what gets compared).

    Raises ValueError for an unknown answer type.
    """
    try:
        return _CANONICAL[answer_type](text)
    except KeyError:
        raise ValueError(f"Unknown answer type: {answer_type!r}") from None


def is_correct(answer_type: str, submitted: str, accepted: Iterable[str]) -> bool:
    """True when ``submitted`` matches one of the ``accepted`` answers for the answer type.

    For ``regex``, each accepted entry is a pattern that must fully match the normalised
    answer (case-insensitive). An invalid pattern never matches.
    """
    value = canonical(answer_type, submitted)
    if not value:
        return False
    if answer_type == "regex":
        for pattern in accepted:
            try:
                if re.fullmatch(pattern, value, re.IGNORECASE):
                    return True
            except re.error:
                continue
        return False
    return any(value == canonical(answer_type, item) for item in accepted)


def validate_regex(pattern: str) -> str | None:
    """Return an error message when ``pattern`` does not compile, else None."""
    try:
        re.compile(pattern)
    except re.error as exc:
        return str(exc)
    return None


def mask(text: str) -> str:
    """Return ``text`` with every letter and digit replaced by ``*`` (punctuation and spaces kept)."""
    return "".join("*" if char.isalnum() else char for char in text)


def answer_mask(task) -> str | None:
    """Shape of a task's expected answer for the input placeholder, or None when there is none.

    A question shows the shape of its first accepted answer; a regex answer has no single
    shape. The flag always has the same shape. The mask reveals length and punctuation only.
    """
    if task.kind == "flag":
        return "FLAG{" + "*" * 32 + "}"
    if task.kind != "question" or task.answer_type == "regex" or not task.accepted_answers:
        return None
    return mask(str(task.accepted_answers[0]).strip()) or None
