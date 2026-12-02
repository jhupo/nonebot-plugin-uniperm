from arclet.alconna import Alconna, Args, CommandMeta, Option, Subcommand, store_true
from nonebot import require

require("nonebot_plugin_alconna")

from nonebot_plugin_alconna import At, on_alconna

from ..i18n import t

SubjectArg = str | At

perm_alc = Alconna(
    "perm",
    Subcommand("whoami", help_text=t("cmd.whoami.help")),
    Subcommand(
        "nodes",
        Args["prefix?", str],
        help_text=t("cmd.nodes.help"),
    ),
    Subcommand(
        "check",
        Args["node", str],
        Option("--subject", Args["subject", SubjectArg], help_text=t("cmd.opt.subject")),
        help_text=t("cmd.check.help"),
    ),
    Subcommand(
        "rules",
        Args["subject", SubjectArg],
        help_text=t("cmd.rules.help"),
    ),
    Subcommand(
        "grant",
        Args["subject", SubjectArg]["node", str],
        Option("--deny", action=store_true, default=False, help_text=t("cmd.opt.deny")),
        Option("--ttl", Args["ttl", str], help_text=t("cmd.opt.ttl")),
        help_text=t("cmd.grant.help"),
    ),
    Subcommand(
        "revoke",
        Args["subject", SubjectArg]["node", str],
        help_text=t("cmd.revoke.help"),
    ),
    Subcommand(
        "assign",
        Args["subject", SubjectArg]["role", str],
        Option("--ttl", Args["ttl", str], help_text=t("cmd.opt.ttl")),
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
            Option("--deny", action=store_true, default=False, help_text=t("cmd.opt.deny")),
            Option("--ttl", Args["ttl", str], help_text=t("cmd.opt.ttl")),
            help_text=t("cmd.role.grant"),
        ),
        Subcommand(
            "revoke",
            Args["name", str]["node", str],
            help_text=t("cmd.role.revoke"),
        ),
        Subcommand(
            "inherit",
            Args["child", str]["parent", str],
            help_text=t("cmd.role.inherit"),
        ),
        Subcommand(
            "uninherit",
            Args["child", str]["parent", str],
            help_text=t("cmd.role.uninherit"),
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
