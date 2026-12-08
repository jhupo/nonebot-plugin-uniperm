"""只读排查命令：whoami / nodes / check。"""

from arclet.alconna import Arparma
from nonebot.adapters import Bot, Event
from nonebot.matcher import Matcher

from ..dependencies import PermCtx, explain
from ..i18n import t
from ..nodes import list_nodes, normalize_node
from ..subjects import PermContext
from . import perm_cmd, require_manage, run


@perm_cmd.handle()
async def _on_whoami(arp: Arparma, ctx: PermCtx, matcher: Matcher) -> None:
    if not arp.find("whoami"):
        return
    await run(matcher, _whoami(ctx))


@perm_cmd.handle()
async def _on_nodes(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    if not arp.find("nodes"):
        return
    await require_manage(bot, event, matcher)
    await run(matcher, _nodes(arp))


@perm_cmd.handle()
async def _on_check(arp: Arparma, bot: Bot, event: Event, matcher: Matcher) -> None:
    if not arp.find("check"):
        return
    await require_manage(bot, event, matcher)
    await run(matcher, _check(arp, bot, event))


async def _whoami(ctx: PermContext) -> str:
    subjects = "\n".join(
        f"  {index}. [{entry.kind.value}] {entry.key}"
        for index, entry in enumerate(ctx.subjects, start=1)
    )
    return t(
        "reply.whoami",
        user=ctx.user_name or ctx.user_id or "-",
        scene=ctx.scene_name or ctx.scene_id or "-",
        scope=ctx.scope,
        roles=", ".join(ctx.roles) or "-",
        subjects=subjects,
    )


async def _nodes(arp: Arparma) -> str:
    specs = list_nodes(arp.query("nodes.prefix"))
    if not specs:
        return t("reply.nodes_empty")
    lines = [t("reply.nodes_header", count=len(specs))]
    for spec in specs:
        lines.append(
            t(
                "reply.nodes_item",
                node=spec.name,
                default=spec.default.value if spec.default else "-",
                desc=spec.description,
            )
        )
    return "\n".join(lines)


async def _check(arp: Arparma, bot: Bot, event: Event) -> str:
    """校验**当前发言人**对节点的权限。

    走 `explain()` 这唯一出口，因此 superuser 旁路与主体链都不会被绕过或截断。
    """
    node = normalize_node(arp.query("check.node"))
    decision = await explain(bot, event, node)
    rule = decision.matched_rule
    rule_text = "-" if rule is None else f"{rule.node} => {rule.effect.value} [{rule.source}]"
    return t(
        "reply.check_result",
        node=decision.node,
        verdict=t("reply.verdict_allow") if decision.allowed else t("reply.verdict_deny"),
        reason=decision.reason,
        subject=decision.matched_subject or "-",
        rule=rule_text,
        chain=" -> ".join(decision.checked_subjects) or "-",
    )
