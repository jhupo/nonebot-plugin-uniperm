"""`/perm` 命令层：Alconna 定义、matcher、错误收敛与目标主体解析。

每个子命令是一个独立的 `@perm_cmd.handle()` 处理器，用 `arp.find()` 判断是否轮到自己，
不再有集中式的分发表（那会与 Alconna 的命令树重复实现一遍）。
"""

from collections.abc import Awaitable
from datetime import datetime

from arclet.alconna import Alconna, Args, Arparma, CommandMeta, Option, Subcommand, store_true
from nonebot import logger, require

require("nonebot_plugin_alconna")

from nonebot.adapters import Bot, Event  # noqa: E402
from nonebot.matcher import Matcher  # noqa: E402
from nonebot_plugin_alconna import At, on_alconna  # noqa: E402

from ..dependencies import explain  # noqa: E402
from ..errors import ErrorCode, UniPermError  # noqa: E402
from ..i18n import t  # noqa: E402
from ..subjects import PermContext, SubjectEntry  # noqa: E402
from ..utils import ensure_utc  # noqa: E402

# `At` 写在前面：真的 @ 段必须解析成 `At`，不能被 `str` 抢先吞掉。
SubjectArg = At | str

# 除 `whoami` 外所有子命令都要求这个节点；文案由 uniperm 自己提供（见 `require_manage`）。
MANAGE_NODE = "uniperm.manage"


def _opt_deny() -> Option:
    return Option("--deny", action=store_true, default=False, help_text=t("cmd.opt.deny"))


def _opt_ttl() -> Option:
    return Option("--ttl", Args["ttl", str], help_text=t("cmd.opt.ttl"))


perm_alc = Alconna(
    "perm",
    Subcommand("whoami", help_text=t("cmd.whoami.help")),
    Subcommand("nodes", Args["prefix?", str], help_text=t("cmd.nodes.help")),
    Subcommand("check", Args["node", str], help_text=t("cmd.check.help")),
    Subcommand("rules", Args["subject", SubjectArg], help_text=t("cmd.rules.help")),
    Subcommand(
        "grant",
        Args["subject", SubjectArg]["node", str],
        _opt_deny(),
        _opt_ttl(),
        help_text=t("cmd.grant.help"),
    ),
    Subcommand("revoke", Args["subject", SubjectArg]["node", str], help_text=t("cmd.revoke.help")),
    Subcommand(
        "assign",
        Args["subject", SubjectArg]["role", str],
        _opt_ttl(),
        help_text=t("cmd.assign.help"),
    ),
    Subcommand(
        "unassign",
        Args["subject", SubjectArg]["role", str],
        help_text=t("cmd.unassign.help"),
    ),
    Subcommand(
        "role",
        Subcommand(
            "create",
            Args["name", str],
            Option("--desc", Args["desc", str], help_text=t("cmd.opt.desc")),
            Option("--priority", Args["priority", int], help_text=t("cmd.opt.priority")),
            help_text=t("cmd.role.create"),
        ),
        Subcommand("delete", Args["name", str], help_text=t("cmd.role.delete")),
        Subcommand("list", help_text=t("cmd.role.list")),
        Subcommand(
            "grant",
            Args["name", str]["node", str],
            _opt_deny(),
            _opt_ttl(),
            help_text=t("cmd.role.grant"),
        ),
        Subcommand("revoke", Args["name", str]["node", str], help_text=t("cmd.role.revoke")),
        Subcommand("inherit", Args["child", str]["parent", str], help_text=t("cmd.role.inherit")),
        Subcommand(
            "uninherit", Args["child", str]["parent", str], help_text=t("cmd.role.uninherit")
        ),
        help_text=t("cmd.role.help"),
    ),
    meta=CommandMeta(
        description=t("cmd.perm.desc"),
        usage=t("plugin.usage"),
        example=t("cmd.perm.example"),
    ),
)

perm_cmd = on_alconna(
    perm_alc,
    use_cmd_start=True,
    auto_send_output=True,
    block=True,
    priority=5,
)


