from arclet.alconna import Arparma
from nonebot.adapters import Bot, Event

from .definition import perm_alc, perm_cmd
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


async def dispatch_perm(arp: Arparma, bot: Bot, event: Event) -> str:
    """Dispatch a parsed /perm Arparma result to its executor."""
    if arp.find("whoami"):
        return await exec_whoami(bot, event)
    if arp.find("nodes"):
        return await exec_nodes(arp)
    if arp.find("check"):
        return await exec_check(arp, bot, event)
    if arp.find("rules"):
        return await exec_rules(arp, bot, event)
    if arp.find("grant"):
        return await exec_grant(arp, bot, event)
    if arp.find("revoke"):
        return await exec_revoke(arp, bot, event)
    if arp.find("assign"):
        return await exec_assign(arp, bot, event)
    if arp.find("unassign"):
        return await exec_unassign(arp, bot, event)
    if arp.find("role.create"):
        return await exec_role_create(arp)
    if arp.find("role.delete"):
        return await exec_role_delete(arp)
    if arp.find("role.list"):
        return await exec_role_list()
    if arp.find("role.grant"):
        return await exec_role_grant(arp, bot, event)
    if arp.find("role.revoke"):
        return await exec_role_revoke(arp)
    if arp.find("role.inherit"):
        return await exec_role_inherit(arp)
    if arp.find("role.uninherit"):
        return await exec_role_uninherit(arp)
    return perm_alc.get_help()


__all__ = [
    "dispatch_perm",
    "perm_alc",
    "perm_cmd",
]
