"""角色维度的命令：role create / delete / list / grant / revoke / inherit / uninherit。"""

from arclet.alconna import Arparma
from nonebot.adapters import Bot, Event
from nonebot.matcher import Matcher

from .. import store
from ..i18n import t
from ..nodes import normalize_node
from ..utils import Effect, parse_duration
from . import fmt_expiry, perm_cmd, require_manage, run


@perm_cmd.handle()
async def _on_role_create(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    if not arp.find("role.create"):
        return
    await require_manage(bot, event, matcher)
    await run(matcher, _role_create(arp))


@perm_cmd.handle()
async def _on_role_delete(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    if not arp.find("role.delete"):
        return
    await require_manage(bot, event, matcher)
    await run(matcher, _role_delete(arp))


@perm_cmd.handle()
async def _on_role_list(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    if not arp.find("role.list"):
        return
    await require_manage(bot, event, matcher)
    await run(matcher, _role_list())


@perm_cmd.handle()
async def _on_role_grant(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    if not arp.find("role.grant"):
        return
    await require_manage(bot, event, matcher)
    await run(matcher, _role_grant(arp))


@perm_cmd.handle()
async def _on_role_revoke(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    if not arp.find("role.revoke"):
        return
    await require_manage(bot, event, matcher)
    await run(matcher, _role_revoke(arp))


@perm_cmd.handle()
async def _on_role_inherit(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    if not arp.find("role.inherit"):
        return
    await require_manage(bot, event, matcher)
    await run(matcher, _role_inherit(arp))


@perm_cmd.handle()
async def _on_role_uninherit(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    if not arp.find("role.uninherit"):
        return
    await require_manage(bot, event, matcher)
    await run(matcher, _role_uninherit(arp))


async def _role_create(arp: Arparma) -> str:
    info = await store.create_role(
        arp.query("role.create.name"),
        priority=arp.query("role.create.priority.priority") or 0,
        description=arp.query("role.create.desc.desc") or "",
    )
    return t("reply.role_created", name=info.name, priority=info.priority)


async def _role_delete(arp: Arparma) -> str:
    name = arp.query("role.delete.name").strip().lower()
    await store.delete_role(name)
    return t("reply.role_deleted", name=name)


async def _role_list() -> str:
    roles = await store.list_roles()
    if not roles:
        return t("reply.roles_empty")
    lines = [t("reply.roles_header", count=len(roles))]
    for role in roles:
        lines.append(
            t(
                "reply.roles_item",
                name=role.name,
                priority=role.priority,
                parents=", ".join(role.parents) or "-",
                rules=len(role.permissions),
                desc=role.description,
            )
        )
    return "\n".join(lines)


async def _role_grant(arp: Arparma) -> str:
    role = arp.query("role.grant.name").strip().lower()
    node = normalize_node(arp.query("role.grant.node"))
    effect = Effect.DENY if arp.query("role.grant.deny.value") else Effect.ALLOW
    record = await store.grant_role_permission(
        role,
        node,
        effect=effect,
        expires_at=parse_duration(arp.query("role.grant.ttl.ttl")),
    )
    return t(
        "reply.role_granted",
        role=role,
        node=record.node,
        effect=record.effect.value,
        exp=fmt_expiry(record.expires_at),
    )


async def _role_revoke(arp: Arparma) -> str:
    role = arp.query("role.revoke.name").strip().lower()
    node = normalize_node(arp.query("role.revoke.node"))
    await store.revoke_role_permission(role, node)
    return t("reply.role_revoked", role=role, node=node)


async def _role_inherit(arp: Arparma) -> str:
    child = arp.query("role.inherit.child").strip().lower()
    parent = arp.query("role.inherit.parent").strip().lower()
    await store.add_role_inheritance(child, parent)
    return t("reply.role_inherited", child=child, parent=parent)


async def _role_uninherit(arp: Arparma) -> str:
    child = arp.query("role.uninherit.child").strip().lower()
    parent = arp.query("role.uninherit.parent").strip().lower()
    await store.remove_role_inheritance(child, parent)
    return t("reply.role_uninherited", child=child, parent=parent)
