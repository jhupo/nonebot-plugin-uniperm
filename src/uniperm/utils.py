"""Shared permission effects and UTC time helpers."""

import re
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from .errors import ErrorCode, UniPermError


class Effect(StrEnum):
    """The effect of a permission rule."""

    ALLOW = "allow"
    DENY = "deny"


def utcnow() -> datetime:
    """Return the current UTC time."""
    return datetime.now(UTC)


def ensure_utc(value: datetime) -> datetime:
    """Interpret naive database timestamps as UTC."""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def is_expired(expires_at: datetime | None, now: datetime) -> bool:
    """An expiry is exclusive; a missing expiry means no time limit."""
    if expires_at is None:
        return False
    return ensure_utc(expires_at) <= ensure_utc(now)


def earliest(*values: datetime | None) -> datetime | None:
    """Find the earliest finite expiry in UTC."""
    known = [ensure_utc(value) for value in values if value is not None]
    return min(known) if known else None


_DURATION_RE = re.compile(r"^(\d+)\s*([smhdw])$", re.IGNORECASE)
_DURATION_UNITS = {
    "s": "seconds",
    "m": "minutes",
    "h": "hours",
    "d": "days",
    "w": "weeks",
}


def parse_duration(raw: str | None) -> datetime | None:
    """Parse a duration such as 30m or 7d into a UTC expiry."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    match = _DURATION_RE.match(cleaned)
    if not match:
        raise UniPermError(ErrorCode.INVALID_DURATION, raw=raw)
    amount = int(match.group(1))
    if amount <= 0:
        raise UniPermError(ErrorCode.INVALID_DURATION, raw=raw)
    return utcnow() + timedelta(**{_DURATION_UNITS[match.group(2).lower()]: amount})
