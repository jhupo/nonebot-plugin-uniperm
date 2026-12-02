from dataclasses import dataclass

import nonebot
from nonebot import require
from nonebot.adapters import Bot, Event
from nonebot.internal.adapter import Adapter

require("nonebot_plugin_orm")
require("uniperm")

from nonebot_plugin_orm import init_orm

import uniperm


@dataclass
class _FakeSender:
    id: str
    staff_id: str | None = None
    display_name: str | None = None
    identity: str | None = None
    is_admin: bool | None = None


@dataclass
class _FakeConversation:
    id: str
    kind: str
    name: str | None = None


class _DingAdapter(Adapter):
    @classmethod
    def get_name(cls) -> str:
        return "dingtalk"

    def __init__(self) -> None:
        super().__init__(nonebot.get_driver())

    async def _call_api(self, bot: Bot, api: str, **data):
        return None


class _DingBot(Bot):
    def __init__(self) -> None:
        super().__init__(_DingAdapter(), "ding_bot_1")

    async def send(self, event: Event, message, **kwargs):
        return None


class _DingConversationEvent(Event):
    sender: _FakeSender
    conversation: _FakeConversation

    def get_type(self) -> str:
        return "message"

    def get_event_name(self) -> str:
        return f"message.{self.conversation.kind}.text"

    def get_event_description(self) -> str:
        return "dingtalk"

    def get_user_id(self) -> str:
        return self.sender.id

    def get_session_id(self) -> str:
        return f"{self.conversation.kind}_{self.conversation.id}_{self.sender.id}"

    def get_message(self):
        return []

    def is_tome(self) -> bool:
        return True


async def test_dingtalk_group_private_identity_and_rbac() -> None:
    await init_orm()
    bot = _DingBot()

    ev_admin = _DingConversationEvent(
        sender=_FakeSender(
            id="staff_a",
            staff_id="staff_a",
            display_name="Alice",
            identity="internal",
            is_admin=True,
        ),
        conversation=_FakeConversation(id="cid_ops", kind="group", name="Ops Group"),
    )
    ev_ext = _DingConversationEvent(
        sender=_FakeSender(
            id="ext_1",
            display_name="Guest",
            identity="external",
            is_admin=False,
        ),
        conversation=_FakeConversation(id="cid_p", kind="private"),
    )

    ctx_grp = await uniperm.resolve_perm_context(bot, ev_admin)
    assert ctx_grp.scope == "Ding"
    assert ctx_grp.user_id == "staff_a"
    assert ctx_grp.user_name == "Alice"
    assert ctx_grp.scene_id == "cid_ops"
    assert ctx_grp.scene_name == "Ops Group"
    assert ctx_grp.scene_type == "group"
    assert ctx_grp.roles == ["ADMINISTRATOR"]
    assert [e.key for e in ctx_grp.subjects] == [
        "user:Ding:cid_ops:staff_a",
        "user:Ding:staff_a",
        "tag:Ding:internal",
        "role:Ding:cid_ops:ADMINISTRATOR",
        "role:Ding:ADMINISTRATOR",
        "scene:Ding:cid_ops",
        "scene_type:Ding:group",
        "scope:Ding",
        "default",
    ]

    ctx_priv = await uniperm.resolve_perm_context(bot, ev_ext)
    assert ctx_priv.scene_type == "private"
    assert [e.key for e in ctx_priv.subjects] == [
        "user:Ding:ext_1",
        "tag:Ding:external",
        "scene_type:Ding:private",
        "scope:Ding",
        "default",
    ]

    # Grant internal tag read access: Alice allowed, external guest denied.
    await uniperm.grant_subject("tag:Ding:internal", "kb.ding.read")
    assert await uniperm.check_perm(bot, ev_admin, "kb.ding.read") is True
    assert await uniperm.check_perm(bot, ev_ext, "kb.ding.read") is False

    # Group admin role grant works in group context.
    await uniperm.grant_subject("role:Ding:ADMINISTRATOR", "kb.ding.write")
    assert await uniperm.check_perm(bot, ev_admin, "kb.ding.write") is True

    # /perm whoami surfaces full DingTalk identity.
    whoami = await uniperm.dispatch_perm(uniperm.perm_alc.parse("/perm whoami"), bot, ev_admin)
    assert "Alice (staff_a)" in whoami
    assert "Ops Group (cid_ops, group)" in whoami
    assert "tag:Ding:internal" in whoami
