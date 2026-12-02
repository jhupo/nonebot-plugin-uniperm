from ..config import Config, plugin_config
from ..evaluator import PolicyCache
from .engine import PolicyEngine
from .grants import GrantService
from .roles import RoleService


class UniPermService:
    """Facade combining role management, subject grants, and cached policy evaluation."""

    def __init__(self, config: Config) -> None:
        self.config = config
        self.cache = PolicyCache(ttl_seconds=config.uniperm_cache_ttl_seconds)
        self.roles = RoleService(self.invalidate_cache)
        self.grants = GrantService(self.invalidate_cache)
        self.engine = PolicyEngine(config, self.cache)

        # Bind facade methods directly to focused sub-services.
        self.create_role = self.roles.create_role
        self.delete_role = self.roles.delete_role
        self.list_roles = self.roles.list_roles
        self.add_role_inheritance = self.roles.add_role_inheritance
        self.remove_role_inheritance = self.roles.remove_role_inheritance
        self.grant_role_permission = self.roles.grant_role_permission
        self.revoke_role_permission = self.roles.revoke_role_permission

        self.grant_subject = self.grants.grant_subject
        self.revoke_subject = self.grants.revoke_subject
        self.assign_role = self.grants.assign_role
        self.unassign_role = self.grants.unassign_role
        self.get_subject_summary = self.grants.get_subject_summary

        self.evaluate = self.engine.evaluate

    def invalidate_cache(self) -> None:
        self.cache.invalidate()


uniperm_service = UniPermService(plugin_config)

create_role = uniperm_service.create_role
delete_role = uniperm_service.delete_role
list_roles = uniperm_service.list_roles
add_role_inheritance = uniperm_service.add_role_inheritance
remove_role_inheritance = uniperm_service.remove_role_inheritance
grant_role_permission = uniperm_service.grant_role_permission
revoke_role_permission = uniperm_service.revoke_role_permission
grant_subject = uniperm_service.grant_subject
revoke_subject = uniperm_service.revoke_subject
assign_role = uniperm_service.assign_role
unassign_role = uniperm_service.unassign_role
get_subject_summary = uniperm_service.get_subject_summary
evaluate_subjects = uniperm_service.evaluate

__all__ = [
    "GrantService",
    "PolicyEngine",
    "RoleService",
    "UniPermService",
    "add_role_inheritance",
    "assign_role",
    "create_role",
    "delete_role",
    "evaluate_subjects",
    "get_subject_summary",
    "grant_role_permission",
    "grant_subject",
    "list_roles",
    "remove_role_inheritance",
    "revoke_role_permission",
    "revoke_subject",
    "unassign_role",
    "uniperm_service",
]
