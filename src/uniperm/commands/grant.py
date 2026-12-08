"""主体维度的授权命令：grant / revoke / assign / unassign / rules。"""

from arclet.alconna import Arparma
from nonebot.adapters import Bot, Event
from nonebot.matcher import Matcher

from .. import store
from ..dependencies import PermCtx
from ..i18n import t
from ..nodes import normalize_node
from ..subjects import PermContext
from ..utils import Effect, parse_duration
from . import fmt_expiry, perm_cmd, require_manage, resolve_target_subject, run


@perm_cmd.handle()
async def _on_grant(arp: Arparma, ctx: PermCtx, bot: Bot, event: Event, matcher: Matcher) -> None:
    if not arp.find("grant"):
        return
    await require_manage(bot, event, matcher)
    await run(matcher, _grant(arp, ctx))


@perm_cmd.handle()
async def _on_revoke(arp: Arparma, ctx: PermCtx, bot: Bot, event: Event, matcher: Matcher) -> None:
    if not arp.find("revoke"):
        return
    await require_manage(bot, event, matcher)
    await run(matcher, _revoke(arp, ctx))


@perm_cmd.handle()
async def _on_assign(arp: Arparma, ctx: PermCtx, bot: Bot, event: Event, matcher: Matcher) -> None:
    if not arp.find("assign"):
        return
    await require_manage(bot, event, matcher)
    await run(matcher, _assign(arp, ctx))


@perm_cmd.handle()
async def _on_unassign(
    arp: Arparma, ctx: PermCtx, bot: Bot, event: Event, matcher: Matcher
) -> None:
    if not arp.find("unassign"):
        return
    await require_manage(bot, event, matcher)
    await run(matcher, _unassign(arp, ctx))


@perm_cmd.handle()
async def _on_rules(arp: Arparma, ctx: PermCtx, bot: Bot, event: Event, matcher: Matcher) -> None:
    if not arp.find("rules"):
        return
    await require_manage(bot, event, matcher)
    await run(matcher, _rules(arp, ctx))


async def _grant(arp: Arparma, ctx: PermContext) -> str:
    subject = resolve_target_subject(arp.query("grant.subject"), ctx)
    node = normalize_node(arp.query("grant.node"))
    effect = Effect.DENY if arp.query("grant.deny.value") else Effect.ALLOW
    record = await store.grant_subject(
        subject,
        node,
        effect=effect,
        expires_at=parse_duration(arp.query("grant.ttl.ttl")),
    )
    return t(
        "reply.granted",
        subject=subject,
        node=record.node,
        effect=record.effect.value,
        exp=fmt_expiry(record.expires_at),
    )


async def _revoke(arp: Arparma, ctx: PermContext) -> str:
    subject = resolve_target_subject(arp.query("revoke.subject"), ctx)
    node = normalize_node(arp.query("revoke.node"))
    await store.revoke_subject(subject, node)
    return t("reply.revoked", subject=subject, node=node)


async def _assign(arp: Arparma, ctx: PermContext) -> str:
    subject = resolve_target_subject(arp.query("assign.subject"), ctx)
    expires_at = parse_duration(arp.query("assign.ttl.ttl"))
    role = await store.assign_role(
        subject, arp.query("assign.role"), expires_at=expires_at
    )
    return t("reply.assigned", subject=subject, role=role, exp=fmt_expiry(expires_at))


async def _unassign(arp: Arparma, ctx: PermContext) -> str:
    subject = resolve_target_subject(arp.query("unassign.subject"), ctx)
    role = await store.unassign_role(subject, arp.query("unassign.role"))
    return t("reply.unassigned", subject=subject, role=role)


async def _rules(arp: Arparma, ctx: PermContext) -> str:
    subject = resolve_target_subject(arp.query("rules.subject"), ctx)
    summary = await store.subject_summary(subject)
    lines = [
        t("reply.rules_header", subject=summary.subject_key),
        t("reply.rules_roles", roles=", ".join(summary.roles) or "-"),
    ]
    if summary.rules:
        for rule in summary.rules:
            lines.append(
                t(
                    "reply.rules_item",
                    node=rule.node,
                    effect=rule.effect.value,
                    exp=fmt_expiry(rule.expires_at),
                )
            )
    else:
        lines.append(t("reply.rules_empty"))
    return "\n".join(lines)
