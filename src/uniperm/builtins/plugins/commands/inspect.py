"""Inspect identities, declared nodes and decisions."""

from arclet.alconna import Arparma
from nonebot.adapters import Bot, Event
from tarina import lang

from uniperm.dependencies import PermCtx, explain
from uniperm.i18n import Lang
from uniperm.nodes import list_nodes

from . import manage_guard, perm_cmd, reply


@perm_cmd.assign("whoami")
@reply
async def _whoami(ctx: PermCtx) -> str:
    entries = enumerate(ctx.subjects, start=1)
    subjects = "\n".join(f"  {index}. [{entry.kind.value}] {entry.key}" for index, entry in entries)
    return Lang.uniperm.reply.whoami(
        user=ctx.user_name or ctx.user_id or "-",
        scene=ctx.scene_name or ctx.scene_id or "-",
        scope=ctx.scope,
        roles=", ".join(ctx.roles) or "-",
        subjects=subjects,
    )


@perm_cmd.assign("nodes", parameterless=[manage_guard])
@reply
async def _nodes(arp: Arparma) -> str:
    specs = list_nodes(arp.query("nodes.prefix"))
    if not specs:
        return Lang.uniperm.reply.nodes_empty()
    lines = [Lang.uniperm.reply.nodes_header(count=len(specs))]
    for spec in specs:
        lines.append(
            Lang.uniperm.reply.nodes_item(
                node=spec.name,
                default=spec.default.value if spec.default else "-",
                desc=spec.description,
            )
        )
    return "\n".join(lines)


@perm_cmd.assign("check", parameterless=[manage_guard])
@reply
async def _check(arp: Arparma, bot: Bot, event: Event, ctx: PermCtx) -> str:
    """Explain the current sender's decision using the same context as the guard."""
    node = arp.query("check.node")
    decision = await explain(bot, event, node, context=ctx)
    rule = decision.matched_rule
    rule_text = "-" if rule is None else f"{rule.node} => {rule.effect.value} [{rule.source}]"
    messages = Lang.uniperm.reply
    verdict = messages.verdict_allow if decision.allowed else messages.verdict_deny
    return messages.check_result(
        node=decision.node,
        verdict=verdict(),
        reason=lang.require("uniperm", f"reason.{decision.reason}"),
        subject=decision.matched_subject or "-",
        rule=rule_text,
        chain=" -> ".join(decision.checked_subjects) or "-",
    )
