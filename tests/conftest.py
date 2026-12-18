"""NoneBot fixtures with isolated databases and a fake uninfo fetcher."""

import itertools
from collections.abc import AsyncGenerator
from typing import Any

import nonebot
import pytest
from nonebot.adapters import Event, Message, MessageSegment
from nonebug import NONEBOT_INIT_KWARGS, NONEBOT_START_LIFESPAN

_counter = itertools.count()

_INIT_KWARGS: dict[str, Any] = {
    "driver": "~none",
    "command_start": {"/"},
    "superusers": {"10001"},
    "alembic_startup_check": False,
}

# Tests import the plugin during collection, before fixtures run.
nonebot.init(**_INIT_KWARGS)
nonebot.require("uniperm")


def pytest_configure(config: pytest.Config) -> None:
    config.stash[NONEBOT_INIT_KWARGS] = _INIT_KWARGS
    config.stash[NONEBOT_START_LIFESPAN] = False


class FakeMessage(Message["FakeSegment"]):
    """Minimal message with real segments for uniseg and TrieRule."""

    @classmethod
    def get_segment_class(cls) -> type["FakeSegment"]:
        return FakeSegment

    @staticmethod
    def _construct(msg: str):
        return [FakeSegment("text", {"text": msg})]


class FakeSegment(MessageSegment["FakeMessage"]):
    @classmethod
    def get_message_class(cls) -> type[FakeMessage]:
        return FakeMessage

    def __str__(self) -> str:
        return str(self.data.get("text", ""))

    def is_text(self) -> bool:
        return self.type == "text"


class FakeEvent(Event):
    """Message event shared by uninfo and Alconna."""

    message: str
    user_id: str = "20002"
    user_name: str = "bob"
    group_id: str = "30003"
    roles: tuple[str, ...] = ()
    unique: int = 0

    def model_post_init(self, __context: Any) -> None:
        # Give each event a distinct cache identity.
        token = f"{self.user_id}-{self.group_id}-{next(_counter)}"
        object.__setattr__(self, "unique", next(_counter))
        self.__uniseg_message_id__ = token

    def get_type(self) -> str:
        return "message"

    def get_event_name(self) -> str:
        return "message"

    def get_event_description(self) -> str:
        return self.message

    def get_user_id(self) -> str:
        return self.user_id

    def get_session_id(self) -> str:
        return f"group_{self.group_id}_{self.user_id}_{self.unique}"

    def get_message(self) -> FakeMessage:
        return FakeMessage(self.message)

    def is_tome(self) -> bool:
        return True


def _install_fake_fetcher() -> None:
    from nonebot_plugin_uninfo.adapters import loaders
    from nonebot_plugin_uninfo.constraint import SupportAdapter, SupportScope
    from nonebot_plugin_uninfo.fetch import InfoFetcher
    from nonebot_plugin_uninfo.loader import BaseLoader
    from nonebot_plugin_uninfo.model import Member, Role, Scene, SceneType, User

    class _Fetcher(InfoFetcher):
        def supply_self(self, bot) -> dict[str, Any]:
            return {
                "self_id": bot.self_id,
                "adapter": SupportAdapter.nonebug,
                "scope": SupportScope.qq_client,
            }

        def extract_user(self, data: dict[str, Any]) -> User:
            return User(id=data["user_id"], name=data.get("name"))

        def extract_scene(self, data: dict[str, Any]) -> Scene:
            return Scene(id=data["scene_id"], type=SceneType.GROUP, name=data.get("scene_name"))

        def extract_member(self, data: dict[str, Any], user: User | None) -> Member | None:
            if user is None:
                return None
            return Member(
                user=user,
                roles=[Role(name, 1, name) for name in data.get("roles", ())],
            )

        async def query_user(self, bot, user_id: str) -> User | None:
            raise NotImplementedError

        async def query_scene(self, bot, scene_type, scene_id, *, parent_scene_id=None):
            raise NotImplementedError

        async def query_member(self, bot, scene_type, parent_scene_id, user_id):
            raise NotImplementedError

        def query_users(self, bot) -> AsyncGenerator[User, None]:
            raise NotImplementedError

        def query_scenes(self, bot, scene_type=None, *, parent_scene_id=None):
            raise NotImplementedError

        def query_members(self, bot, scene_type, parent_scene_id):
            raise NotImplementedError

    fetcher = _Fetcher(SupportAdapter.nonebug)

    @fetcher.supply
    async def _(bot, event: FakeEvent) -> dict[str, Any]:
        return {
            "user_id": event.user_id,
            "name": event.user_name,
            "scene_id": event.group_id,
            "scene_name": "group",
            "roles": list(event.roles),
        }

    @fetcher.supply_wildcard
    async def _(bot, event) -> dict[str, Any]:
        raise NotImplementedError

    class _Loader(BaseLoader):
        def get_adapter(self) -> SupportAdapter:
            return SupportAdapter.nonebug

        def get_fetcher(self) -> InfoFetcher:
            return fetcher

    loaders[SupportAdapter.nonebug.value] = _Loader()


@pytest.fixture(scope="session", autouse=True)
def _orm_ready(tmp_path_factory):
    from nonebot_plugin_orm import _init_orm, plugin_config

    database = tmp_path_factory.mktemp("uniperm") / "test.db"
    plugin_config.sqlalchemy_database_url = f"sqlite+aiosqlite:///{database.as_posix()}"
    _init_orm()
    _install_fake_fetcher()


@pytest.fixture(autouse=True)
async def fresh_db(_orm_ready):
    """Reset the schema and cache between cases."""
    from nonebot_plugin_orm import _engines, _metadatas

    from uniperm.cache import cache

    metadata = _metadatas[""]
    async with _engines[""].begin() as conn:
        await conn.run_sync(metadata.drop_all)
        await conn.run_sync(metadata.create_all)
    cache.invalidate()
    yield
    cache.invalidate()
