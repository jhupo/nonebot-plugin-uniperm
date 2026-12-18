"""Alconna command tree, error reporting and subject argument resolution."""

from collections.abc import Awaitable, Callable
from datetime import datetime
from functools import wraps
from importlib.util import find_spec
from typing import ParamSpec

from nonebot import get_driver, require
from nonebot.exception import MatcherException, ProcessException
from nonebot.plugin import PluginMetadata
from tarina import lang

from uniperm import (
    Decision,
    ErrorCode,
    NodeSpec,
    PermContext,
    SubjectEntry,
    SubjectKind,
    UniPermError,
    declare,
    perm_guard,
)
from uniperm.consts import log
from uniperm.i18n import Lang
from uniperm.utils import ensure_utc

if find_spec("nonebot_plugin_alconna") is None:
    raise RuntimeError(Lang.uniperm.commands.missing())
require("nonebot_plugin_alconna")

from arclet.alconna import Alconna, Args, Arparma, CommandMeta, Option, Subcommand, store_true
from nonebot_plugin_alconna import At, on_alconna

from .dingtalk import DingTalkCommandExtension

__plugin_meta__ = PluginMetadata(
    name=Lang.uniperm.commands.name(),
    description=Lang.uniperm.cmd.perm.desc(),
    usage=Lang.uniperm.commands.usage(),
    type="application",
)

# Parse mentions before considering the plain string alternative.
SubjectArg = At | str

MANAGE_NODE = "uniperm.manage"
declare(NodeSpec(MANAGE_NODE, description=Lang.uniperm.node.manage.cast()))


def _opt_deny() -> Option:
    return Option(
        "--deny",
        action=store_true,
        default=False,
        help_text=Lang.uniperm.cmd.opt.deny.cast(),
    )


def _opt_ttl() -> Option:
    return Option("--ttl", Args["ttl", str], help_text=Lang.uniperm.cmd.opt.ttl.cast())


perm_alc = Alconna(
    "perm",
    Subcommand("whoami", help_text=Lang.uniperm.cmd.whoami.help.cast()),
    Subcommand("nodes", Args["prefix?", str], help_text=Lang.uniperm.cmd.nodes.help.cast()),
    Subcommand("check", Args["node", str], help_text=Lang.uniperm.cmd.check.help.cast()),
    Subcommand("rules", Args["subject", SubjectArg], help_text=Lang.uniperm.cmd.rules.help.cast()),
    Subcommand(
        "grant",
        Args["subject", SubjectArg]["node", str],
        _opt_deny(),
        _opt_ttl(),
        help_text=Lang.uniperm.cmd.grant.help.cast(),
    ),
    Subcommand(
        "revoke",
        Args["subject", SubjectArg]["node", str],
        help_text=Lang.uniperm.cmd.revoke.help.cast(),
    ),
    Subcommand(
        "assign",
        Args["subject", SubjectArg]["role", str],
        _opt_ttl(),
        help_text=Lang.uniperm.cmd.assign.help.cast(),
    ),
    Subcommand(
        "unassign",
        Args["subject", SubjectArg]["role", str],
        help_text=Lang.uniperm.cmd.unassign.help.cast(),
    ),
    Subcommand(
        "role",
        Subcommand(
            "create",
            Args["name", str],
            Option("--desc", Args["desc", str], help_text=Lang.uniperm.cmd.opt.desc.cast()),
            Option(
                "--priority",
                Args["priority", int],
                help_text=Lang.uniperm.cmd.opt.priority.cast(),
            ),
            help_text=Lang.uniperm.cmd.role.create.cast(),
        ),
        Subcommand("delete", Args["name", str], help_text=Lang.uniperm.cmd.role.delete.cast()),
        Subcommand("list", help_text=Lang.uniperm.cmd.role.list.cast()),
        Subcommand(
            "grant",
            Args["name", str]["node", str],
            _opt_deny(),
            _opt_ttl(),
            help_text=Lang.uniperm.cmd.role.grant.cast(),
        ),
        Subcommand(
            "revoke",
            Args["name", str]["node", str],
            help_text=Lang.uniperm.cmd.role.revoke.cast(),
        ),
        Subcommand(
            "inherit",
            Args["child", str]["parent", str],
            help_text=Lang.uniperm.cmd.role.inherit.cast(),
        ),
        Subcommand(
            "uninherit",
            Args["child", str]["parent", str],
            help_text=Lang.uniperm.cmd.role.uninherit.cast(),
        ),
        help_text=Lang.uniperm.cmd.role.help.cast(),
    ),
    meta=CommandMeta(
        description=Lang.uniperm.cmd.perm.desc.cast(),
        usage=Lang.uniperm.cmd.perm.tip.cast(),
        # Alconna calls str.replace on examples during registration.
        example=min(get_driver().config.command_start, default="") + Lang.uniperm.cmd.perm.example(),
    ),
)

perm_cmd = on_alconna(
    perm_alc,
    extensions=[DingTalkCommandExtension],
    use_cmd_start=True,
    auto_send_output=True,
    block=True,
    priority=5,
)


async def _deny_manage(ctx: PermContext, decision: Decision) -> str:
    return Lang.uniperm.error.denied(node=decision.node)


manage_guard = perm_guard(MANAGE_NODE, on_deny=_deny_manage)


P = ParamSpec("P")


def reply(handler: Callable[P, Awaitable[str]]) -> Callable[P, Awaitable[None]]:
    """Keep the injected handler signature and finish outside the error boundary."""

    @wraps(handler)
    async def wrapped(*args: P.args, **kwargs: P.kwargs) -> None:
        try:
            output = await handler(*args, **kwargs)
        except UniPermError as exc:
            output = lang.require("uniperm", f"error.{exc.code.value}").format(**exc.params)
        except (MatcherException, ProcessException):
            raise
        except Exception as exc:
            log("ERROR", Lang.uniperm.log.command_failed(), exc)
            output = Lang.uniperm.error.internal_error()
        await perm_cmd.finish(output)

    return wrapped


def resolve_target_subject(raw: SubjectArg, ctx: PermContext) -> str:
    """Resolve aliases against the actual chain; validate explicit keys and mentions."""
    if isinstance(raw, At):
        return SubjectEntry.parse(f"user:{ctx.scope}:{raw.target}").key
    text = str(raw).strip()
    lowered = text.lower()
    if lowered in {"me", "here"}:
        kind = SubjectKind.USER if lowered == "me" else SubjectKind.SCENE
        for entry in ctx.subjects:
            if entry.kind is kind:
                return entry.key
        raise UniPermError(ErrorCode.INVALID_SUBJECT, subject=text)
    return SubjectEntry.parse(text).key


def fmt_expiry(expires_at: datetime | None) -> str:
    """Format an optional UTC expiry for command replies."""
    if expires_at is None:
        return ""
    return Lang.uniperm.reply.expiry(time=ensure_utc(expires_at).strftime("%Y-%m-%d %H:%M"))


# Specific handlers finish before the fallback help handler.
from . import grant, inspect, role  # noqa: F401


@perm_cmd.handle()
async def _on_perm_help(arp: Arparma) -> None:
    if "role" in arp.subcommands:
        await perm_cmd.finish(perm_alc.formatter.format_node([arp.header_result, "role"]))
    await perm_cmd.finish(perm_alc.get_help())
