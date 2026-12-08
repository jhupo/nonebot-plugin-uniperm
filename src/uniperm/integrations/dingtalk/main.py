"""钉钉 InfoFetcher：把 `ConversationEvent` 翻译成 uninfo 的 Session。"""

from collections.abc import AsyncGenerator
from typing import Any

from nonebot.adapters import Bot, Event
from nonebot.adapters.dingtalk.event import CardCallbackEvent, ConversationEvent, MessageEvent
from nonebot_plugin_uninfo.constraint import SupportScope
from nonebot_plugin_uninfo.fetch import InfoFetcher
from nonebot_plugin_uninfo.model import BasicInfo, Member, Role, Scene, SceneType, User

from .constraint import DINGTALK_ADAPTER


class DingTalkFetcher(InfoFetcher):
    """钉钉只提供回调里的发送者与会话信息，没有可查询的成员/场景接口。"""

    def supply_self(self, bot: Bot) -> BasicInfo:
        return {
            "self_id": str(bot.self_id),
            "adapter": DINGTALK_ADAPTER,
            "scope": SupportScope.ding,
        }

    def extract_user(self, data: dict[str, Any]) -> User:
        return User(id=data["user_id"], name=data.get("name"), nick=data.get("nick"))

    def extract_scene(self, data: dict[str, Any]) -> Scene:
        is_group = data.get("scene_kind") == "group"
        return Scene(
            id=data["scene_id"],
            type=SceneType.GROUP if is_group else SceneType.PRIVATE,
            name=data.get("scene_name"),
        )

    def extract_member(self, data: dict[str, Any], user: User | None) -> Member | None:
        """平台身份统一落到 `Member.roles`。

        私聊也返回 `Member`——钉钉的「内部/外部」「管理员」在单聊里同样有意义，
        不应因为没有群而丢掉。
        """
        if user is None:
            return None
        roles = [
            Role("ADMINISTRATOR", 10, "admin")
            if data.get("is_admin")
            else Role("MEMBER", 1, "member")
        ]
        identity = data.get("identity")
        if identity == "internal":
            roles.append(Role("INTERNAL", 5, "internal"))
        elif identity == "external":
            roles.append(Role("EXTERNAL", 0, "external"))
        return Member(user=user, nick=data.get("nick"), roles=roles)

    async def query_user(self, bot: Bot, user_id: str) -> User | None:
        raise NotImplementedError

    async def query_scene(
        self,
        bot: Bot,
        scene_type: SceneType,
        scene_id: str,
        *,
        parent_scene_id: str | None = None,
    ) -> Scene | None:
        raise NotImplementedError

    async def query_member(
        self, bot: Bot, scene_type: SceneType, parent_scene_id: str, user_id: str
    ) -> Member | None:
        raise NotImplementedError

    def query_users(self, bot: Bot) -> AsyncGenerator[User, None]:
        raise NotImplementedError

    def query_scenes(
        self, bot: Bot, scene_type: SceneType | None = None, *, parent_scene_id: str | None = None
    ) -> AsyncGenerator[Scene, None]:
        raise NotImplementedError

    def query_members(
        self, bot: Bot, scene_type: SceneType, parent_scene_id: str
    ) -> AsyncGenerator[Member, None]:
        raise NotImplementedError


fetcher = DingTalkFetcher(DINGTALK_ADAPTER)


def _conversation_data(event: ConversationEvent) -> dict[str, Any]:
    sender = event.sender
    user_id = (sender.id or "").strip()
    if not user_id:
        raise NotImplementedError("钉钉事件没有发送者 ID")
    conversation = event.conversation
    is_group = conversation.kind == "group"
    return {
        "user_id": user_id,
        "name": sender.display_name,
        "nick": sender.display_name,
        "scene_kind": conversation.kind,
        # 只有群会话才有稳定的会话 ID；私聊/未知一律退化到用户 ID，
        # 避免造出永远匹配不上的群主体。
        "scene_id": (conversation.id or "").strip() if is_group else user_id,
        "scene_name": conversation.name,
        "is_admin": sender.is_admin,
        "identity": sender.identity,
    }


@fetcher.supply
async def _(bot: Bot, event: MessageEvent | CardCallbackEvent) -> dict[str, Any]:
    return _conversation_data(event)


@fetcher.supply_wildcard
async def _(bot: Bot, event: Event) -> dict[str, Any]:
    raise NotImplementedError
