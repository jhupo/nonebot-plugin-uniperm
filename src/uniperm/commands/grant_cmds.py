from arclet.alconna import Arparma
from nonebot.adapters import Bot, Event
from nonebot.matcher import Matcher

from ..depends import perm_guard
from ..i18n import t
from ..schemas import Effect
from ..services import uniperm_service
from ..subjects import parse_duration, resolve_perm_context
from .definition import perm_cmd
from .helpers import format_expiry_suffix, resolve_target_subject, run_perm_command


async def exec_rules(arp: Arparma, bot: Bot, event: Event) -> str:
    ctx = await resolve_perm_context(bot, event)
    subject = resolve_target_subject(arp.query("rules.subject"), ctx)
    rules, roles = await uniperm_service.get_subject_summary(subject)
    lines = [
        t("reply.rules_header", subject=subject),
        t("reply.rules_roles", roles=", ".join(roles) if roles else "-"),
    ]
    if not rules:
        lines.append(t("reply.rules_empty"))
    else:
        for rule in rules:
            lines.append(
                t(
                    "reply.rules_item",
                    node=rule.node,
                    effect=rule.effect,
                    exp=format_expiry_suffix(rule.expires_at),
                )
            )
    return "\n".join(lines)


async def exec_grant(arp: Arparma, bot: Bot, event: Event) -> str:
    ctx = await resolve_perm_context(bot, event)
    subject = resolve_target_subject(arp.query("grant.subject"), ctx)
    node = str(arp.query("grant.node"))
    effect: Effect = "deny" if bool(arp.query("grant.deny.value", False)) else "allow"
    expires_at = parse_duration(arp.query("grant.ttl.ttl"))
    rule = await uniperm_service.grant_subject(
        subject,
        node,
        effect=effect,
        expires_at=expires_at,
        granted_by=ctx.user_id or "",
    )
    return t(
        "reply.granted",
        subject=rule.subject_key,
        node=rule.node,
        effect=rule.effect,
        exp=format_expiry_suffix(rule.expires_at),
    )


async def exec_revoke(arp: Arparma, bot: Bot, event: Event) -> str:
    ctx = await resolve_perm_context(bot, event)
    subject = resolve_target_subject(arp.query("revoke.subject"), ctx)
    node = str(arp.query("revoke.node"))
    removed = await uniperm_service.revoke_subject(subject, node)
    key = "reply.revoked" if removed else "reply.not_found_rule"
    return t(key, subject=subject, node=node)


async def exec_assign(arp: Arparma, bot: Bot, event: Event) -> str:
    ctx = await resolve_perm_context(bot, event)
    subject = resolve_target_subject(arp.query("assign.subject"), ctx)
    role = str(arp.query("assign.role"))
    expires_at = parse_duration(arp.query("assign.ttl.ttl"))
    await uniperm_service.assign_role(
        subject,
        role,
        expires_at=expires_at,
        granted_by=ctx.user_id or "",
    )
    return t(
        "reply.assigned",
        subject=subject,
        role=role,
        exp=format_expiry_suffix(expires_at),
    )


async def exec_unassign(arp: Arparma, bot: Bot, event: Event) -> str:
    ctx = await resolve_perm_context(bot, event)
    subject = resolve_target_subject(arp.query("unassign.subject"), ctx)
    role = str(arp.query("unassign.role"))
    removed = await uniperm_service.unassign_role(subject, role)
    key = "reply.unassigned" if removed else "reply.not_assigned"
    return t(key, subject=subject, role=role)


@perm_cmd.assign("rules", parameterless=[perm_guard("uniperm.view")])
async def _on_rules(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    await run_perm_command(matcher, "rules", lambda: exec_rules(arp, bot, event))


@perm_cmd.assign("grant", parameterless=[perm_guard("uniperm.manage")])
async def _on_grant(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    await run_perm_command(matcher, "grant", lambda: exec_grant(arp, bot, event))


@perm_cmd.assign("revoke", parameterless=[perm_guard("uniperm.manage")])
async def _on_revoke(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    await run_perm_command(matcher, "revoke", lambda: exec_revoke(arp, bot, event))


@perm_cmd.assign("assign", parameterless=[perm_guard("uniperm.manage")])
async def _on_assign(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    await run_perm_command(matcher, "assign", lambda: exec_assign(arp, bot, event))


@perm_cmd.assign("unassign", parameterless=[perm_guard("uniperm.manage")])
async def _on_unassign(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    await run_perm_command(matcher, "unassign", lambda: exec_unassign(arp, bot, event))
