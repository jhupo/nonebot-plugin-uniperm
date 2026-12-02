from arclet.alconna import Arparma
from nonebot.adapters import Bot, Event
from nonebot.matcher import Matcher

from ..depends import explain_perm, perm_guard
from ..i18n import t
from ..registry import list_nodes
from ..services import uniperm_service
from ..subjects import resolve_perm_context
from .definition import perm_cmd
from .helpers import resolve_target_subject, run_perm_command


async def exec_whoami(bot: Bot, event: Event) -> str:
    ctx = await resolve_perm_context(bot, event)
    user_disp = (
        f"{ctx.user_name} ({ctx.user_id})"
        if ctx.user_name and ctx.user_id
        else (ctx.user_id or "-")
    )
    scene_disp = (
        f"{ctx.scene_name} ({ctx.scene_id}, {ctx.scene_type})"
        if ctx.scene_name and ctx.scene_id
        else (f"{ctx.scene_id} ({ctx.scene_type})" if ctx.scene_id else "-")
    )
    subjects_text = "\n".join(
        f"  {idx}. {entry.key} [{entry.kind}]"
        for idx, entry in enumerate(ctx.subjects, start=1)
    )
    return t(
        "reply.whoami",
        user=user_disp,
        scene=scene_disp,
        scope=ctx.scope or "-",
        roles=", ".join(ctx.roles) if ctx.roles else "-",
        subjects=subjects_text,
    )


async def exec_nodes(arp: Arparma) -> str:
    prefix = arp.query("nodes.prefix")
    nodes = list_nodes(prefix)
    if not nodes:
        return t("reply.nodes_empty")
    lines = [t("reply.nodes_header", count=len(nodes))]
    for spec in nodes:
        lines.append(
            t("reply.nodes_item", node=spec.node, default=spec.default, desc=spec.description)
        )
    return "\n".join(lines)


async def exec_check(arp: Arparma, bot: Bot, event: Event) -> str:
    node = str(arp.query("check.node"))
    raw_subject = arp.query("check.subject.subject")
    if raw_subject is not None:
        ctx = await resolve_perm_context(bot, event)
        target_key = resolve_target_subject(raw_subject, ctx)
        result = await uniperm_service.evaluate([target_key, "default"], node)
    else:
        result = await explain_perm(bot, event, node)

    verdict = t("reply.verdict_allow" if result.allowed else "reply.verdict_deny")
    rule_disp = (
        f"{result.matched_rule.node} => {result.matched_rule.effect}"
        + (f" (role={result.matched_rule.role_name})" if result.matched_rule.role_name else "")
        if result.matched_rule is not None
        else "-"
    )
    return t(
        "reply.check_result",
        node=result.node,
        verdict=verdict,
        reason=result.reason,
        subject=result.matched_subject or "-",
        rule=rule_disp,
        chain=", ".join(result.checked_subjects),
    )


@perm_cmd.assign("whoami")
async def _on_whoami(bot: Bot, event: Event, matcher: Matcher) -> None:
    await run_perm_command(matcher, "whoami", lambda: exec_whoami(bot, event))


@perm_cmd.assign("nodes", parameterless=[perm_guard("uniperm.view")])
async def _on_nodes(arp: Arparma, matcher: Matcher) -> None:
    await run_perm_command(matcher, "nodes", lambda: exec_nodes(arp))


@perm_cmd.assign("check", parameterless=[perm_guard("uniperm.view")])
async def _on_check(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    await run_perm_command(matcher, "check", lambda: exec_check(arp, bot, event))
