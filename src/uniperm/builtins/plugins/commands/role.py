"""Manage roles, grants and inheritance."""

from arclet.alconna import Arparma

from uniperm import store
from uniperm.i18n import Lang
from uniperm.utils import Effect, parse_duration

from . import fmt_expiry, manage_guard, perm_cmd, reply


@perm_cmd.assign("role.create", parameterless=[manage_guard])
@reply
async def _role_create(arp: Arparma) -> str:
    info = await store.create_role(
        arp.query("role.create.name"),
        priority=arp.query("role.create.priority.priority") or 0,
        description=arp.query("role.create.desc.desc") or "",
    )
    return Lang.uniperm.reply.role_created(name=info.name, priority=info.priority)


@perm_cmd.assign("role.delete", parameterless=[manage_guard])
@reply
async def _role_delete(arp: Arparma) -> str:
    name = arp.query("role.delete.name").strip().lower()
    await store.delete_role(name)
    return Lang.uniperm.reply.role_deleted(name=name)


@perm_cmd.assign("role.list", parameterless=[manage_guard])
@reply
async def _role_list() -> str:
    roles = await store.list_roles()
    if not roles:
        return Lang.uniperm.reply.roles_empty()
    lines = [Lang.uniperm.reply.roles_header(count=len(roles))]
    for role in roles:
        lines.append(
            Lang.uniperm.reply.roles_item(
                name=role.name,
                priority=role.priority,
                parents=", ".join(role.parents) or "-",
                rules=len(role.permissions),
                desc=role.description,
            )
        )
    return "\n".join(lines)


@perm_cmd.assign("role.grant", parameterless=[manage_guard])
@reply
async def _role_grant(arp: Arparma) -> str:
    role = arp.query("role.grant.name").strip().lower()
    node = arp.query("role.grant.node")
    effect = Effect.DENY if arp.query("role.grant.deny.value") else Effect.ALLOW
    record = await store.grant_role_permission(
        role,
        node,
        effect=effect,
        expires_at=parse_duration(arp.query("role.grant.ttl.ttl")),
    )
    return Lang.uniperm.reply.role_granted(
        role=role,
        node=record.node,
        effect=record.effect.value,
        exp=fmt_expiry(record.expires_at),
    )


@perm_cmd.assign("role.revoke", parameterless=[manage_guard])
@reply
async def _role_revoke(arp: Arparma) -> str:
    role = arp.query("role.revoke.name").strip().lower()
    node = arp.query("role.revoke.node")
    await store.revoke_role_permission(role, node)
    return Lang.uniperm.reply.role_revoked(role=role, node=node)


@perm_cmd.assign("role.inherit", parameterless=[manage_guard])
@reply
async def _role_inherit(arp: Arparma) -> str:
    child = arp.query("role.inherit.child").strip().lower()
    parent = arp.query("role.inherit.parent").strip().lower()
    await store.add_role_inheritance(child, parent)
    return Lang.uniperm.reply.role_inherited(child=child, parent=parent)


@perm_cmd.assign("role.uninherit", parameterless=[manage_guard])
@reply
async def _role_uninherit(arp: Arparma) -> str:
    child = arp.query("role.uninherit.child").strip().lower()
    parent = arp.query("role.uninherit.parent").strip().lower()
    await store.remove_role_inheritance(child, parent)
    return Lang.uniperm.reply.role_uninherited(child=child, parent=parent)
