import nonebot
import pytest
from nonebot import require
from nonebot.adapters import Bot, Event
from nonebot.internal.adapter import Adapter
from nonebot_plugin_alconna import At

require("nonebot_plugin_orm")
require("uniperm")

from nonebot_plugin_orm import init_orm

import uniperm
from uniperm.commands.helpers import resolve_target_subject
from uniperm.exceptions import CyclicInheritanceError
from uniperm.schemas import PermContext, SubjectEntry


class DummyAdapter(Adapter):
    @classmethod
    def get_name(cls) -> str:
        return "dingtalk"

    def __init__(self) -> None:
        super().__init__(nonebot.get_driver())

    async def _call_api(self, bot: Bot, api: str, **data):
        return None


class DummyBot(Bot):
    def __init__(self) -> None:
        super().__init__(DummyAdapter(), "bot1")
        self.sent: list[str] = []

    async def send(self, event: Event, message, **kwargs):
        self.sent.append(str(message))
        return None


class DummyEvent(Event):
    user_id: str = "u1"

    def get_type(self) -> str:
        return "message"

    def get_event_name(self) -> str:
        return "message"

    def get_event_description(self) -> str:
        return "dummy"

    def get_user_id(self) -> str:
        return self.user_id

    def get_session_id(self) -> str:
        return self.user_id

    def get_message(self):
        return []

    def is_tome(self) -> bool:
        return True


