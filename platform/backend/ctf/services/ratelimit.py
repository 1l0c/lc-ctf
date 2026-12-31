"""Sliding-window rate limits stored in the database (shared by all Gunicorn workers)."""

import math
from dataclasses import dataclass
from datetime import timedelta

from django.utils import timezone

from ctf.models import RateLimitHit


@dataclass(frozen=True)
class Limit:
    """At most ``count`` hits per ``seconds`` for one scope."""

    scope: str
    count: int
    seconds: int


def retry_after(limit: Limit, key: str) -> int:
    """Seconds until another hit is allowed for ``key``; 0 when under the limit."""
    now = timezone.now()
    window_start = now - timedelta(seconds=limit.seconds)
    hits = list(
        RateLimitHit.objects.filter(scope=limit.scope, key=key[:128], created_at__gt=window_start)
        .order_by("-created_at")
        .values_list("created_at", flat=True)[: limit.count]
    )
    if len(hits) < limit.count:
        return 0
    oldest = hits[-1]
    return max(1, math.ceil((oldest + timedelta(seconds=limit.seconds) - now).total_seconds()))


def hit(limit: Limit, key: str) -> None:
    """Record one hit for ``key`` and drop expired hits of the scope."""
    now = timezone.now()
    RateLimitHit.objects.create(scope=limit.scope, key=key[:128], created_at=now)
    RateLimitHit.objects.filter(scope=limit.scope, created_at__lte=now - timedelta(seconds=limit.seconds)).delete()


def last_hit_age(scope: str, key: str) -> float | None:
    """Seconds since the latest hit for ``key`` in ``scope``, or None if there is none."""
    latest = (
        RateLimitHit.objects.filter(scope=scope, key=key[:128])
        .order_by("-created_at")
        .values_list("created_at", flat=True)
        .first()
    )
    if latest is None:
        return None
    return (timezone.now() - latest).total_seconds()


def touch(scope: str, key: str) -> None:
    """Record the time of an action for cooldown checks, keeping one row per key."""
    RateLimitHit.objects.filter(scope=scope, key=key[:128]).delete()
    RateLimitHit.objects.create(scope=scope, key=key[:128], created_at=timezone.now())
