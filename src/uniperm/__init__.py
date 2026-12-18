"""Cross-platform permissions for NoneBot."""

from nonebot import require
from nonebot.plugin import PluginMetadata

require("nonebot_plugin_orm")
require("nonebot_plugin_uninfo")

from . import integrations  # noqa: E402,F401
from .config import Config, plugin_config  # noqa: E402
from .decision import Decision, RuleRecord  # noqa: E402
from .dependencies import DenyHandler, PermCtx, explain, perm_guard, require_perm  # noqa: E402
from .errors import ErrorCode, UniPermError  # noqa: E402
from .i18n import Lang  # noqa: E402
from .nodes import NodeSpec, declare  # noqa: E402
from .store import (  # noqa: E402
    RoleInfo,
    SubjectSummary,
    add_role_inheritance,
    assign_role,
    create_role,
    delete_role,
    grant_role_permission,
    grant_subject,
    list_roles,
    list_rules,
    remove_role_inheritance,
    revoke_role_permission,
    revoke_subject,
    subject_summary,
    unassign_role,
)
from .subjects import PermContext, SubjectEntry, SubjectKind  # noqa: E402
from .utils import Effect  # noqa: E402

if "commands" in plugin_config.uniperm_builtin_plugins:
    require("uniperm.builtins.plugins.commands")

__plugin_meta__ = PluginMetadata(
    name=Lang.uniperm.plugin.name(),
    description=Lang.uniperm.plugin.description(),
    usage=Lang.uniperm.plugin.usage(),
    type="library",
    homepage="https://github.com/jhupo/nonebot-plugin-uniperm",
    config=Config,
    supported_adapters=None,
)

__all__ = [
    "Config",
    "Decision",
    "DenyHandler",
    "Effect",
    "ErrorCode",
    "NodeSpec",
    "PermContext",
    "PermCtx",
    "RoleInfo",
    "RuleRecord",
    "SubjectEntry",
    "SubjectKind",
    "SubjectSummary",
    "UniPermError",
    "add_role_inheritance",
    "assign_role",
    "create_role",
    "declare",
    "delete_role",
    "explain",
    "grant_role_permission",
    "grant_subject",
    "list_roles",
    "list_rules",
    "perm_guard",
    "remove_role_inheritance",
    "require_perm",
    "revoke_role_permission",
    "revoke_subject",
    "subject_summary",
    "unassign_role",
]
