"""Plain text input for DingTalk on the permission matcher only."""

from nonebot.adapters import Bot, Event
from nonebot.typing import T_State
from nonebot_plugin_alconna import Extension, UniMessage

from uniperm.integrations.dingtalk.constraint import DINGTALK_ADAPTER, DINGTALK_DWS_ADAPTER


class DingTalkCommandExtension(Extension):
    """Read plain DingTalk commands without installing a global uniseg adapter."""

    id = "uniperm.dingtalk"
    priority = 1

    def validate(self, bot: Bot, event: Event) -> bool:
        return bot.adapter.get_name() in (DINGTALK_ADAPTER.value, DINGTALK_DWS_ADAPTER.value) and super().validate(
            bot, event
        )

    async def message_provider(self, event: Event, state: T_State, bot: Bot, use_origin: bool = False) -> UniMessage:
        message = event.get_message()
        # Never drop mentions or attachments when parsing a permission target.
        if not all(segment.is_text() for segment in message):
            return UniMessage()
        return UniMessage(str(message))
