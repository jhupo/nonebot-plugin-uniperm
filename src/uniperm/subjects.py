import inspect
import re
from datetime import datetime, timedelta
from typing import Any

from nonebot.adapters import Bot, Event

from .adapters import resolve_adapter_session
from .exceptions import InvalidDurationError, InvalidSubjectError
from .models import utcnow
from .registry import registry
from .schemas import PermContext, SubjectEntry

_DURATION_RE = re.compile(r"^(\d+)\s*([smhdw])$", re.IGNORECASE)
_DURATION_UNITS: dict[str, str] = {
    "s": "seconds",
    "m": "minutes",
    "h": "hours",
    "d": "days",
    "w": "weeks",
}

_SCENE_TYPE_LABELS: dict[int, str] = {
    0: "private",
    1: "group",
    2: "guild",
    3: "channel",
    4: "channel",
    5: "channel",
}


def parse_duration(raw: str | None) -> datetime | None:
    """Parse human duration like '30m', '24h', '7d' into a UTC expiration timestamp."""
    if raw is None:
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    match = _DURATION_RE.match(cleaned)
    if not match:
        raise InvalidDurationError(raw)
    amount = int(match.group(1))
    if amount <= 0:
        raise InvalidDurationError(raw)
    unit_key = _DURATION_UNITS[match.group(2).lower()]
    return utcnow() + timedelta(**{unit_key: amount})


def normalize_subject_key(raw: str) -> str:
    cleaned = raw.strip()
    if not cleaned or any(ch.isspace() for ch in cleaned):
        raise InvalidSubjectError(raw)
    return cleaned


def _scene_type_name(scene: Any) -> str:
    raw_type = getattr(scene, "type", None)
    if raw_type is None:
        return "unknown"
    val = getattr(raw_type, "value", raw_type)
    if isinstance(val, int):
        return _SCENE_TYPE_LABELS.get(val, "unknown")
    return str(val).lower()


def extract_subjects_from_session(session: Any) -> list[SubjectEntry]:
    """Derive the ordered subject chain (most specific first) from an uninfo Session."""
    if session is None:
        return [SubjectEntry(key="default", kind="default", priority=100, label="default")]

    scope_obj = getattr(session, "scope", None)
    scope = str(getattr(scope_obj, "value", scope_obj) or "unknown")
    user = getattr(session, "user", None)
    scene = getattr(session, "scene", None)
    member = getattr(session, "member", None)

    user_id = str(user.id) if user and getattr(user, "id", None) else ""
    user_label = str(getattr(user, "name", None) or getattr(user, "nick", None) or user_id)
    scene_id = str(scene.id) if scene and getattr(scene, "id", None) else ""
    scene_label = str(getattr(scene, "name", None) or scene_id)
    scene_type = _scene_type_name(scene) if scene is not None else "unknown"
    is_private = bool(scene and getattr(scene, "is_private", False))

    entries: list[SubjectEntry] = []

    if user_id and scene_id and not is_private:
        entries.append(
            SubjectEntry(
                key=f"user:{scope}:{scene_id}:{user_id}",
                kind="scene_user",
                priority=10,
                label=f"{user_label}@{scene_label}",
            )
        )
    if user_id:
        entries.append(
            SubjectEntry(
                key=f"user:{scope}:{user_id}",
                kind="user",
                priority=20,
                label=user_label,
            )
        )

    roles = list(getattr(member, "roles", None) or [])
    roles.sort(key=lambda r: int(getattr(r, "level", 0)), reverse=True)
    for role in roles:
        role_id = str(getattr(role, "id", "") or "").strip()
        if not role_id:
            continue
        role_label = str(getattr(role, "name", None) or role_id)
        if scene_id and not is_private:
            entries.append(
                SubjectEntry(
                    key=f"role:{scope}:{scene_id}:{role_id}",
                    kind="scene_role",
                    priority=50,
                    label=f"{role_label}@{scene_label}",
                )
            )
        entries.append(
            SubjectEntry(
                key=f"role:{scope}:{role_id}",
                kind="role",
                priority=60,
                label=role_label,
            )
        )

    if scene_id and not is_private:
        entries.append(
            SubjectEntry(
                key=f"scene:{scope}:{scene_id}",
                kind="scene",
                priority=70,
                label=scene_label,
            )
        )

    if scene_type != "unknown":
        entries.append(
            SubjectEntry(
                key=f"scene_type:{scope}:{scene_type}",
                kind="scene_type",
                priority=80,
                label=f"{scope}:{scene_type}",
            )
        )

    entries.append(SubjectEntry(key=f"scope:{scope}", kind="scope", priority=90, label=scope))
    entries.append(SubjectEntry(key="default", kind="default", priority=100, label="default"))
    return entries


