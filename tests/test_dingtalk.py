"""DingTalk uninfo integration."""

from types import SimpleNamespace

import pytest

# Skip this module unless the optional DingTalk adapter is installed.
pytest.importorskip("nonebot.adapters.dingtalk")

from nonebot_plugin_uninfo.adapters import loaders  # noqa: E402
from nonebot_plugin_uninfo.constraint import SupportScope  # noqa: E402
from nonebot_plugin_uninfo.model import SceneType  # noqa: E402

from uniperm.integrations.dingtalk import Loader  # noqa: E402
from uniperm.integrations.dingtalk.constraint import DINGTALK_ADAPTER  # noqa: E402
from uniperm.integrations.dingtalk.main import _conversation_data, fetcher  # noqa: E402


def _event(*, sender_id="20002", kind="group", conversation_id="30003", **sender):
    sender_ns = SimpleNamespace(
        id=sender_id,
        display_name=sender.get("display_name"),
        is_admin=sender.get("is_admin"),
        identity=sender.get("identity"),
    )
    conversation = SimpleNamespace(kind=kind, id=conversation_id, name="ding group")
    return SimpleNamespace(sender=sender_ns, conversation=conversation)


def test_loader_is_registered_for_dingtalk():
    assert "dingtalk" in loaders
    assert isinstance(loaders["dingtalk"], Loader)


def test_adapter_value_matches_adapter_name():
    assert DINGTALK_ADAPTER.value == "dingtalk"
    assert loaders["dingtalk"].get_adapter().value == "dingtalk"
    assert loaders["dingtalk"].get_fetcher() is fetcher


def test_supply_self_uses_ding_scope():
    info = fetcher.supply_self(SimpleNamespace(self_id="10000"))
    assert info == {
        "self_id": "10000",
        "adapter": DINGTALK_ADAPTER,
        "scope": SupportScope.ding,
    }


def test_group_conversation():
    data = _conversation_data(_event(display_name="bob", is_admin=True, identity="internal"))
    user = fetcher.extract_user(data)
    scene = fetcher.extract_scene(data)
    member = fetcher.extract_member(data, user)

    assert user.id == "20002"
    assert user.name == "bob"
    assert scene.id == "30003"
    assert scene.type is SceneType.GROUP
    assert [role.id for role in member.roles] == ["ADMINISTRATOR", "INTERNAL"]


def test_private_conversation_falls_back_to_user_id():
    data = _conversation_data(_event(kind="private", conversation_id="", display_name="bob"))
    scene = fetcher.extract_scene(data)
    assert scene.id == "20002"
    assert scene.type is SceneType.PRIVATE


def test_unknown_conversation_kind_is_treated_as_private():
    data = _conversation_data(_event(kind="unknown", conversation_id="30003"))
    scene = fetcher.extract_scene(data)
    assert scene.id == "20002"
    assert scene.type is SceneType.PRIVATE


def test_external_non_admin_member():
    data = _conversation_data(_event(is_admin=False, identity="external"))
    member = fetcher.extract_member(data, fetcher.extract_user(data))
    assert [role.id for role in member.roles] == ["MEMBER", "EXTERNAL"]


def test_card_callback_sender_without_extras():
    """Card callbacks may contain only a sender ID."""
    data = _conversation_data(_event())
    assert data["name"] is None
    assert data["is_admin"] is None
    assert data["identity"] is None
    member = fetcher.extract_member(data, fetcher.extract_user(data))
    assert [role.id for role in member.roles] == ["MEMBER"]


def test_missing_sender_id_is_unsupported():
    with pytest.raises(NotImplementedError):
        _conversation_data(_event(sender_id=""))


def test_extract_member_without_user():
    assert fetcher.extract_member({}, None) is None


@pytest.mark.parametrize(
    "call",
    [
        lambda: fetcher.query_users(None),
        lambda: fetcher.query_scenes(None),
        lambda: fetcher.query_members(None, SceneType.GROUP, "30003"),
    ],
)
def test_query_generators_are_unsupported(call):
    with pytest.raises(NotImplementedError):
        call()


@pytest.mark.parametrize(
    "call",
    [
        lambda: fetcher.query_user(None, "1"),
        lambda: fetcher.query_scene(None, SceneType.GROUP, "1"),
        lambda: fetcher.query_member(None, SceneType.GROUP, "1", "2"),
    ],
)
async def test_query_coroutines_are_unsupported(call):
    with pytest.raises(NotImplementedError):
        await call()


async def test_dingtalk_group_command(app, monkeypatch):
    pytest.importorskip("arclet.alconna")
    from nonebot import require
    from nonebot.adapters.dingtalk.event import GroupMessageEvent
    from nonebot.adapters.dingtalk.message import Message

    from uniperm.i18n import Lang

    commands = require("uniperm.builtins.plugins.commands")
    event = GroupMessageEvent(
        self_id="bot",
        sender={"id": "user-1"},
        conversation={"kind": "group", "id": "group-A"},
        msg_id="msg-1",
        msgtype="text",
        message=Message("/perm grant here kb.read"),
        mentioned=True,
        session_webhook=None,
        expires_at=None,
    )
    async with app.test_matcher(commands.perm_cmd) as ctx:
        adapter = ctx.create_adapter()
        monkeypatch.setattr(adapter, "get_name", lambda: "dingtalk")
        bot = ctx.create_bot(adapter=adapter, self_id=event.self_id)
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(commands.perm_cmd)
        ctx.should_call_send(event, Lang.uniperm.error.denied(node=commands.MANAGE_NODE), bot=bot)
