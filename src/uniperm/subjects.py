"""Parse persisted subject keys and resolve uninfo identities."""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from nonebot.adapters import Bot, Event
from nonebot.utils import escape_tag
from nonebot_plugin_uninfo.adapters import INFO_FETCHER_MAPPING, loaders
from nonebot_plugin_uninfo.model import Session

from .consts import log
from .errors import ErrorCode, UniPermError
from .i18n import Lang


class SubjectKind(StrEnum):
    """Subject categories in the permission chain."""

    SCENE_USER = "scene_user"
    USER = "user"
    SCENE_ROLE = "scene_role"
    ROLE = "role"
    SCENE = "scene"
    SCENE_TYPE = "scene_type"
    SCOPE = "scope"
    DEFAULT = "default"


# Lower numbers denote more specific subjects.
SUBJECT_PRIORITY: Mapping[SubjectKind, int] = {
    SubjectKind.SCENE_USER: 10,
    SubjectKind.USER: 20,
    SubjectKind.SCENE_ROLE: 50,
    SubjectKind.ROLE: 60,
    SubjectKind.SCENE: 70,
    SubjectKind.SCENE_TYPE: 80,
    SubjectKind.SCOPE: 90,
    SubjectKind.DEFAULT: 100,
}

# Four-part user and role keys include a scene ID.
_KEY_SHAPES: Mapping[tuple[str, int], SubjectKind] = {
    ("user", 4): SubjectKind.SCENE_USER,
    ("user", 3): SubjectKind.USER,
    ("role", 4): SubjectKind.SCENE_ROLE,
    ("role", 3): SubjectKind.ROLE,
    ("scene", 3): SubjectKind.SCENE,
    ("scene_type", 3): SubjectKind.SCENE_TYPE,
    ("scope", 2): SubjectKind.SCOPE,
    ("default", 1): SubjectKind.DEFAULT,
}


@dataclass(frozen=True)
class SubjectEntry:
    """A canonical subject key and its category."""

    key: str
    kind: SubjectKind

    @property
    def priority(self) -> int:
        return SUBJECT_PRIORITY[self.kind]

    @classmethod
    def parse(cls, raw: str) -> "SubjectEntry":
        """Validate the key shape and normalize only the scope segment."""
        text = raw.strip()
        parts = text.split(":")
        if not text or any(not part or any(ch.isspace() for ch in part) for part in parts):
            raise UniPermError(ErrorCode.INVALID_SUBJECT, subject=raw)
        kind = _KEY_SHAPES.get((parts[0], len(parts)))
        if kind is None:
            raise UniPermError(ErrorCode.INVALID_SUBJECT, subject=raw)
        if kind is SubjectKind.DEFAULT:
            key = "default"
        else:
            parts[1] = parts[1].lower()
            key = ":".join(parts)
        return cls(key=key, kind=kind)


@dataclass(frozen=True)
class PermContext:
    """Resolved identity for one event. Roles are platform roles, not RBAC assignments."""

    scope: str
    user_id: str | None
    user_name: str | None
    scene_id: str | None
    scene_name: str | None
    scene_type: str | None
    roles: tuple[str, ...]
    subjects: tuple[SubjectEntry, ...]
    session: Session | None = field(default=None, compare=False)


def context_from_session(session: Session) -> PermContext:
    """Normalize the identity once for both display and rule lookup."""
    scope = session.scope.strip().lower()
    user = session.user
    scene = session.scene
    user_id = user.id.strip()
    scene_id = scene.id.strip()
    scene_type = scene.type.name.lower()
    roles = sorted(session.member.roles, key=lambda role: role.level, reverse=True) if session.member else ()
    role_ids = tuple(dict.fromkeys(str(role.id).strip() for role in roles))
    # A delimiter inside an ID could change the meaning of the persisted key.
    if any(not part or ":" in part for part in (scope, user_id, scene_id, *role_ids)):
        raise ValueError("Invalid uninfo identity component")

    keys: list[str] = []
    if not scene.is_private:
        keys.append(f"user:{scope}:{scene_id}:{user_id}")
    keys.append(f"user:{scope}:{user_id}")
    if not scene.is_private:
        keys.extend(f"role:{scope}:{scene_id}:{role}" for role in role_ids)
    keys.extend(f"role:{scope}:{role}" for role in role_ids)
    if not scene.is_private:
        keys.append(f"scene:{scope}:{scene_id}")
    if scene_type != "unknown":
        keys.append(f"scene_type:{scope}:{scene_type}")
    keys.extend((f"scope:{scope}", "default"))
    return PermContext(
        scope=scope,
        user_id=user_id,
        user_name=user.name or user.nick,
        scene_id=scene_id,
        scene_name=scene.name,
        scene_type=scene_type,
        roles=role_ids,
        subjects=tuple(SubjectEntry.parse(key) for key in keys),
        session=session,
    )


async def resolve_context(bot: Bot, event: Event) -> PermContext:
    """Only confirmed unsupported events may inherit anonymous grants."""
    from nonebot_plugin_uninfo.params import get_session

    adapter = bot.adapter.get_name()
    session = await get_session(bot, event)
    if session is not None:
        return context_from_session(session)

    # uninfo returns None both for failed loaders and unsupported events.
    fetcher = INFO_FETCHER_MAPPING.get(adapter)
    if fetcher is None:
        failed = adapter in loaders
    else:
        failed = fetcher.wildcard is not None or isinstance(event, tuple(fetcher.endpoint))
    if failed:
        message = Lang.uniperm.log.identity_failed(adapter=adapter)
        log("ERROR", escape_tag(message))
        raise RuntimeError(message)

    log("DEBUG", escape_tag(Lang.uniperm.log.unsupported(adapter=adapter)))
    return PermContext(
        scope=adapter.lower(),
        user_id=_safe_user_id(event),
        user_name=None,
        scene_id=None,
        scene_name=None,
        scene_type=None,
        roles=(),
        subjects=(SubjectEntry.parse("default"),),
    )


def _safe_user_id(event: Event) -> str | None:
    try:
        return event.get_user_id() or None
    except (ValueError, NotImplementedError):
        return None
