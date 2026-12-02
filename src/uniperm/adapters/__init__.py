from typing import Any

from nonebot.adapters import Bot, Event

from ..schemas import SubjectEntry
from .dingtalk import resolve_dingtalk_session
from .dingtalk_uniseg import register_dingtalk_uniseg

_ADAPTER_RESOLVERS = {
    "dingtalk": resolve_dingtalk_session,
}


def resolve_adapter_session(bot: Bot, event: Event) -> tuple[Any | None, list[SubjectEntry]]:
    """Resolve an uninfo-compatible Session and extra subjects for adapters without uninfo."""
    adapter_name = bot.adapter.get_name().lower()
    resolver = _ADAPTER_RESOLVERS.get(adapter_name)
    if resolver is None:
        return None, []
    return resolver(bot, event)


__all__ = ["register_dingtalk_uniseg", "resolve_adapter_session", "resolve_dingtalk_session"]
