from nonebot import require
from nonebot.plugin import PluginMetadata

require("nonebot_plugin_orm")
require("nonebot_plugin_alconna")
require("nonebot_plugin_uninfo")

from .config import Config, plugin_config
from .i18n import t

__plugin_meta__ = PluginMetadata(
    name=t("plugin.name"),
    description=t("plugin.description"),
    usage=t("plugin.usage"),
    type="application",
    homepage="https://github.com/jhupo/nonebot-plugin-uniperm",
    config=Config,
    supported_adapters=None,
)

from . import commands as _commands  # noqa: F401
from . import models as _models  # noqa: F401
from .adapters import register_dingtalk_uniseg

register_dingtalk_uniseg()
from .commands import dispatch_perm, perm_alc, perm_cmd
from .depends import PermCtx, check_perm, explain_perm, perm_guard, require_perm
from .exceptions import (
    CyclicInheritanceError,
    InvalidDurationError,
    InvalidNodeError,
    InvalidSubjectError,
    RoleAlreadyExistsError,
    RoleNotFoundError,
    UniPermError,
)
from .registry import (
    get_node,
    list_nodes,
    register_node,
    register_subject_provider,
    remove_subject_provider,
)
from .schemas import (
    Effect,
    EvalResult,
    PermContext,
    PermNodeSpec,
    RoleInfo,
    RuleRecord,
    SubjectEntry,
)
from .services import (
    GrantService,
    PolicyEngine,
    RoleService,
    UniPermService,
    add_role_inheritance,
    assign_role,
    create_role,
    delete_role,
    evaluate_subjects,
    get_subject_summary,
    grant_role_permission,
    grant_subject,
    list_roles,
    remove_role_inheritance,
    revoke_role_permission,
    revoke_subject,
    unassign_role,
    uniperm_service,
)
from .subjects import parse_duration, resolve_perm_context

__all__ = [
    "Config",
    "CyclicInheritanceError",
    "Effect",
    "EvalResult",
    "GrantService",
    "InvalidDurationError",
    "InvalidNodeError",
    "InvalidSubjectError",
    "PermContext",
    "PermCtx",
    "PermNodeSpec",
    "PolicyEngine",
    "RoleAlreadyExistsError",
    "RoleInfo",
    "RoleNotFoundError",
    "RoleService",
    "RuleRecord",
    "SubjectEntry",
    "UniPermError",
    "UniPermService",
    "add_role_inheritance",
    "assign_role",
    "check_perm",
    "create_role",
    "delete_role",
    "dispatch_perm",
    "evaluate_subjects",
    "explain_perm",
    "get_node",
    "get_subject_summary",
    "grant_role_permission",
    "grant_subject",
    "list_nodes",
    "list_roles",
    "parse_duration",
    "perm_alc",
    "perm_cmd",
    "perm_guard",
    "plugin_config",
    "register_node",
    "register_subject_provider",
    "remove_role_inheritance",
    "remove_subject_provider",
    "require_perm",
    "resolve_perm_context",
    "revoke_role_permission",
    "revoke_subject",
    "t",
    "unassign_role",
    "uniperm_service",
]
