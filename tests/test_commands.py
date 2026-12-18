"""Matcher, guard and command integration tests."""

from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest
from conftest import FakeEvent
from nonebot import require

pytest.importorskip("arclet.alconna")
require("uniperm.builtins.plugins.commands")

from nonebot_plugin_alconna import At

from uniperm import (
    Effect,
    NodeSpec,
    declare,
    grant_subject,
    list_roles,
    list_rules,
)
from uniperm.builtins.plugins.commands import MANAGE_NODE, fmt_expiry, perm_alc, perm_cmd, resolve_target_subject
from uniperm.engine import evaluate
from uniperm.errors import ErrorCode, UniPermError
from uniperm.i18n import Lang
from uniperm.subjects import PermContext, SubjectEntry

USER = "user:qq:20002"
SCENE = "scene:qq:30003"

# The fake fetcher uses the lowercased QQ client scope.
QQ_USER = "user:qqclient:20002"
QQ_CHAIN = (
    "user:qqclient:30003:20002",
    "user:qqclient:20002",
    "scene:qqclient:30003",
    "scene_type:qqclient:group",
    "scope:qqclient",
    "default",
)


def _ctx() -> PermContext:
    return PermContext(
        scope="qq",
        user_id="20002",
        user_name="bob",
        scene_id="30003",
        scene_name="group",
        scene_type="group",
        roles=(),
        subjects=(SubjectEntry.parse(USER), SubjectEntry.parse(SCENE), SubjectEntry.parse("default")),
    )


@pytest.fixture
async def as_manager():
    """Allow the event sender to manage permissions."""
    await grant_subject(QQ_USER, MANAGE_NODE, effect=Effect.ALLOW)


def test_resolve_target_subject_keywords():
    ctx = _ctx()
    assert resolve_target_subject("me", ctx) == USER
    assert resolve_target_subject("ME", ctx) == USER
    assert resolve_target_subject("here", ctx) == SCENE
    assert resolve_target_subject("scope:qq", ctx) == "scope:qq"


def test_resolve_target_subject_at_segment():
    """Resolve mentions as user subjects rather than plain text."""
    assert resolve_target_subject(At("user", "20002"), _ctx()) == USER


def test_resolve_target_subject_rejects_garbage():
    with pytest.raises(UniPermError) as exc:
        resolve_target_subject("@bob", _ctx())
    assert exc.value.code is ErrorCode.INVALID_SUBJECT


def test_resolve_target_subject_requires_context():
    ctx = PermContext(
        scope="qq",
        user_id=None,
        user_name=None,
        scene_id=None,
        scene_name=None,
        scene_type=None,
        roles=(),
        subjects=(SubjectEntry.parse("default"),),
    )
    with pytest.raises(UniPermError):
        resolve_target_subject("me", ctx)
    with pytest.raises(UniPermError):
        resolve_target_subject("here", ctx)


async def test_at_subject_key_round_trips_through_store():
    key = resolve_target_subject(At("user", "20002"), _ctx())
    await grant_subject(key, "kb.write", effect=Effect.ALLOW)
    decision = await evaluate([SubjectEntry.parse(key)], "kb.write")
    assert decision.allowed is True
    assert decision.matched_subject == USER


async def test_grant_me_via_real_matcher(app, monkeypatch, as_manager):
    fixed = datetime(2026, 1, 1, 12, 0, tzinfo=UTC)
    monkeypatch.setattr("uniperm.utils.utcnow", lambda: fixed)
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm grant me kb.write --ttl 24h")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(perm_cmd)
        ctx.should_finished(perm_cmd)
        ctx.should_call_send(
            event,
            Lang.uniperm.reply.granted(
                subject=QQ_USER,
                node="kb.write",
                effect="allow",
                exp=fmt_expiry(fixed + timedelta(hours=24)),
            ),
            bot=bot,
        )

    rules = {rule.node: rule for rule in await list_rules(QQ_USER)}
    assert "kb.write" in rules
    assert rules["kb.write"].expires_at is not None


async def test_grant_deny_flag(app, as_manager):
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm grant me kb.write --deny")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(perm_cmd)
        ctx.should_finished(perm_cmd)
        ctx.should_call_send(
            event,
            Lang.uniperm.reply.granted(subject=QQ_USER, node="kb.write", effect="deny", exp=""),
            bot=bot,
        )

    rules = {rule.node: rule for rule in await list_rules(QQ_USER)}
    assert rules["kb.write"].effect is Effect.DENY


async def test_subcommand_without_manage_is_rejected(app):
    """A denied command must not write any data."""
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm grant me kb.write")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(perm_cmd)
        ctx.should_finished(perm_cmd)
        ctx.should_call_send(event, Lang.uniperm.error.denied(node=MANAGE_NODE), bot=bot)

    assert await list_rules(QQ_USER) == []


