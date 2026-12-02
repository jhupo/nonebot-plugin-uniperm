from collections.abc import Sequence
from datetime import datetime
from typing import Literal, cast

from nonebot import require
from sqlalchemy import select

require("nonebot_plugin_orm")

from nonebot_plugin_orm import get_session

from ..config import Config
from ..evaluator import PolicyCache, evaluate_subject_rules
from ..models import (
    PermRole,
    RoleInheritance,
    RolePermission,
    SubjectPermission,
    SubjectRole,
    utcnow,
)
from ..registry import normalize_node
from ..schemas import Effect, EvalResult, RuleRecord
from .common import expand_role_ids, is_not_expired


class PolicyEngine:
    """Load subject/role rules from ORM and evaluate permission nodes with versioned cache."""

    def __init__(self, config: Config, cache: PolicyCache) -> None:
        self.config = config
        self.cache = cache

    async def evaluate(
        self,
        subject_keys: Sequence[str],
        node: str,
        *,
        now: datetime | None = None,
    ) -> EvalResult:
        norm_node = normalize_node(node)
        keys = [k.strip() for k in subject_keys if k.strip()]
        if not keys:
            keys = ["default"]

        if now is None:
            cached = self.cache.get(keys, norm_node)
            if cached is not None:
                return cached

        eval_time = now or utcnow()
        rules_by_subject = await self._load_rules_for_subjects(keys, eval_time)
        default_eff = cast(Literal["allow", "deny"], self.config.uniperm_default_effect)
        result = evaluate_subject_rules(
            keys,
            rules_by_subject,
            norm_node,
            now=eval_time,
            default_effect=default_eff,
        )
        if now is None:
            self.cache.set(keys, norm_node, result)
        return result

    async def _load_rules_for_subjects(
        self,
        subject_keys: Sequence[str],
        now: datetime,
    ) -> dict[str, list[RuleRecord]]:
        rules_by_subject: dict[str, list[RuleRecord]] = {}
        async with get_session() as session:
            direct_rows = list(
                (
                    await session.scalars(
                        select(SubjectPermission).where(
                            SubjectPermission.subject_key.in_(subject_keys)
                        )
                    )
                ).all()
            )
            for row in direct_rows:
                if not is_not_expired(row.expires_at, now):
                    continue
                rules_by_subject.setdefault(row.subject_key, []).append(
                    RuleRecord(
                        source="direct",
                        subject_key=row.subject_key,
                        node=row.node,
                        effect=cast(Effect, row.effect),
                        expires_at=row.expires_at,
                        granted_by=row.granted_by,
                    )
                )

            sub_roles = list(
                (
                    await session.scalars(
                        select(SubjectRole).where(SubjectRole.subject_key.in_(subject_keys))
                    )
                ).all()
            )
            active_links = [sr for sr in sub_roles if is_not_expired(sr.expires_at, now)]
            if not active_links:
                return rules_by_subject

            all_inherits = list((await session.scalars(select(RoleInheritance))).all())
            inherit_adj: dict[int, list[int]] = {}
            for link in all_inherits:
                inherit_adj.setdefault(link.role_id, []).append(link.parent_role_id)

            all_role_ids: set[int] = set()
            subject_role_ids: dict[str, set[int]] = {}
            for sr in active_links:
                expanded = expand_role_ids(sr.role_id, inherit_adj)
                all_role_ids |= expanded
                subject_role_ids.setdefault(sr.subject_key, set()).update(expanded)

            role_rows = list(
                (await session.scalars(select(PermRole).where(PermRole.id.in_(all_role_ids)))).all()
            )
            role_map = {r.id: r for r in role_rows}

            role_perm_rows = list(
                (
                    await session.scalars(
                        select(RolePermission).where(RolePermission.role_id.in_(all_role_ids))
                    )
                ).all()
            )

        perms_by_role: dict[int, list[RolePermission]] = {}
        for rp in role_perm_rows:
            if is_not_expired(rp.expires_at, now):
                perms_by_role.setdefault(rp.role_id, []).append(rp)

        for s_key, r_ids in subject_role_ids.items():
            bucket = rules_by_subject.setdefault(s_key, [])
            for rid in r_ids:
                role = role_map.get(rid)
                if role is None:
                    continue
                for rp in perms_by_role.get(rid, ()):
                    bucket.append(
                        RuleRecord(
                            source="role",
                            subject_key=s_key,
                            node=rp.node,
                            effect=cast(Effect, rp.effect),
                            role_name=role.name,
                            role_priority=role.priority,
                            expires_at=rp.expires_at,
                            granted_by=rp.granted_by,
                        )
                    )
        return rules_by_subject
