"""Resolve DingTalk DWS group senders without querying DWS or the webhook."""

from typing import Any

from nonebot.adapters import Bot, Event
from nonebot.adapters.dingtalk_dws import GroupMessageEvent
from nonebot_plugin_uninfo.model import Member, User

from .constraint import DINGTALK_DWS_ADAPTER
from .fetcher import DingTalkFetcher


class DwsFetcher(DingTalkFetcher):
    def get_session_id(self, event: Event) -> str:
        # DWS session IDs omit the sender type, which determines membership.
        if isinstance(event, GroupMessageEvent):
            return f"{event.sender_type}:{event.get_session_id()}"
        return super().get_session_id(event)

    def extract_member(self, data: dict[str, Any], user: User | None) -> Member | None:
        if data["sender_type"] != "user":
            return None
        return super().extract_member(data, user)


fetcher = DwsFetcher(DINGTALK_DWS_ADAPTER)


@fetcher.supply
async def _(bot: Bot, event: GroupMessageEvent) -> dict[str, Any]:
    return {
        "user_id": event.user_id,
        "name": event.sender.get("name"),
        "scene_kind": "group",
        "scene_id": event.group_id,
        "sender_type": event.sender_type,
    }