async def test_internal_error_hides_exception_details(app, as_manager, monkeypatch):
    async def fail(*args, **kwargs):
        raise RuntimeError("Database connection failed")

    monkeypatch.setattr("uniperm.store.grant_subject", fail)
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm grant me kb.write")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(perm_cmd)
        ctx.should_finished(perm_cmd)
        ctx.should_call_send(event, Lang.uniperm.error.internal_error(), bot=bot)


async def test_invalid_subject_reports_i18n_error(app, as_manager):
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm grant @bob kb.write")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(perm_cmd)
        ctx.should_finished(perm_cmd)
        ctx.should_call_send(event, Lang.uniperm.error.invalid_subject(subject="@bob"), bot=bot)


async def test_invalid_ttl_reports_i18n_error(app, as_manager):
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm grant me kb.write --ttl 5x")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(perm_cmd)
        ctx.should_finished(perm_cmd)
        ctx.should_call_send(event, Lang.uniperm.error.invalid_duration(raw="5x"), bot=bot)


async def test_unknown_role_reports_i18n_error(app, as_manager):
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm assign me ghost")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(perm_cmd)
        ctx.should_finished(perm_cmd)
        ctx.should_call_send(event, Lang.uniperm.error.role_not_found(role="ghost"), bot=bot)


async def test_whoami_lists_subject_chain(app):
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm whoami", roles=("admin",))
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(perm_cmd)
        ctx.should_finished(perm_cmd)
        chain = (
            "user:qqclient:30003:20002",
            "user:qqclient:20002",
            "role:qqclient:30003:admin",
            "role:qqclient:admin",
            "scene:qqclient:30003",
            "scene_type:qqclient:group",
            "scope:qqclient",
            "default",
        )
        ctx.should_call_send(
            event,
            Lang.uniperm.reply.whoami(
                user="bob",
                scene="group",
                scope="qqclient",
                roles="admin",
                subjects="\n".join(
                    f"  {index}. [{SubjectEntry.parse(key).kind.value}] {key}"
                    for index, key in enumerate(chain, start=1)
                ),
            ),
            bot=bot,
        )


async def test_check_reports_deny_for_non_superuser(app, as_manager):
    declare(NodeSpec("tests.check.node"))
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm check tests.check.node")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(perm_cmd)
        ctx.should_finished(perm_cmd)
        ctx.should_call_send(
            event,
            Lang.uniperm.reply.check_result(
                node="tests.check.node",
                verdict=Lang.uniperm.reply.verdict_deny(),
                reason=Lang.uniperm.reason.default(),
                subject="-",
                rule="-",
                chain=" -> ".join(QQ_CHAIN),
            ),
            bot=bot,
        )


async def test_check_reports_allow_after_grant(app, as_manager):
    declare(NodeSpec("tests.check.allow"))
    await grant_subject(QQ_USER, "tests.check.allow", effect=Effect.ALLOW)
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm check tests.check.allow")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(perm_cmd)
        ctx.should_finished(perm_cmd)
        ctx.should_call_send(
            event,
            Lang.uniperm.reply.check_result(
                node="tests.check.allow",
                verdict=Lang.uniperm.reply.verdict_allow(),
                reason=Lang.uniperm.reason.matched_direct(),
                subject=QQ_USER,
                rule="tests.check.allow => allow [direct]",
                chain=" -> ".join(QQ_CHAIN),
            ),
            bot=bot,
        )


def test_aliases_require_a_matching_subject_even_with_ids():
    ctx = _ctx()
    private = replace(ctx, subjects=(SubjectEntry.parse(USER), SubjectEntry.parse("default")))
    with pytest.raises(UniPermError):
        resolve_target_subject("here", private)
    unsupported = replace(ctx, subjects=(SubjectEntry.parse("default"),))
    with pytest.raises(UniPermError):
        resolve_target_subject("me", unsupported)


async def test_nested_role_command_uses_manage_guard(app):
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm role create editor")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(perm_cmd)
        ctx.should_call_send(event, Lang.uniperm.error.denied(node=MANAGE_NODE), bot=bot)
    assert await list_roles() == []


@pytest.mark.parametrize("suffix", ["", " role"])
async def test_native_help(app, suffix):
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm" + suffix)
        ctx.receive_event(bot, event)
        expected = perm_alc.formatter.format_node(["/perm", "role"]) if suffix else perm_alc.get_help()
        assert expected.startswith("/perm" + suffix)
        assert "--ttl" in expected
        ctx.should_call_send(event, expected, bot=bot)
