"""无状态工具：权限效果枚举、UTC 时间与有效期判定。

`Effect` 放在这里是因为它是全库共享的叶子类型：models / nodes / decision / store /
config 都要用它，而它不能依赖其中任何一个。
"""

import re
from datetime import UTC, datetime, timedelta
from enum import StrEnum

from .errors import ErrorCode, UniPermError


class Effect(StrEnum):
    """一条规则的效果。"""

    ALLOW = "allow"
    DENY = "deny"


def utcnow() -> datetime:
    """当前 UTC 时间（带时区）。"""
    return datetime.now(UTC)


def ensure_utc(value: datetime) -> datetime:
    """把任意 datetime 归一为带 UTC 时区的 datetime。"""
    if value.tzinfo is None:
        return value.replace(tzinfo=UTC)
    return value.astimezone(UTC)


def is_expired(expires_at: datetime | None, now: datetime) -> bool:
    """规则/指派是否已过期。`None` 表示永不过期。

    这是全库唯一的过期判断：装载规则与判定决策共用它。
    """
    if expires_at is None:
        return False
    return ensure_utc(expires_at) <= ensure_utc(now)


def earliest(*values: datetime | None) -> datetime | None:
    """返回若干过期时间中最早的一个，忽略 `None`。"""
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
    """把 `30m` / `24h` / `7d` 之类的人读时长解析成 UTC 过期时间。"""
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