def extract_fallback_subjects(bot: Bot, event: Event) -> list[SubjectEntry]:
    """Fallback subject resolution when an adapter has no uninfo fetcher registered."""
    scope = bot.adapter.get_name()
    entries: list[SubjectEntry] = []
    try:
        uid = event.get_user_id()
    except Exception:
        uid = ""
    if uid:
        entries.append(SubjectEntry(key=f"user:{scope}:{uid}", kind="user", priority=20, label=uid))
    entries.append(SubjectEntry(key=f"scope:{scope}", kind="scope", priority=90, label=scope))
    entries.append(SubjectEntry(key="default", kind="default", priority=100, label="default"))
    return entries


def _uninfo_supports_adapter(bot: Bot) -> bool:
    from nonebot_plugin_uninfo.adapters import INFO_FETCHER_MAPPING

    return bot.adapter.get_name() in INFO_FETCHER_MAPPING


async def resolve_perm_context(
    bot: Bot,
    event: Event,
    *,
    session: Any = None,
) -> PermContext:
    """Resolve unified user/scene info and ordered subjects for an incoming event."""
    resolved_session = session
    adapter_entries: list[SubjectEntry] = []

    if resolved_session is None and _uninfo_supports_adapter(bot):
        from nonebot_plugin_uninfo.params import get_session

        resolved_session = await get_session(bot, event)

    if resolved_session is None:
        resolved_session, adapter_entries = resolve_adapter_session(bot, event)

    if resolved_session is not None:
        base_entries = extract_subjects_from_session(resolved_session)
    else:
        base_entries = extract_fallback_subjects(bot, event)

    extra_entries: list[SubjectEntry] = list(adapter_entries)
    for provider in registry.providers():
        out = provider(bot, event, resolved_session)
        if inspect.isawaitable(out):
            out = await out
        if out:
            extra_entries.extend(out)

    merged: list[SubjectEntry] = []
    seen_keys: set[str] = set()
    for entry in sorted([*base_entries, *extra_entries], key=lambda e: e.priority):
        if entry.key not in seen_keys:
            seen_keys.add(entry.key)
            merged.append(entry)

    user = getattr(resolved_session, "user", None)
    scene = getattr(resolved_session, "scene", None)
    member = getattr(resolved_session, "member", None)
    scope_obj = getattr(resolved_session, "scope", None)
    scope = str(getattr(scope_obj, "value", scope_obj) or bot.adapter.get_name())

    user_id = str(user.id) if user and getattr(user, "id", None) else None
    if user_id is None:
        try:
            user_id = event.get_user_id()
        except Exception:
            user_id = None

    member_roles = [
        str(getattr(r, "id", ""))
        for r in (getattr(member, "roles", None) or [])
        if getattr(r, "id", None)
    ]

    return PermContext(
        user_id=user_id,
        user_name=str(getattr(user, "name", None) or getattr(user, "nick", None) or "") or None,
        scene_id=str(scene.id) if scene and getattr(scene, "id", None) else None,
        scene_name=str(getattr(scene, "name", None) or "") or None,
        scene_type=_scene_type_name(scene) if scene is not None else None,
        scope=scope,
        roles=member_roles,
        subjects=merged,
        raw_session=resolved_session,
    )