async def test_rbac_inheritance_cycle_cache_and_cli_e2e() -> None:
    await init_orm()
    bot = DummyBot()
    ev_admin = DummyEvent(user_id="super1")
    ev_user = DummyEvent(user_id="alice")

    # 1. Register business nodes.
    uniperm.register_node("knowledge.read", description="Search KB", default="deny")
    uniperm.register_node("knowledge.write", description="Edit KB", default="deny")
    uniperm.register_node("knowledge.admin", description="Admin KB", default="deny")

    # 2. Create RBAC roles and inheritance chain via /perm Alconna CLI.
    out_r1 = await uniperm.dispatch_perm(
        uniperm.perm_alc.parse("/perm role create kb_reader --desc Reader --priority 10"),
        bot,
        ev_admin,
    )
    assert "kb_reader" in out_r1

    await uniperm.dispatch_perm(
        uniperm.perm_alc.parse("/perm role create kb_editor --desc Editor --priority 20"),
        bot,
        ev_admin,
    )
    await uniperm.dispatch_perm(
        uniperm.perm_alc.parse("/perm role grant kb_reader knowledge.read"),
        bot,
        ev_admin,
    )
    await uniperm.dispatch_perm(
        uniperm.perm_alc.parse("/perm role grant kb_editor knowledge.write"),
        bot,
        ev_admin,
    )
    await uniperm.dispatch_perm(
        uniperm.perm_alc.parse("/perm role inherit kb_editor kb_reader"),
        bot,
        ev_admin,
    )

    # Cycle detection: kb_reader -> kb_editor must fail cleanly.
    with pytest.raises(CyclicInheritanceError):
        await uniperm.add_role_inheritance("kb_reader", "kb_editor")

    # 3. Assign kb_editor to alice -> inherits knowledge.read AND has knowledge.write.
    await uniperm.dispatch_perm(
        uniperm.perm_alc.parse("/perm assign user:dingtalk:alice kb_editor --ttl 24h"),
        bot,
        ev_admin,
    )
    assert await uniperm.check_perm(bot, ev_user, "knowledge.read") is True
    assert await uniperm.check_perm(bot, ev_user, "knowledge.write") is True
    assert await uniperm.check_perm(bot, ev_user, "knowledge.admin") is False

    # 4. Direct deny on user overrides role allow and invalidates cache immediately.
    ver_before = uniperm.uniperm_service.cache.version
    await uniperm.dispatch_perm(
        uniperm.perm_alc.parse("/perm grant user:dingtalk:alice knowledge.write --deny"),
        bot,
        ev_admin,
    )
    assert uniperm.uniperm_service.cache.version > ver_before
    assert await uniperm.check_perm(bot, ev_user, "knowledge.write") is False

    # 5. require_perm() Permission and perm_guard() parameterless checks.
    perm_write = uniperm.require_perm("knowledge.write")
    assert await perm_write(bot, ev_admin) is True
    bot.sent.clear()
    assert await perm_write(bot, ev_user) is False
    assert bot.sent and "knowledge.write" in bot.sent[-1]

    class _DummyMatcher:
        def __init__(self) -> None:
            self.finished: list[str] = []

        async def finish(self, message: str = "") -> None:
            self.finished.append(message)
            raise RuntimeError("finished")

    guard_dep = uniperm.perm_guard("knowledge.write")
    guard_fn = guard_dep.dependency
    matcher_ok = _DummyMatcher()
    await guard_fn(bot, ev_admin, matcher_ok)
    assert matcher_ok.finished == []
    matcher_denied = _DummyMatcher()
    with pytest.raises(RuntimeError, match="finished"):
        await guard_fn(bot, ev_user, matcher_denied)
    assert matcher_denied.finished and "knowledge.write" in matcher_denied.finished[0]

    # 6. Inspect commands: whoami, nodes, rules, check, role list.
    out_whoami = await uniperm.dispatch_perm(
        uniperm.perm_alc.parse("/perm whoami"), bot, ev_user
    )
    assert "user:dingtalk:alice" in out_whoami

    out_nodes = await uniperm.dispatch_perm(
        uniperm.perm_alc.parse("/perm nodes knowledge"), bot, ev_admin
    )
    assert "knowledge.read" in out_nodes and "knowledge.write" in out_nodes

    out_rules = await uniperm.dispatch_perm(
        uniperm.perm_alc.parse("/perm rules user:dingtalk:alice"), bot, ev_admin
    )
    assert "kb_editor" in out_rules and "knowledge.write => deny" in out_rules

    out_check = await uniperm.dispatch_perm(
        uniperm.perm_alc.parse("/perm check knowledge.read --subject user:dingtalk:alice"),
        bot,
        ev_admin,
    )
    assert "ALLOWED" in out_check and "kb_reader" in out_check

    out_roles = await uniperm.dispatch_perm(
        uniperm.perm_alc.parse("/perm role list"), bot, ev_admin
    )
    assert "kb_editor" in out_roles

    # 7. Target resolution helper supports @At, 'me', and 'here'.
    ctx = PermContext(
        user_id="alice",
        scene_id="grp_1",
        scope="Ding",
        subjects=[SubjectEntry(key="user:Ding:alice", kind="user", priority=20)],
    )
    assert resolve_target_subject(At("user", "bob"), ctx) == "user:Ding:bob"
    assert resolve_target_subject("me", ctx) == "user:Ding:alice"
    assert resolve_target_subject("here", ctx) == "scene:Ding:grp_1"

    # 8. Custom subject provider works live with explain_perm().
    def _corp_tag(_bot, ev, _sess):
        if ev.get_user_id() == "alice":
            return [SubjectEntry(key="tag:dingtalk:internal", kind="tag", priority=40)]
        return []

    uniperm.register_subject_provider(_corp_tag)
    try:
        await uniperm.grant_subject("tag:dingtalk:internal", "knowledge.admin")
        trace = await uniperm.explain_perm(bot, ev_user, "knowledge.admin")
        assert trace.allowed is True
        assert trace.matched_subject == "tag:dingtalk:internal"
    finally:
        uniperm.remove_subject_provider(_corp_tag)

    # 9. Revoke & cleanup.
    await uniperm.dispatch_perm(
        uniperm.perm_alc.parse("/perm revoke user:dingtalk:alice knowledge.write"),
        bot,
        ev_admin,
    )
    assert await uniperm.check_perm(bot, ev_user, "knowledge.write") is True