async def require_manage(bot: Bot, event: Event, matcher: Matcher) -> None:
    """子命令守卫：没有 `uniperm.manage` 就直接结束，且不执行任何写操作。

    必须在 `arp.find()` 命中之后调用，否则同一条消息会被每个处理器各判一次。
    """
    decision = await explain(bot, event, MANAGE_NODE)
    if decision.allowed:
        return
    logger.debug(
        f"[uniperm] 拒绝 /perm 子命令 node={decision.node} reason={decision.reason} "
        f"subject={decision.matched_subject}"
    )
    await matcher.finish(t("error.denied", node=decision.node))


async def run(matcher: Matcher, coro: Awaitable[str]) -> None:
    """执行命令协程并统一收敛错误。"""
    try:
        output = await coro
    except UniPermError as exc:
        await matcher.finish(t(f"error.{exc.code.value}", **exc.params))
    except Exception as exc:
        logger.exception("[uniperm] 命令执行异常")
        await matcher.finish(t("error.internal_error", reason=repr(exc)))
    await matcher.finish(output)


def resolve_target_subject(raw: SubjectArg, ctx: PermContext) -> str:
    """把命令里的主体参数解析成合法主体键。

    `me` / `here` / `@用户` 都基于当前上下文构造显式键，其余按主体键语法校验。
    """
    if isinstance(raw, At):
        return SubjectEntry.parse(f"user:{ctx.scope}:{raw.target}").key
    text = str(raw).strip()
    lowered = text.lower()
    if lowered == "me":
        if not ctx.user_id:
            raise UniPermError(ErrorCode.INVALID_SUBJECT, subject=text)
        return SubjectEntry.parse(f"user:{ctx.scope}:{ctx.user_id}").key
    if lowered == "here":
        if not ctx.scene_id:
            raise UniPermError(ErrorCode.INVALID_SUBJECT, subject=text)
        return SubjectEntry.parse(f"scene:{ctx.scope}:{ctx.scene_id}").key
    return SubjectEntry.parse(text).key


def fmt_expiry(expires_at: datetime | None) -> str:
    """把过期时间渲染成回复里的后缀。"""
    if expires_at is None:
        return ""
    return f"（至 {ensure_utc(expires_at):%Y-%m-%d %H:%M} UTC）"


def _format_sig(sub: Subcommand) -> str:
    parts = [sub.name]
    for arg in sub.args.argument:
        parts.append(f"[{arg.name}]" if arg.optional else f"<{arg.name}>")
    for opt in sub.options:
        if not isinstance(opt, Subcommand):
            parts.append(f"[{opt.name}]")
    return " ".join(parts)


def format_perm_help(arp: Arparma | None = None) -> str:
    """`/perm` 或 `/perm role` 的分层帮助。"""
    top_subs = {opt.name: opt for opt in perm_alc.options if isinstance(opt, Subcommand)}
    if arp is not None:
        for group_name in arp.subcommands:
            group = top_subs.get(group_name)
            if group is None:
                continue
            children = [opt for opt in group.options if isinstance(opt, Subcommand)]
            if children:
                lines = [f"/perm {group.name} - {group.help_text}"]
                for child in children:
                    lines.append(f"  /perm {group.name} {_format_sig(child)} - {child.help_text}")
                return "\n".join(lines)

    lines = [f"/perm - {t('cmd.perm.desc')}", ""]
    for sub in top_subs.values():
        has_children = any(isinstance(opt, Subcommand) for opt in sub.options)
        sig = f"{sub.name} <...>" if has_children else _format_sig(sub)
        lines.append(f"  /perm {sig} - {sub.help_text}")
    lines.append("")
    lines.append("Tip: /perm role | /perm --help")
    return "\n".join(lines)


# 子命令处理器必须先于兜底帮助注册，否则兜底会永远抢先 finish。
from . import grant, inspect, role  # noqa: E402,F401


@perm_cmd.handle()
async def _on_perm_help(arp: Arparma, matcher: Matcher) -> None:
    """兜底：`/perm` 或 `/perm role` 没有落到任何子命令时给出帮助。"""
    await matcher.finish(format_perm_help(arp))


__all__ = [
    "MANAGE_NODE",
    "perm_alc",
    "perm_cmd",
    "require_manage",
    "run",
    "resolve_target_subject",
    "fmt_expiry",
    "format_perm_help",
]
