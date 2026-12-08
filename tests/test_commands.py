"""命令层：真实 matcher + `perm_guard` / `require_perm` + `on_deny`。"""

from datetime import UTC, datetime, timedelta

import pytest
from conftest import FakeEvent
from nonebot import on_message
from nonebot_plugin_alconna import At

from uniperm import (
    Effect,
    NodeSpec,
    declare,
    grant_subject,
    list_rules,
    perm_guard,
    require_perm,
)
from uniperm.commands import MANAGE_NODE, fmt_expiry, perm_cmd, resolve_target_subject
from uniperm.engine import evaluate
from uniperm.errors import ErrorCode, UniPermError
from uniperm.i18n import t
from uniperm.subjects import PermContext, SubjectEntry

# 单元测试用的上下文（scope=qq）
USER = "user:qq:20002"
SCENE = "scene:qq:30003"

# 真实 matcher 走 uninfo 假 fetcher，scope 是 SupportScope.qq_client 的值小写。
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
        subjects=(SubjectEntry.parse(USER), SubjectEntry.parse("default")),
    )


@pytest.fixture
async def as_manager():
    """给当前发言人 `uniperm.manage`，让 `/perm` 子命令能通过守卫。"""
    await grant_subject(QQ_USER, MANAGE_NODE, effect=Effect.ALLOW)


def test_resolve_target_subject_keywords():
    ctx = _ctx()
    assert resolve_target_subject("me", ctx) == USER
    assert resolve_target_subject("ME", ctx) == USER
    assert resolve_target_subject("here", ctx) == SCENE
    assert resolve_target_subject("scope:qq", ctx) == "scope:qq"


def test_resolve_target_subject_at_segment():
    """`@用户` 必须落到 `user:<scope>:<id>`，不能变成字符串。"""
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
    decision = await evaluate([key], "kb.write")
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
            t(
                "reply.granted",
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
            t("reply.granted", subject=QQ_USER, node="kb.write", effect="deny", exp=""),
            bot=bot,
        )

    rules = {rule.node: rule for rule in await list_rules(QQ_USER)}
    assert rules["kb.write"].effect is Effect.DENY


async def test_subcommand_without_manage_is_rejected(app):
    """没有 `uniperm.manage` 时子命令必须被拒，且不产生任何写入。"""
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm grant me kb.write")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(perm_cmd)
        ctx.should_finished(perm_cmd)
        ctx.should_call_send(event, t("error.denied", node=MANAGE_NODE), bot=bot)

    assert await list_rules(QQ_USER) == []


async def test_invalid_subject_reports_i18n_error(app, as_manager):
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm grant @bob kb.write")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(perm_cmd)
        ctx.should_finished(perm_cmd)
        ctx.should_call_send(event, t("error.invalid_subject", subject="@bob"), bot=bot)


async def test_invalid_ttl_reports_i18n_error(app, as_manager):
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm grant me kb.write --ttl 5x")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(perm_cmd)
        ctx.should_finished(perm_cmd)
        ctx.should_call_send(event, t("error.invalid_duration", raw="5x"), bot=bot)


async def test_unknown_role_reports_i18n_error(app, as_manager):
    async with app.test_matcher(perm_cmd) as ctx:
        bot = ctx.create_bot(self_id="10000")
        event = FakeEvent(message="/perm assign me ghost")
        ctx.receive_event(bot, event)
        ctx.should_pass_rule(perm_cmd)
        ctx.should_finished(perm_cmd)
        ctx.should_call_send(event, t("error.role_not_found", role="ghost"), bot=bot)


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
            t(
                "reply.whoami",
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
            t(
                "reply.check_result",
                node="tests.check.node",
                verdict=t("reply.verdict_deny"),
                reason="default",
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
            t(
                "reply.check_result",
                node="tests.check.allow",
                verdict=t("reply.verdict_allow"),
                reason="matched_direct",
                subject=QQ_USER,
                rule="tests.check.allow => allow [direct]",
                chain=" -> ".join(QQ_CHAIN),
            ),
            bot=bot,
        )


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

    # 依赖里 finish 抛出的异常会被 anyio 任务组包成异常组，nonebug 观察不到 finish 动作，
    # 所以这里直接断言处理器没被放行。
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
        event = FakeEvent(message="hello", user_id="10001")  # conftest 的 superusers
        permission = require_perm("tests.superuser.node")
        assert await permission(bot, event) is True
