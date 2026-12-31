"""Result objects returned by the service functions.

They map one to one onto the GraphQL payloads (`ok`, `error`, `message` plus extra fields).
Expected failures are returned, never raised.
"""

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class Result:
    """Outcome of an action: maps to ``BasicPayload``."""

    ok: bool
    error: str | None = None
    message: str | None = None

    @classmethod
    def success(cls, message: str | None = None, **extra: Any) -> Any:
        """Build a successful result."""
        return cls(ok=True, message=message, **extra)

    @classmethod
    def failure(cls, error: str, message: str, **extra: Any) -> Any:
        """Build a failed result with a machine code and a user message."""
        return cls(ok=False, error=error, message=message, **extra)
