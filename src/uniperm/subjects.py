"""主体模型：主体键语法、主体链与 `PermContext`。

主体键是 uniperm 落库的唯一标识，因此语法必须严格：写命令时校验，读命令时构造，
两边共用 `SubjectEntry.parse()`，不允许出现「写进去永远匹配不上」的键。
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum

from nonebot import logger
from nonebot.adapters import Bot, Event
from nonebot_plugin_uninfo.model import Session

from .errors import ErrorCode, UniPermError


class SubjectKind(StrEnum):
    """主体类型。"""

    SCENE_USER = "scene_user"
    USER = "user"
    SCENE_ROLE = "scene_role"
    ROLE = "role"
    SCENE = "scene"
    SCENE_TYPE = "scene_type"
    SCOPE = "scope"
    DEFAULT = "default"


# 判定时从最具体到最宽泛遍历；数字越小越具体。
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

# 键前缀 + 段数 -> 主体类型。`user` / `role` 的 4 段形式带场景，3 段不带。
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
    """主体链上的一环。"""

    key: str
    kind: SubjectKind
    priority: int
    label: str

    @classmethod
    def parse(cls, raw: str) -> "SubjectEntry":
        """校验并归一一个主体键。scope 段统一小写。"""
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
        return cls(
            key=key,
            kind=kind,
            priority=SUBJECT_PRIORITY[kind],
            label=key,
        )


def _scope_text(scope: object) -> str:
    """平台作用域文本：兼容 `SupportScope` 枚举与裸字符串，统一小写。"""
    return str(getattr(scope, "value", scope)).strip().lower()


def build_subject_chain(session: Session) -> tuple[SubjectEntry, ...]:
    """把 uninfo 的 `Session` 翻译成一条从最具体到最宽泛的主体链。

    平台身份（群管理员、钉钉内部/外部）统一建模为 `Member.roles`，不另开主体类型。
    """
    if session is None:
        return (SubjectEntry.parse("default"),)

    scope = _scope_text(session.scope)
    user_id = (session.user.id or "").strip() or None
    scene = session.scene
    scene_id = (scene.id or "").strip() or None if scene else None
    is_private = bool(scene and scene.is_private)
    scene_type = scene.type.name.lower() if scene else None

    raw: list[str] = []
    if user_id and scene_id and not is_private:
        raw.append(f"user:{scope}:{scene_id}:{user_id}")
    if user_id:
        raw.append(f"user:{scope}:{user_id}")

    member = session.member
    role_ids: list[str] = []
    if member:
        for role in sorted(member.roles, key=lambda role: role.level, reverse=True):
            role_id = str(role.id).strip()
            if role_id:
                role_ids.append(role_id)
    # 先全部场景内角色、再全部平台角色：保证链按主体优先级单调不降。
    if scene_id and not is_private:
        for role_id in role_ids:
            raw.append(f"role:{scope}:{scene_id}:{role_id}")
    for role_id in role_ids:
        raw.append(f"role:{scope}:{role_id}")

    if scene_id and not is_private:
        raw.append(f"scene:{scope}:{scene_id}")
    if scene_type and scene_type != "unknown":
        raw.append(f"scene_type:{scope}:{scene_type}")
    raw.append(f"scope:{scope}")
    raw.append("default")

    return tuple(SubjectEntry.parse(item) for item in dict.fromkeys(raw))


@dataclass(frozen=True)
class PermContext:
    """一次权限判定的上下文。"""

    scope: str
    user_id: str | None
    user_name: str | None
    scene_id: str | None
    scene_name: str | None
    scene_type: str | None
    roles: tuple[str, ...]
    subjects: tuple[SubjectEntry, ...]
    session: Session | None = field(default=None, compare=False)


async def resolve_context(bot: Bot, event: Event) -> PermContext:
    """解析事件上下文。

    适配器没有 uninfo 支持时（`get_session()` 返回 `None`），不抛异常、不加配置项，
    只 `warn` 一次，主体链退化为 `(default,)`——按全局默认效果判定，最保守。
    """
    from nonebot_plugin_uninfo.params import get_session

    session = None
    try:
        session = await get_session(bot, event)
    except Exception as exc:  # 第三方信息获取失败不应让业务事件处理器崩掉
        logger.warning(f"[uniperm] 获取 uninfo 会话失败，按无会话处理: {exc!r}")

    if session is None:
        logger.warning(
            f"[uniperm] 适配器 {bot.adapter.get_name()!r} 无 uninfo 支持，"
            "主体链退化为 (default,)"
        )
        return PermContext(
            scope=bot.adapter.get_name().lower(),
            user_id=_safe_user_id(event),
            user_name=None,
            scene_id=None,
            scene_name=None,
            scene_type=None,
            roles=(),
            subjects=(SubjectEntry.parse("default"),),
            session=None,
        )

    user = session.user
    scene = session.scene
    member = session.member
    return PermContext(
        scope=_scope_text(session.scope),
        user_id=(user.id or "").strip() or None,
        user_name=user.name or user.nick,
        scene_id=(scene.id or "").strip() or None if scene else None,
        scene_name=scene.name if scene else None,
        scene_type=scene.type.name.lower() if scene else None,
        roles=tuple(str(role.id) for role in member.roles) if member else (),
        subjects=build_subject_chain(session),
        session=session,
    )


def _safe_user_id(event: Event) -> str | None:
    try:
        return event.get_user_id() or None
    except (ValueError, NotImplementedError):
        return None
