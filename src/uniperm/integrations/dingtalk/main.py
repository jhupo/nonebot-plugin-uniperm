"""Convert DingTalk conversation events to uninfo sessions."""

from typing import Any

from nonebot.adapters import Bot
from nonebot.adapters.dingtalk.event import CardCallbackEvent, ConversationEvent, MessageEvent

from .constraint import DINGTALK_ADAPTER
from .fetcher import DingTalkFetcher

fetcher = DingTalkFetcher(DINGTALK_ADAPTER)


def _conversation_data(event: ConversationEvent) -> dict[str, Any]:
    sender = event.sender
    user_id = (sender.id or "").strip()
    if not user_id:
        raise NotImplementedError("DingTalk event has no sender ID")
    conversation = event.conversation
    is_group = conversation.kind == "group"
    return {
        "user_id": user_id,
        "name": sender.display_name,
        "nick": sender.display_name,
        "scene_kind": conversation.kind,
        # Only group conversations have a stable scene ID.
        "scene_id": (conversation.id or "").strip() if is_group else user_id,
        "scene_name": conversation.name,
        "is_admin": sender.is_admin,
        "identity": sender.identity,
    }


@fetcher.supply
async def _(bot: Bot, event: MessageEvent | CardCallbackEvent) -> dict[str, Any]:
    return _conversation_data(event)
