from nonebot.adapters import Bot, Event
from nonebot_plugin_uninfo.constraint import SupportScope
from nonebot_plugin_uninfo.model import Member, Role, Scene, SceneType, Session, User

from ..schemas import SubjectEntry


def resolve_dingtalk_session(
    bot: Bot,
    event: Event,
) -> tuple[Session | None, list[SubjectEntry]]:
    """Duck-typed session builder for nonebot-adapter-dingtalk ConversationEvent."""
    sender = getattr(event, "sender", None)
    conversation = getattr(event, "conversation", None)
    if sender is None or conversation is None:
        return None, []

    raw_uid = getattr(sender, "id", None) or getattr(sender, "staff_id", None)
    if not raw_uid:
        try:
            raw_uid = event.get_user_id()
        except Exception:
            raw_uid = None
    if not raw_uid:
        return None, []

    uid = str(raw_uid)
    display_name = str(
        getattr(sender, "display_name", None)
        or getattr(sender, "nick", None)
        or uid
    )
    user = User(id=uid, name=display_name, nick=display_name)

    conv_kind = str(getattr(conversation, "kind", "unknown") or "unknown").lower()
    conv_id = str(getattr(conversation, "id", None) or uid)
    conv_name = getattr(conversation, "name", None)

    if conv_kind == "private":
        scene = Scene(id=uid, type=SceneType.PRIVATE, name=display_name)
    elif conv_kind == "group":
        scene = Scene(id=conv_id, type=SceneType.GROUP, name=conv_name)
    else:
        scene = Scene(id=conv_id, type=SceneType.PRIVATE, name=conv_name)

    is_admin = getattr(sender, "is_admin", None)
    member: Member | None = None
    if conv_kind == "group":
        roles = (
            [Role("ADMINISTRATOR", 10, "admin")]
            if is_admin is True
            else [Role("MEMBER", 1, "member")]
        )
        member = Member(user=user, nick=display_name, roles=roles)

    session = Session(
        self_id=bot.self_id,
        adapter="dingtalk",
        scope=SupportScope.ding,
        scene=scene,
        user=user,
        member=member,
    )

    extra: list[SubjectEntry] = []
    identity = getattr(sender, "identity", None)
    if isinstance(identity, str) and identity.strip():
        tag = identity.strip().lower()
        extra.append(
            SubjectEntry(
                key=f"tag:{SupportScope.ding.value}:{tag}",
                kind="tag",
                priority=40,
                label=tag,
            )
        )
    return session, extra
