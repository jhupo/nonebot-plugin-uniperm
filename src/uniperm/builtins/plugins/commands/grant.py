"""Manage direct grants and subject role assignments."""

from arclet.alconna import Arparma

from uniperm import store
from uniperm.dependencies import PermCtx
from uniperm.i18n import Lang
from uniperm.utils import Effect, parse_duration

from . import fmt_expiry, manage_guard, perm_cmd, reply, resolve_target_subject


@perm_cmd.assign("grant", parameterless=[manage_guard])
@reply
async def _grant(arp: Arparma, ctx: PermCtx) -> str:
    subject = resolve_target_subject(arp.query("grant.subject"), ctx)
    node = arp.query("grant.node")
    effect = Effect.DENY if arp.query("grant.deny.value") else Effect.ALLOW
    record = await store.grant_subject(
        subject,
        node,
        effect=effect,
        expires_at=parse_duration(arp.query("grant.ttl.ttl")),
    )
    return Lang.uniperm.reply.granted(
        subject=subject,
        node=record.node,
        effect=record.effect.value,
        exp=fmt_expiry(record.expires_at),
    )


@perm_cmd.assign("revoke", parameterless=[manage_guard])
@reply
async def _revoke(arp: Arparma, ctx: PermCtx) -> str:
    subject = resolve_target_subject(arp.query("revoke.subject"), ctx)
    node = arp.query("revoke.node")
    await store.revoke_subject(subject, node)
    return Lang.uniperm.reply.revoked(subject=subject, node=node)


@perm_cmd.assign("assign", parameterless=[manage_guard])
@reply
async def _assign(arp: Arparma, ctx: PermCtx) -> str:
    subject = resolve_target_subject(arp.query("assign.subject"), ctx)
    expires_at = parse_duration(arp.query("assign.ttl.ttl"))
    role = await store.assign_role(subject, arp.query("assign.role"), expires_at=expires_at)
    return Lang.uniperm.reply.assigned(subject=subject, role=role, exp=fmt_expiry(expires_at))


@perm_cmd.assign("unassign", parameterless=[manage_guard])
@reply
async def _unassign(arp: Arparma, ctx: PermCtx) -> str:
    subject = resolve_target_subject(arp.query("unassign.subject"), ctx)
    role = await store.unassign_role(subject, arp.query("unassign.role"))
    return Lang.uniperm.reply.unassigned(subject=subject, role=role)


@perm_cmd.assign("rules", parameterless=[manage_guard])
@reply
async def _rules(arp: Arparma, ctx: PermCtx) -> str:
    subject = resolve_target_subject(arp.query("rules.subject"), ctx)
    summary = await store.subject_summary(subject)
    lines = [
        Lang.uniperm.reply.rules_header(subject=summary.subject_key),
        Lang.uniperm.reply.rules_roles(roles=", ".join(summary.roles) or "-"),
    ]
    if summary.rules:
        for rule in summary.rules:
            lines.append(
                Lang.uniperm.reply.rules_item(
                    node=rule.node,
                    effect=rule.effect.value,
                    exp=fmt_expiry(rule.expires_at),
                )
            )
    else:
        lines.append(Lang.uniperm.reply.rules_empty())
    return "\n".join(lines)
