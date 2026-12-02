from collections.abc import Callable
from datetime import datetime
from typing import cast

from nonebot import logger, require
from sqlalchemy import delete, select

require("nonebot_plugin_orm")

from nonebot_plugin_orm import get_session

from ..exceptions import RoleNotFoundError
from ..models import PermRole, SubjectPermission, SubjectRole, utcnow
from ..registry import normalize_node
from ..schemas import Effect, RuleRecord
from ..subjects import normalize_subject_key
from .common import is_not_expired


class GrantService:
    """Manage subject direct ACL rules and subject-to-role assignments."""

    def __init__(self, invalidate_cache: Callable[[], None]) -> None:
        self._invalidate_cache = invalidate_cache

    async def grant_subject(
        self,
        subject_key: str,
        node: str,
        *,
        effect: Effect = "allow",
        expires_at: datetime | None = None,
        granted_by: str = "",
    ) -> RuleRecord:
        s_key = normalize_subject_key(subject_key)
        norm_node = normalize_node(node)
        async with get_session() as session:
            row = await session.scalar(
                select(SubjectPermission).where(
                    SubjectPermission.subject_key == s_key,
                    SubjectPermission.node == norm_node,
                )
            )
            if row is None:
                row = SubjectPermission(
                    subject_key=s_key,
                    node=norm_node,
                    effect=effect,
                    expires_at=expires_at,
                    granted_by=granted_by,
                )
                session.add(row)
            else:
                row.effect = effect
                row.expires_at = expires_at
                row.granted_by = granted_by
            await session.commit()
        self._invalidate_cache()
        logger.info(f"[uniperm] subject '{s_key}' {effect} '{norm_node}'")
        return RuleRecord(
            source="direct",
            subject_key=s_key,
            node=norm_node,
            effect=effect,
            expires_at=expires_at,
            granted_by=granted_by,
        )

    async def revoke_subject(self, subject_key: str, node: str) -> bool:
        s_key = normalize_subject_key(subject_key)
        norm_node = normalize_node(node)
        async with get_session() as session:
            res = await session.execute(
                delete(SubjectPermission).where(
                    SubjectPermission.subject_key == s_key,
                    SubjectPermission.node == norm_node,
                )
            )
            await session.commit()
            removed = bool(res.rowcount)
        if removed:
            self._invalidate_cache()
        return removed

    async def assign_role(
        self,
        subject_key: str,
        role_name: str,
        *,
        expires_at: datetime | None = None,
        granted_by: str = "",
    ) -> None:
        s_key = normalize_subject_key(subject_key)
        r_name = role_name.strip().lower()
        async with get_session() as session:
            role = await session.scalar(select(PermRole).where(PermRole.name == r_name))
            if role is None:
                raise RoleNotFoundError(r_name)
            row = await session.scalar(
                select(SubjectRole).where(
                    SubjectRole.subject_key == s_key,
                    SubjectRole.role_id == role.id,
                )
            )
            if row is None:
                session.add(
                    SubjectRole(
                        subject_key=s_key,
                        role_id=role.id,
                        expires_at=expires_at,
                        granted_by=granted_by,
                    )
                )
            else:
                row.expires_at = expires_at
                row.granted_by = granted_by
            await session.commit()
        self._invalidate_cache()
        logger.info(f"[uniperm] assigned role '{r_name}' to '{s_key}'")

    async def unassign_role(self, subject_key: str, role_name: str) -> bool:
        s_key = normalize_subject_key(subject_key)
        r_name = role_name.strip().lower()
        async with get_session() as session:
            role = await session.scalar(select(PermRole).where(PermRole.name == r_name))
            if role is None:
                raise RoleNotFoundError(r_name)
            res = await session.execute(
                delete(SubjectRole).where(
                    SubjectRole.subject_key == s_key,
                    SubjectRole.role_id == role.id,
                )
            )
            await session.commit()
            removed = bool(res.rowcount)
        if removed:
            self._invalidate_cache()
        return removed

    async def get_subject_summary(
        self,
        subject_key: str,
    ) -> tuple[list[RuleRecord], list[str]]:
        """Return active direct rules and directly assigned role names for a subject."""
        s_key = normalize_subject_key(subject_key)
        now = utcnow()
        async with get_session() as session:
            direct_rows = list(
                (
                    await session.scalars(
                        select(SubjectPermission)
                        .where(SubjectPermission.subject_key == s_key)
                        .order_by(SubjectPermission.node.asc())
                    )
                ).all()
            )
            role_rows = (
                await session.execute(
                    select(SubjectRole, PermRole)
                    .join(PermRole, PermRole.id == SubjectRole.role_id)
                    .where(SubjectRole.subject_key == s_key)
                    .order_by(PermRole.priority.desc(), PermRole.name.asc())
                )
            ).all()

        direct_rules = [
            RuleRecord(
                source="direct",
                subject_key=s_key,
                node=r.node,
                effect=cast(Effect, r.effect),
                expires_at=r.expires_at,
                granted_by=r.granted_by,
            )
            for r in direct_rows
            if is_not_expired(r.expires_at, now)
        ]
        assigned_roles = [
            role.name for link, role in role_rows if is_not_expired(link.expires_at, now)
        ]
        return direct_rules, assigned_roles
