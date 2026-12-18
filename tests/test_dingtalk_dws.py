"""DWS event parsing, uninfo identity and permission integration."""

import pytest

pytest.importorskip("nonebot.adapters.dingtalk_dws")

from nonebot.adapters.dingtalk_dws import Adapter
from nonebot.adapters.dingtalk_dws.config import Group
from nonebot.adapters.dingtalk_dws.event import parse_event
from nonebot_plugin_uninfo.adapters import loaders
from nonebot_plugin_uninfo.constraint import SupportScope

from uniperm import explain, grant_subject, list_rules
from uniperm.i18n import Lang
from uniperm.subjects import resolve_context


@pytest.fixture
def commands():
    pytest.importorskip("arclet.alconna")
    from nonebot import require

    return require("uniperm.builtins.plugins.commands")


def _event(group_id="group-A", **fields):
    group = Group(group_id=group_id, robot_id="bot", receive="all", token_env="DWS_TEST")
    event = parse_event(
        group,
        {
            "messageId": "message-1",
            "senderId": "sender-1",
            "sender": "Alice",
            "senderType": "user",
            "messageType": "text",
            "text": "/perm grant here kb.read",
            "createTime": 1800000000000,
            **fields,
        },
    )
    assert event is not None
    return event


def _bot(ctx, event, monkeypatch):
    adapter = ctx.create_adapter()
    monkeypatch.setattr(adapter, "get_name", Adapter.get_name)
    return ctx.create_bot(adapter=adapter, self_id=event.self_id)


async def test_dws_group_identity(app, monkeypatch):
    event = _event(senderOpenDingTalkId="open-user", openConvThreadId="topic")
    async with app.test_api() as ctx:
        bot = _bot(ctx, event, monkeypatch)
        context = await resolve_context(bot, event)
    assert loaders[Adapter.get_name()].get_adapter().value == Adapter.get_name()
    assert context.session.adapter.value == "dingtalk_dws"
    assert context.session.scope == SupportScope.ding
    assert context.session.self_id == event.self_id
    assert context.user_name == "Alice"
    assert context.roles == ("MEMBER",)
    assert [entry.key for entry in context.subjects] == [
        "user:ding:group-A:open-user",
        "user:ding:open-user",
        "role:ding:group-A:MEMBER",
        "role:ding:MEMBER",
        "scene:ding:group-A",
        "scene_type:ding:group",
        "scope:ding",
        "default",
    ]


async def test_dws_group_grant_is_isolated(app, commands, monkeypatch):
    await grant_subject("user:ding:sender-1", commands.MANAGE_NODE)
    event = _event()
    async with app.test_matcher(commands.perm_cmd) as ctx:
        bot = _bot(ctx, event, monkeypatch)
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(commands.perm_cmd)
        ctx.should_call_send(
            event,
            Lang.uniperm.reply.granted(subject="scene:ding:group-A", node="kb.read", effect="allow", exp=""),
            bot=bot,
        )
    assert [rule.node for rule in await list_rules("scene:ding:group-A")] == ["kb.read"]
    async with app.test_api() as ctx:
        for group in ("group-A", "group-B"):
            message = _event(group, senderId="other")
            decision = await explain(_bot(ctx, message, monkeypatch), message, "kb.read")
            assert decision.allowed is (group == "group-A")


async def test_dws_non_user_cannot_reuse_member_session(app, monkeypatch):
    await grant_subject("role:ding:MEMBER", "kb.read")
    event = _event()
    async with app.test_api() as ctx:
        bot = _bot(ctx, event, monkeypatch)
        assert (await explain(bot, event, "kb.read")).allowed
        for sender_type in ("robot", "unknown"):
            assert not (await explain(bot, _event(senderType=sender_type), "kb.read")).allowed


async def test_dws_bot_mention_does_not_bypass_guard(app, commands, monkeypatch):
    event = _event(atOpenDingTalkIds=["bot"], text="@bot /perm grant here kb.read")
    async with app.test_matcher(commands.perm_cmd) as ctx:
        bot = _bot(ctx, event, monkeypatch)
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(commands.perm_cmd)
        ctx.should_call_send(event, Lang.uniperm.error.denied(node=commands.MANAGE_NODE), bot=bot)
    assert await list_rules("scene:ding:group-A") == []


@pytest.mark.parametrize("fields", [{"atOpenDingTalkIds": ["other"]}, {"messageType": "markdown"}])
async def test_dws_non_text_is_not_a_grant(app, commands, monkeypatch, fields):
    await grant_subject("user:ding:sender-1", commands.MANAGE_NODE)
    event = _event(**fields)
    async with app.test_matcher(commands.perm_cmd) as ctx:
        bot = _bot(ctx, event, monkeypatch)
        ctx.receive_event(bot, event)
        ctx.should_not_pass_rule(commands.perm_cmd)
    assert await list_rules("scene:ding:group-A") == []


async def test_dws_help(app, commands, monkeypatch):
    event = _event(text="/perm --help")
    async with app.test_matcher(commands.perm_cmd) as ctx:
        bot = _bot(ctx, event, monkeypatch)
        ctx.receive_event(bot, event)
        ctx.should_call_send(event, commands.perm_alc.get_help(), bot=bot)
