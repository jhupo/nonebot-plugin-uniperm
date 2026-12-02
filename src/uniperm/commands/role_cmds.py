from arclet.alconna import Arparma
from nonebot.adapters import Bot, Event
from nonebot.matcher import Matcher

from ..depends import perm_guard
from ..i18n import t
from ..schemas import Effect
from ..services import uniperm_service
from ..subjects import parse_duration, resolve_perm_context
from .definition import perm_cmd
from .helpers import format_expiry_suffix, run_perm_command


async def exec_role_create(arp: Arparma) -> str:
    name = str(arp.query("role.create.name"))
    desc = str(arp.query("role.create.desc.desc") or "")
    priority = int(arp.query("role.create.priority.priority") or 0)
    info = await uniperm_service.create_role(name, description=desc, priority=priority)
    return t("reply.role_created", name=info.name, priority=info.priority)


async def exec_role_delete(arp: Arparma) -> str:
    name = str(arp.query("role.delete.name"))
    await uniperm_service.delete_role(name)
    return t("reply.role_deleted", name=name)


async def exec_role_list() -> str:
    roles = await uniperm_service.list_roles()
    if not roles:
        return t("reply.roles_empty")
    lines = [t("reply.roles_header", count=len(roles))]
    for role in roles:
        lines.append(
            t(
                "reply.roles_item",
                name=role.name,
                priority=role.priority,
                parents=",".join(role.parents) if role.parents else "-",
                rules=len(role.permissions),
                desc=role.description,
            )
        )
    return "\n".join(lines)


async def exec_role_grant(arp: Arparma, bot: Bot, event: Event) -> str:
    ctx = await resolve_perm_context(bot, event)
    role_name = str(arp.query("role.grant.name"))
    node = str(arp.query("role.grant.node"))
    effect: Effect = "deny" if bool(arp.query("role.grant.deny.value", False)) else "allow"
    expires_at = parse_duration(arp.query("role.grant.ttl.ttl"))
    rule = await uniperm_service.grant_role_permission(
        role_name,
        node,
        effect=effect,
        expires_at=expires_at,
        granted_by=ctx.user_id or "",
    )
    return t(
        "reply.role_granted",
        role=role_name,
        node=rule.node,
        effect=rule.effect,
        exp=format_expiry_suffix(rule.expires_at),
    )


async def exec_role_revoke(arp: Arparma) -> str:
    role_name = str(arp.query("role.revoke.name"))
    node = str(arp.query("role.revoke.node"))
    removed = await uniperm_service.revoke_role_permission(role_name, node)
    key = "reply.role_revoked" if removed else "reply.role_rule_missing"
    return t(key, role=role_name, node=node)


async def exec_role_inherit(arp: Arparma) -> str:
    child = str(arp.query("role.inherit.child"))
    parent = str(arp.query("role.inherit.parent"))
    await uniperm_service.add_role_inheritance(child, parent)
    return t("reply.role_inherited", child=child, parent=parent)


async def exec_role_uninherit(arp: Arparma) -> str:
    child = str(arp.query("role.uninherit.child"))
    parent = str(arp.query("role.uninherit.parent"))
    removed = await uniperm_service.remove_role_inheritance(child, parent)
    key = "reply.role_uninherited" if removed else "reply.role_inherit_missing"
    return t(key, child=child, parent=parent)


@perm_cmd.assign("role.create", parameterless=[perm_guard("uniperm.manage")])
async def _on_role_create(arp: Arparma, matcher: Matcher) -> None:
    await run_perm_command(matcher, "role.create", lambda: exec_role_create(arp))


@perm_cmd.assign("role.delete", parameterless=[perm_guard("uniperm.manage")])
async def _on_role_delete(arp: Arparma, matcher: Matcher) -> None:
    await run_perm_command(matcher, "role.delete", lambda: exec_role_delete(arp))


@perm_cmd.assign("role.list", parameterless=[perm_guard("uniperm.view")])
async def _on_role_list(matcher: Matcher) -> None:
    await run_perm_command(matcher, "role.list", exec_role_list)


@perm_cmd.assign("role.grant", parameterless=[perm_guard("uniperm.manage")])
async def _on_role_grant(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    await run_perm_command(matcher, "role.grant", lambda: exec_role_grant(arp, bot, event))


@perm_cmd.assign("role.revoke", parameterless=[perm_guard("uniperm.manage")])
async def _on_role_revoke(arp: Arparma, matcher: Matcher) -> None:
    await run_perm_command(matcher, "role.revoke", lambda: exec_role_revoke(arp))


@perm_cmd.assign("role.inherit", parameterless=[perm_guard("uniperm.manage")])
async def _on_role_inherit(arp: Arparma, matcher: Matcher) -> None:
    await run_perm_command(matcher, "role.inherit", lambda: exec_role_inherit(arp))


@perm_cmd.assign("role.uninherit", parameterless=[perm_guard("uniperm.manage")])
async def _on_role_uninherit(arp: Arparma, matcher: Matcher) -> None:
    await run_perm_command(matcher, "role.uninherit", lambda: exec_role_uninherit(arp))
