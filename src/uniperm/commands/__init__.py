from collections.abc import Awaitable, Callable

from arclet.alconna import Arparma
from nonebot.adapters import Bot, Event
from nonebot.matcher import Matcher

from .definition import format_perm_help, perm_alc, perm_cmd
from .grant_cmds import exec_assign, exec_grant, exec_revoke, exec_rules, exec_unassign
from .inspect_cmds import exec_check, exec_nodes, exec_whoami
from .role_cmds import (
    exec_role_create,
    exec_role_delete,
    exec_role_grant,
    exec_role_inherit,
    exec_role_list,
    exec_role_revoke,
    exec_role_uninherit,
)

_Dispatcher = Callable[[Arparma, Bot, Event], Awaitable[str]]

_DISPATCH_TABLE: tuple[tuple[str, _Dispatcher], ...] = (
    ("whoami", lambda _a, b, e: exec_whoami(b, e)),
    ("nodes", lambda a, _b, _e: exec_nodes(a)),
    ("check", lambda a, b, e: exec_check(a, b, e)),
    ("rules", lambda a, b, e: exec_rules(a, b, e)),
    ("grant", lambda a, b, e: exec_grant(a, b, e)),
    ("revoke", lambda a, b, e: exec_revoke(a, b, e)),
    ("assign", lambda a, b, e: exec_assign(a, b, e)),
    ("unassign", lambda a, b, e: exec_unassign(a, b, e)),
    ("role.create", lambda a, _b, _e: exec_role_create(a)),
    ("role.delete", lambda a, _b, _e: exec_role_delete(a)),
    ("role.list", lambda _a, _b, _e: exec_role_list()),
    ("role.grant", lambda a, b, e: exec_role_grant(a, b, e)),
    ("role.revoke", lambda a, _b, _e: exec_role_revoke(a)),
    ("role.inherit", lambda a, _b, _e: exec_role_inherit(a)),
    ("role.uninherit", lambda a, _b, _e: exec_role_uninherit(a)),
)


async def dispatch_perm(arp: Arparma, bot: Bot, event: Event) -> str:
    """Dispatch a parsed /perm Arparma result to its executor."""
    for path, handler in _DISPATCH_TABLE:
        if arp.find(path):
            return await handler(arp, bot, event)
    return format_perm_help(arp)


@perm_cmd.handle()
async def _on_perm_help(arp: Arparma, matcher: Matcher) -> None:
    """Fallback returning compact tiered help for `/perm` or `/perm role`."""
    await matcher.finish(format_perm_help(arp))


__all__ = [
    "dispatch_perm",
    "format_perm_help",
    "perm_alc",
    "perm_cmd",
]
