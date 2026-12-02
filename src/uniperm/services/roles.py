from collections import deque
from collections.abc import Callable
from datetime import datetime
from typing import cast

from nonebot import logger, require
from sqlalchemy import delete, select

require("nonebot_plugin_orm")

from nonebot_plugin_orm import get_session

from ..exceptions import (
    CyclicInheritanceError,
    RoleAlreadyExistsError,
    RoleNotFoundError,
)
from ..models import PermRole, RoleInheritance, RolePermission, utcnow
from ..registry import normalize_node
from ..schemas import Effect, RoleInfo, RuleRecord
from .common import is_not_expired


class RoleService:
    """Manage RBAC role definitions, DAG inheritance edges, and role-level permissions."""

    def __init__(self, invalidate_cache: Callable[[], None]) -> None:
        self._invalidate_cache = invalidate_cache

    async def create_role(
        self,
        name: str,
        *,
        description: str = "",
        priority: int = 0,
    ) -> RoleInfo:
        clean_name = name.strip().lower()
        async with get_session() as session:
            existing = await session.scalar(select(PermRole).where(PermRole.name == clean_name))
            if existing is not None:
                raise RoleAlreadyExistsError(clean_name)
            role = PermRole(name=clean_name, description=description, priority=priority)
            session.add(role)
            await session.commit()
            await session.refresh(role)
            info = RoleInfo(
                id=role.id,
                name=role.name,
                description=role.description,
                priority=role.priority,
                created_at=role.created_at,
            )
        self._invalidate_cache()
        logger.info(f"[uniperm] created role '{clean_name}' priority={priority}")
        return info

    async def delete_role(self, name: str) -> bool:
        clean_name = name.strip().lower()
        async with get_session() as session:
            role = await session.scalar(select(PermRole).where(PermRole.name == clean_name))
            if role is None:
                raise RoleNotFoundError(clean_name)
            await session.delete(role)
            await session.commit()
        self._invalidate_cache()
        logger.info(f"[uniperm] deleted role '{clean_name}'")
        return True

    async def list_roles(self) -> list[RoleInfo]:
        now = utcnow()
        async with get_session() as session:
            roles = list(
                (
                    await session.scalars(
                        select(PermRole).order_by(PermRole.priority.desc(), PermRole.name.asc())
                    )
                ).all()
            )
            role_by_id = {r.id: r for r in roles}
            inherits = list((await session.scalars(select(RoleInheritance))).all())
            perms = list((await session.scalars(select(RolePermission))).all())

        parents_map: dict[int, list[str]] = {}
        for link in inherits:
            parent = role_by_id.get(link.parent_role_id)
            if parent is not None:
                parents_map.setdefault(link.role_id, []).append(parent.name)

        perms_map: dict[int, list[RuleRecord]] = {}
        for perm in perms:
            role = role_by_id.get(perm.role_id)
            if role is None or not is_not_expired(perm.expires_at, now):
                continue
            perms_map.setdefault(perm.role_id, []).append(
                RuleRecord(
                    source="role",
                    subject_key=f"role_group:{role.name}",
                    node=perm.node,
                    effect=cast(Effect, perm.effect),
                    role_name=role.name,
                    role_priority=role.priority,
                    expires_at=perm.expires_at,
                    granted_by=perm.granted_by,
                )
            )

        return [
            RoleInfo(
                id=r.id,
                name=r.name,
                description=r.description,
                priority=r.priority,
                parents=sorted(parents_map.get(r.id, [])),
                permissions=sorted(perms_map.get(r.id, []), key=lambda p: p.node),
                created_at=r.created_at,
            )
            for r in roles
        ]

    async def add_role_inheritance(self, child_name: str, parent_name: str) -> None:
        c_name = child_name.strip().lower()
        p_name = parent_name.strip().lower()
        if c_name == p_name:
            raise CyclicInheritanceError(c_name, p_name)

        async with get_session() as session:
            child = await session.scalar(select(PermRole).where(PermRole.name == c_name))
            if child is None:
                raise RoleNotFoundError(c_name)
            parent = await session.scalar(select(PermRole).where(PermRole.name == p_name))
            if parent is None:
                raise RoleNotFoundError(p_name)

            # Verify parent does not already reach child (DAG cycle guard).
            all_links = list((await session.scalars(select(RoleInheritance))).all())
            adj: dict[int, list[int]] = {}
            for link in all_links:
                adj.setdefault(link.role_id, []).append(link.parent_role_id)

            queue: deque[int] = deque([parent.id])
            visited: set[int] = {parent.id}
            while queue:
                cur = queue.popleft()
                if cur == child.id:
                    raise CyclicInheritanceError(c_name, p_name)
                for nxt in adj.get(cur, ()):
                    if nxt not in visited:
                        visited.add(nxt)
                        queue.append(nxt)

            existing = await session.scalar(
                select(RoleInheritance).where(
                    RoleInheritance.role_id == child.id,
                    RoleInheritance.parent_role_id == parent.id,
                )
            )
            if existing is None:
                session.add(RoleInheritance(role_id=child.id, parent_role_id=parent.id))
                await session.commit()
        self._invalidate_cache()
        logger.info(f"[uniperm] added inheritance '{c_name}' -> '{p_name}'")

    async def remove_role_inheritance(self, child_name: str, parent_name: str) -> bool:
        c_name = child_name.strip().lower()
        p_name = parent_name.strip().lower()
        async with get_session() as session:
            child = await session.scalar(select(PermRole).where(PermRole.name == c_name))
            if child is None:
                raise RoleNotFoundError(c_name)
            parent = await session.scalar(select(PermRole).where(PermRole.name == p_name))
            if parent is None:
                raise RoleNotFoundError(p_name)
            res = await session.execute(
                delete(RoleInheritance).where(
                    RoleInheritance.role_id == child.id,
                    RoleInheritance.parent_role_id == parent.id,
                )
            )
            await session.commit()
            removed = bool(res.rowcount)
        if removed:
            self._invalidate_cache()
        return removed

    async def grant_role_permission(
        self,
        role_name: str,
        node: str,
        *,
        effect: Effect = "allow",
        expires_at: datetime | None = None,
        granted_by: str = "",
    ) -> RuleRecord:
        r_name = role_name.strip().lower()
        norm_node = normalize_node(node)
        async with get_session() as session:
            role = await session.scalar(select(PermRole).where(PermRole.name == r_name))
            if role is None:
                raise RoleNotFoundError(r_name)
            row = await session.scalar(
                select(RolePermission).where(
                    RolePermission.role_id == role.id,
                    RolePermission.node == norm_node,
                )
            )
            if row is None:
                row = RolePermission(
                    role_id=role.id,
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
            role_prio = role.priority
            await session.commit()
        self._invalidate_cache()
        logger.info(f"[uniperm] role '{r_name}' {effect} '{norm_node}'")
        return RuleRecord(
            source="role",
            subject_key=f"role_group:{r_name}",
            node=norm_node,
            effect=effect,
            role_name=r_name,
            role_priority=role_prio,
            expires_at=expires_at,
            granted_by=granted_by,
        )

    async def revoke_role_permission(self, role_name: str, node: str) -> bool:
        r_name = role_name.strip().lower()
        norm_node = normalize_node(node)
        async with get_session() as session:
            role = await session.scalar(select(PermRole).where(PermRole.name == r_name))
            if role is None:
                raise RoleNotFoundError(r_name)
            res = await session.execute(
                delete(RolePermission).where(
                    RolePermission.role_id == role.id,
                    RolePermission.node == norm_node,
                )
            )
            await session.commit()
            removed = bool(res.rowcount)
        if removed:
            self._invalidate_cache()
        return removed
