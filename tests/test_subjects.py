"""Subject syntax, chain ordering and unsupported adapters."""

import pytest
from conftest import FakeEvent
from nonebot import get_driver
from nonebot.adapters import Adapter, Bot
from nonebot_plugin_uninfo.constraint import SupportScope
from nonebot_plugin_uninfo.model import Member, Role, Scene, SceneType, Session, User

from uniperm import PermContext, SubjectEntry, SubjectKind
from uniperm.errors import ErrorCode, UniPermError
from uniperm.subjects import SUBJECT_PRIORITY, context_from_session, resolve_context


def _session(
    *,
    user_id: str = "20002",
    scene_id: str = "30003",
    scene_type: SceneType = SceneType.GROUP,
    roles: tuple[str, ...] = (),
    with_member: bool = True,
) -> Session:
    user = User(id=user_id, name="bob")
    scene = Scene(id=scene_id, type=scene_type, name="scene")
    member = Member(user=user, roles=[Role(name, 1, name) for name in roles]) if with_member else None
    return Session(
        self_id="10000",
        adapter="fake",
        scope=SupportScope.qq_client,
        scene=scene,
        user=user,
        member=member,
    )


def test_subject_key_grammar():
    entry = SubjectEntry.parse("user:QQ:20002")
    assert entry.key == "user:qq:20002"
    assert entry.kind is SubjectKind.USER
    assert entry.priority == SUBJECT_PRIORITY[SubjectKind.USER]

    assert SubjectEntry.parse("user:qq:30003:20002").kind is SubjectKind.SCENE_USER
    assert SubjectEntry.parse("role:qq:admin").kind is SubjectKind.ROLE
    assert SubjectEntry.parse("role:qq:30003:admin").kind is SubjectKind.SCENE_ROLE
    assert SubjectEntry.parse("scene:qq:30003").kind is SubjectKind.SCENE
    assert SubjectEntry.parse("scene_type:qq:group").kind is SubjectKind.SCENE_TYPE
    assert SubjectEntry.parse("scope:qq").kind is SubjectKind.SCOPE
    assert SubjectEntry.parse("default").kind is SubjectKind.DEFAULT
    assert SubjectEntry.parse("default").key == "default"


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "   ",
        "user",
        "user:qq",
        "user:qq:1:2:3",
        "user::20002",
        "user: qq:20002",
        "unknown:qq:1",
        "@bob",
        "user:qq:20002 extra",
    ],
)
def test_subject_key_rejects_garbage(bad):
    with pytest.raises(UniPermError) as exc:
        SubjectEntry.parse(bad)
    assert exc.value.code is ErrorCode.INVALID_SUBJECT


def test_scope_is_lowercased_consistently():
    assert SubjectEntry.parse("user:Ding:1").key == SubjectEntry.parse("user:ding:1").key


def test_chain_is_ordered_from_specific_to_broad():
    chain = context_from_session(_session(roles=("admin", "member"))).subjects
    keys = [entry.key for entry in chain]
    assert keys == [
        "user:qqclient:30003:20002",
        "user:qqclient:20002",
        "role:qqclient:30003:admin",
        "role:qqclient:30003:member",
        "role:qqclient:admin",
        "role:qqclient:member",
        "scene:qqclient:30003",
        "scene_type:qqclient:group",
        "scope:qqclient",
        "default",
    ]
    priorities = [entry.priority for entry in chain]
    assert priorities == sorted(priorities)


def test_chain_in_private_scene_has_no_scene_subjects():
    chain = context_from_session(_session(scene_type=SceneType.PRIVATE, roles=("member",))).subjects
    keys = [entry.key for entry in chain]
    assert keys == [
        "user:qqclient:20002",
        "role:qqclient:member",
        "scene_type:qqclient:private",
        "scope:qqclient",
        "default",
    ]


def test_chain_without_member():
    keys = [entry.key for entry in context_from_session(_session(with_member=False)).subjects]
    assert "user:qqclient:30003:20002" in keys
    assert not any(key.startswith("role:") for key in keys)


def test_chain_dedupes_repeated_roles():
    chain = context_from_session(_session(roles=("admin", "admin"))).subjects
    assert [entry.key for entry in chain].count("role:qqclient:admin") == 1


class _UnknownAdapter(Adapter):
    @classmethod
    def get_name(cls) -> str:
        return "unknown-platform"

    async def _call_api(self, bot, api: str, **data):
        raise NotImplementedError


class _UnknownBot(Bot):
    async def send(self, event, message, **kwargs):
        raise NotImplementedError


async def test_resolve_context_degrades_for_unsupported_adapter():
    bot = _UnknownBot(_UnknownAdapter(get_driver()), "10000")
    ctx = await resolve_context(bot, FakeEvent(message="hi"))
    assert isinstance(ctx, PermContext)
    assert [entry.key for entry in ctx.subjects] == ["default"]
    assert ctx.session is None
    assert ctx.scope == "unknown-platform"


async def test_resolve_context_uses_uninfo(app):
    async with app.test_api() as ctx:
        bot = ctx.create_bot(self_id="10000")
        perm_ctx = await resolve_context(bot, FakeEvent(message="hi", roles=("admin",)))
    assert perm_ctx.scope == "qqclient"
    assert perm_ctx.user_id == "20002"
    assert perm_ctx.scene_id == "30003"
    assert perm_ctx.roles == ("admin",)
    assert "user:qqclient:20002" in [entry.key for entry in perm_ctx.subjects]


@pytest.mark.parametrize("user_id", ["", "  ", "group:user"])
def test_invalid_identity_is_not_anonymous(user_id):
    with pytest.raises(ValueError, match="identity"):
        context_from_session(_session(user_id=user_id))
