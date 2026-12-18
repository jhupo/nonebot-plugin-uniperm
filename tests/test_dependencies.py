"""Permission and guard tests independent of Alconna."""

import pytest
from conftest import FakeEvent
from nonebot import on_command, on_message

from uniperm import (
    Effect,
    ErrorCode,
    NodeSpec,
    PermContext,
    PermCtx,
    UniPermError,
    declare,
    explain,
    grant_subject,
    perm_guard,
    require_perm,
)

QQ_USER = "user:qqclient:20002"


async def test_perm_guard_denies_and_calls_on_deny(app):
    declare(NodeSpec("tests.guard.node"))
    seen: list[tuple[PermContext, object]] = []
    reached: list[str] = []

    async def on_deny(ctx: PermContext, decision) -> str:
        seen.append((ctx, decision))
        return "denied by uniperm"

    matcher = on_message(priority=1)
    guard_dep = perm_guard("tests.guard.node", on_deny=on_deny)

    @matcher.handle()
    async def _handle(guard=guard_dep):
        reached.append("handler")
        await matcher.finish("allowed")

    async with app.test_matcher(matcher) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="hello")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(matcher)
        ctx.should_call_send(event, "denied by uniperm", bot=bot)

    assert reached == []
    assert len(seen) == 1
    assert seen[0][1].allowed is False
    assert seen[0][0].user_id == "20002"


async def test_perm_guard_allows_when_granted(app):
    declare(NodeSpec("tests.guard.allow"))
    await grant_subject(QQ_USER, "tests.guard.allow", effect=Effect.ALLOW)
    reached: list[str] = []

    matcher = on_message(priority=1)
    guard_dep = perm_guard("tests.guard.allow")

    @matcher.handle()
    async def _handle(guard=guard_dep):
        reached.append("handler")
        await matcher.finish("allowed")

    async with app.test_matcher(matcher) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="hello")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(matcher)
        ctx.should_finished(matcher)
        ctx.should_call_send(event, "allowed", bot=bot)

    assert reached == ["handler"]


async def test_perm_guard_silent_when_on_deny_returns_none(app):
    declare(NodeSpec("tests.guard.silent"))
    reached: list[str] = []

    async def on_deny(ctx, decision) -> None:
        return None

    matcher = on_message(priority=1)
    guard_dep = perm_guard("tests.guard.silent", on_deny=on_deny)

    @matcher.handle()
    async def _handle(guard=guard_dep):
        reached.append("handler")
        await matcher.finish("allowed")

    async with app.test_matcher(matcher) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="hello")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(matcher)

    assert reached == []


async def test_require_perm_returns_permission(app):
    declare(NodeSpec("tests.permission.node"))
    permission = require_perm("tests.permission.node")
    async with app.test_api() as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="hello")
        assert await permission(bot, event) is False

        await grant_subject(QQ_USER, "tests.permission.node", effect=Effect.ALLOW)
        assert await permission(bot, event) is True


async def test_superuser_bypasses(app):
    declare(NodeSpec("tests.superuser.node"))
    async with app.test_api() as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="hello", user_id="10001")
        permission = require_perm("tests.superuser.node")
        assert await permission(bot, event) is True


async def test_identity_failure_does_not_inherit_default_allow(app, monkeypatch):
    async def fail(bot, event):
        raise RuntimeError("Identity unavailable")

    await grant_subject("default", "kb.read")
    monkeypatch.setattr("nonebot_plugin_uninfo.params.get_session", fail)
    async with app.test_api() as ctx:
        bot = ctx.create_bot(self_id="10000")
        with pytest.raises(RuntimeError, match="Identity unavailable"):
            await explain(bot, FakeEvent(message="hello"), "kb.read")


async def test_guard_only_replies_after_command_matches(app):
    seen = []

    async def deny(ctx, decision):
        seen.append(decision.node)
        return "not allowed"

    matcher = on_command("guardtest")

    @matcher.handle(parameterless=[perm_guard(" KB.Read ", on_deny=deny)])
    async def handle():
        pytest.fail("Denied handler ran")

    async with app.test_matcher(matcher) as ctx:
        bot = ctx.create_bot(self_id="10000")
        ctx.receive_event(bot, FakeEvent(message="hello"))
        ctx.should_not_pass_rule(matcher)
        event = FakeEvent(message="/guardtest")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(matcher)
        ctx.should_call_send(event, "not allowed", bot=bot)
    assert seen == ["kb.read"]


async def test_explain_normalizes_and_validates_at_entry(app):
    async with app.test_api() as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="hello")
        decision = await explain(bot, event, " KB.Read ")
        assert decision.node == "kb.read"
        with pytest.raises(UniPermError) as error:
            await explain(bot, event, "kb.*.read")
        assert error.value.code is ErrorCode.INVALID_NODE


async def test_permission_guard_and_handler_resolve_identity_once(app, monkeypatch):
    from unittest.mock import AsyncMock

    from nonebot_plugin_uninfo import params

    lookup = AsyncMock(wraps=params.get_session)
    monkeypatch.setattr(params, "get_session", lookup)
    await grant_subject(QQ_USER, "kb.read")
    matcher = on_message(permission=require_perm("kb.read"))
    seen = []

    @matcher.handle(parameterless=[perm_guard("kb.read")])
    async def handle(ctx: PermCtx):
        seen.append(ctx.user_id)

    async with app.test_matcher(matcher) as ctx:
        bot = ctx.create_bot(self_id="10000")
        ctx.receive_event(bot, FakeEvent(message="test"))
    assert seen == ["20002"]
    lookup.assert_awaited_once()


async def test_superuser_skips_unavailable_identity(app, monkeypatch):
    async def fail(bot, event):
        pytest.fail("Unexpected session lookup")

    monkeypatch.setattr("nonebot_plugin_uninfo.params.get_session", fail)
    async with app.test_api() as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="test", user_id="10001")
        assert await require_perm("kb.write")(bot, event)
        assert (await explain(bot, event, "kb.write")).reason == "superuser"


async def test_failed_registered_loader_never_uses_default(app, monkeypatch):
    from nonebot_plugin_uninfo.adapters import loaders

    def fail():
        raise RuntimeError("broken loader")

    await grant_subject("default", "kb.read")
    async with app.test_api() as ctx:
        adapter = ctx.create_adapter()
        monkeypatch.setattr(adapter, "get_name", lambda: "broken-adapter")
        bot = ctx.create_bot(adapter=adapter, self_id="test")
        from types import SimpleNamespace

        monkeypatch.setitem(loaders, "broken-adapter", SimpleNamespace(get_fetcher=fail))
        with pytest.warns(RuntimeWarning, match="broken loader"), pytest.raises(RuntimeError, match="broken-adapter"):
            await explain(bot, FakeEvent(message="test"), "kb.read")
