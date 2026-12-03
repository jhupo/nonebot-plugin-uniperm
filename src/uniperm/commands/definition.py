from arclet.alconna import (
    Alconna,
    Args,
    Arparma,
    CommandMeta,
    Option,
    Subcommand,
    store_true,
)
from nonebot import require

require("nonebot_plugin_alconna")

from nonebot_plugin_alconna import At, on_alconna

from ..i18n import t

SubjectArg = str | At


def _opt_deny() -> Option:
    return Option("--deny", action=store_true, default=False, help_text=t("cmd.opt.deny"))


def _opt_ttl() -> Option:
    return Option("--ttl", Args["ttl", str], help_text=t("cmd.opt.ttl"))


INSPECT_SUBS = (
    Subcommand("whoami", help_text=t("cmd.whoami.help")),
    Subcommand("nodes", Args["prefix?", str], help_text=t("cmd.nodes.help")),
    Subcommand(
        "check",
        Args["node", str],
        Option("--subject", Args["subject", SubjectArg], help_text=t("cmd.opt.subject")),
        help_text=t("cmd.check.help"),
    ),
    Subcommand("rules", Args["subject", SubjectArg], help_text=t("cmd.rules.help")),
)

SUBJECT_SUBS = (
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
        "unassign", Args["subject", SubjectArg]["role", str], help_text=t("cmd.unassign.help")
    ),
)

ROLE_SUB = Subcommand(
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
    Subcommand("uninherit", Args["child", str]["parent", str], help_text=t("cmd.role.uninherit")),
    help_text=t("cmd.role.help"),
)

perm_alc = Alconna(
    "perm",
    *INSPECT_SUBS,
    *SUBJECT_SUBS,
    ROLE_SUB,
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


def _format_sig(sub: Subcommand) -> str:
    parts = [sub.name]
    for arg in sub.args.argument:
        parts.append(f"[{arg.name}]" if arg.optional else f"<{arg.name}>")
    for opt in sub.options:
        if not isinstance(opt, Subcommand):
            parts.append(f"[{opt.name}]")
    return " ".join(parts)


def format_perm_help(arp: Arparma | None = None) -> str:
    """Return compact tiered help for `/perm` or a parent subcommand such as `/perm role`."""
    top_subs = {opt.name: opt for opt in perm_alc.options if isinstance(opt, Subcommand)}
    if arp is not None:
        for group_name in arp.subcommands:
            group = top_subs.get(group_name)
            if group is not None:
                children = [opt for opt in group.options if isinstance(opt, Subcommand)]
                if children:
                    lines = [f"/perm {group.name} - {group.help_text}"]
                    for child in children:
                        lines.append(
                            f"  /perm {group.name} {_format_sig(child)} - {child.help_text}"
                        )
                    return "\n".join(lines)

    lines = [f"/perm - {t('cmd.perm.desc')}", ""]
    for sub in top_subs.values():
        has_children = any(isinstance(opt, Subcommand) for opt in sub.options)
        sig = f"{sub.name} <...>" if has_children else _format_sig(sub)
        lines.append(f"  /perm {sig} - {sub.help_text}")
    lines.append("")
    lines.append("Tip: /perm role | /perm --help")
    return "\n".join(lines)
