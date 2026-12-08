"""uniperm：跨平台统一权限引擎。

业务侧只需要：
- 声明权限节点：`declare(NodeSpec("kb.write"))`
- 保护事件处理器：`require_perm("kb.write")` 或 `handle(perm_guard("kb.write"))`
- 拒绝文案：`on_deny(ctx, decision) -> str | None`
"""

from nonebot import require
from nonebot.plugin import PluginMetadata

require("nonebot_plugin_alconna")
require("nonebot_plugin_orm")
require("nonebot_plugin_uninfo")

# 注册 `/perm` 命令处理器。
from . import (
    commands,  # noqa: E402,F401
    integrations,  # noqa: E402,F401
)
from .config import Config  # noqa: E402
from .decision import Decision, RuleRecord  # noqa: E402
from .dependencies import DenyHandler, PermCtx, explain, perm_guard, require_perm  # noqa: E402
from .errors import ErrorCode, UniPermError  # noqa: E402
from .i18n import t  # noqa: E402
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

__plugin_meta__ = PluginMetadata(
    name=t("plugin.name"),
    description=t("plugin.description"),
    usage=t("plugin.usage"),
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
