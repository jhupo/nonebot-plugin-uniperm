"""Build uninfo sessions from the identity fields shared by both DingTalk adapters."""

from collections.abc import AsyncGenerator
from typing import Any

from nonebot.adapters import Bot
from nonebot_plugin_uninfo.constraint import SupportScope
from nonebot_plugin_uninfo.fetch import InfoFetcher
from nonebot_plugin_uninfo.model import BasicInfo, Member, Role, Scene, SceneType, User


class DingTalkFetcher(InfoFetcher):
    """DingTalk callbacks expose sender and conversation data, not member queries."""

    def supply_self(self, bot: Bot) -> BasicInfo:
        return {
            "self_id": str(bot.self_id),
            "adapter": self.adapter,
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
        """Keep platform roles in private conversations as well as groups."""
        if user is None:
            return None
        roles = [Role("ADMINISTRATOR", 10, "admin") if data.get("is_admin") else Role("MEMBER", 1, "member")]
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

    async def query_member(self, bot: Bot, scene_type: SceneType, parent_scene_id: str, user_id: str) -> Member | None:
        raise NotImplementedError

    def query_users(self, bot: Bot) -> AsyncGenerator[User, None]:
        raise NotImplementedError

    def query_scenes(
        self, bot: Bot, scene_type: SceneType | None = None, *, parent_scene_id: str | None = None
    ) -> AsyncGenerator[Scene, None]:
        raise NotImplementedError

    def query_members(self, bot: Bot, scene_type: SceneType, parent_scene_id: str) -> AsyncGenerator[Member, None]:
        raise NotImplementedError
