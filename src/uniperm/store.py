"""存储层：模块级异步函数，零类封装。

所有写操作在提交后调用 `cache.invalidate()`——这是缓存唯一的失效来源。
"""

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime

from nonebot_plugin_orm import get_session
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from .cache import cache
from .decision import RuleRecord
from .errors import ErrorCode, UniPermError
from .models import PermRole, RoleInheritance, RolePermission, SubjectPermission, SubjectRole
from .nodes import normalize_node
from .subjects import SubjectEntry
from .utils import Effect, earliest, is_expired, utcnow


@dataclass(frozen=True)
class RoleInfo:
    """一个角色的完整视图。"""

    id: int
    name: str
    description: str
    priority: int
    parents: tuple[str, ...]
    permissions: tuple[RuleRecord, ...]
    created_at: datetime


@dataclass(frozen=True)
class SubjectSummary:
    """一个主体的直接规则与已指派角色。"""

    subject_key: str
    roles: tuple[str, ...]
    rules: tuple[RuleRecord, ...]


def _norm_role(name: str) -> str:
    return name.strip().lower()


async def _require_role(session: AsyncSession, name: str) -> PermRole:
    normalized = _norm_role(name)
    role = await session.scalar(select(PermRole).where(PermRole.name == normalized))
    if role is None:
        raise UniPermError(ErrorCode.ROLE_NOT_FOUND, role=normalized)
    return role


async def _inheritance_adjacency(session: AsyncSession) -> dict[int, list[int]]:
    """整张继承图：`role_id -> [parent_role_id, ...]`。全库唯一的继承边读取实现。"""
    graph: dict[int, list[int]] = {}
    for role_id, parent_id in (
        await session.execute(select(RoleInheritance.role_id, RoleInheritance.parent_role_id))
    ).all():
        graph.setdefault(role_id, []).append(parent_id)
    return graph


def _expand(role_id: int, graph: Mapping[int, Sequence[int]]) -> set[int]:
    """从 `role_id` 出发的继承闭包（含自身）。全库唯一的闭包实现。"""
    seen = {role_id}
    stack = [role_id]
    while stack:
        current = stack.pop()
        for parent in graph.get(current, ()):
            if parent not in seen:
                seen.add(parent)
                stack.append(parent)
    return seen


async def create_role(name: str, *, priority: int = 0, description: str = "") -> RoleInfo:
    """新建角色。"""
    normalized = _norm_role(name)
    async with get_session() as session:
        exists = await session.scalar(select(PermRole.id).where(PermRole.name == normalized))
        if exists is not None:
            raise UniPermError(ErrorCode.ROLE_EXISTS, role=normalized)
        role = PermRole(name=normalized, priority=priority, description=description)
        session.add(role)
        # commit 会 expire 所有属性，所以先 flush 拿到默认值再读。
        await session.flush()
        info = RoleInfo(
            id=role.id,
            name=role.name,
            description=role.description,
            priority=role.priority,
            parents=(),
            permissions=(),
            created_at=role.created_at,
        )
        await session.commit()
    cache.invalidate()
    return info


async def delete_role(name: str) -> None:
    """删除角色，并显式级联清掉它的授权、指派与继承边（不留孤儿行）。"""
    async with get_session() as session:
        role = await _require_role(session, name)
        await session.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
        await session.execute(delete(SubjectRole).where(SubjectRole.role_id == role.id))
        await session.execute(
            delete(RoleInheritance).where(
                (RoleInheritance.role_id == role.id) | (RoleInheritance.parent_role_id == role.id)
            )
        )
        await session.delete(role)
        await session.commit()
    cache.invalidate()


async def add_role_inheritance(role: str, parent: str) -> None:
    """让 `role` 继承 `parent`。成环直接报错。"""
    async with get_session() as session:
        child = await _require_role(session, role)
        upper = await _require_role(session, parent)
        if child.id == upper.id:
            raise UniPermError(ErrorCode.CYCLIC_INHERITANCE, child=child.name, parent=upper.name)
        graph = await _inheritance_adjacency(session)
        if child.id in _expand(upper.id, graph):
            raise UniPermError(ErrorCode.CYCLIC_INHERITANCE, child=child.name, parent=upper.name)
        link = await session.scalar(
            select(RoleInheritance).where(
                RoleInheritance.role_id == child.id,
                RoleInheritance.parent_role_id == upper.id,
            )
        )
        if link is None:
            session.add(RoleInheritance(role_id=child.id, parent_role_id=upper.id))
            await session.commit()
    cache.invalidate()


async def remove_role_inheritance(role: str, parent: str) -> None:
    """解除继承关系。"""
    async with get_session() as session:
        child = await _require_role(session, role)
        upper = await _require_role(session, parent)
        await session.execute(
            delete(RoleInheritance).where(
                RoleInheritance.role_id == child.id,
                RoleInheritance.parent_role_id == upper.id,
            )
        )
        await session.commit()
    cache.invalidate()


async def grant_role_permission(
    role: str,
    node: str,
    *,
    effect: Effect = Effect.ALLOW,
    expires_at: datetime | None = None,
) -> RuleRecord:
    """在角色上授权节点（同一角色同一节点为 upsert）。"""
    normalized = normalize_node(node)
    async with get_session() as session:
        target = await _require_role(session, role)
        row = await session.scalar(
            select(RolePermission).where(
                RolePermission.role_id == target.id, RolePermission.node == normalized
            )
        )
        if row is None:
            row = RolePermission(
                role_id=target.id, node=normalized, effect=effect, expires_at=expires_at
            )
            session.add(row)
        else:
            row.effect = effect
            row.expires_at = expires_at
        await session.flush()
        record = RuleRecord(
            subject_key=f"role:{target.name}",
            node=row.node,
            effect=row.effect,
            source="role",
            role_name=target.name,
            role_priority=target.priority,
            expires_at=row.expires_at,
        )
        await session.commit()
    cache.invalidate()
    return record


async def revoke_role_permission(role: str, node: str) -> None:
    """撤销角色上的节点授权。"""
    normalized = normalize_node(node)
    async with get_session() as session:
        target = await _require_role(session, role)
        await session.execute(
            delete(RolePermission).where(
                RolePermission.role_id == target.id, RolePermission.node == normalized
            )
        )
        await session.commit()
    cache.invalidate()


async def assign_role(
    subject_key: str, role: str, *, expires_at: datetime | None = None
) -> str:
    """把角色指派给主体（同一主体同一角色为 upsert）。返回归一后的角色名。"""
    entry = SubjectEntry.parse(subject_key)
    async with get_session() as session:
        target = await _require_role(session, role)
        row = await session.scalar(
            select(SubjectRole).where(
                SubjectRole.subject_key == entry.key, SubjectRole.role_id == target.id
            )
        )
        if row is None:
            session.add(
                SubjectRole(subject_key=entry.key, role_id=target.id, expires_at=expires_at)
            )
        else:
            row.expires_at = expires_at
        name = target.name
        await session.commit()
    cache.invalidate()
    return name


async def unassign_role(subject_key: str, role: str) -> str:
    """解除主体的角色指派。返回归一后的角色名。"""
    entry = SubjectEntry.parse(subject_key)
    async with get_session() as session:
        target = await _require_role(session, role)
        await session.execute(
            delete(SubjectRole).where(
                SubjectRole.subject_key == entry.key, SubjectRole.role_id == target.id
            )
        )
        name = target.name
        await session.commit()
    cache.invalidate()
    return name


async def grant_subject(
    subject_key: str,
    node: str,
    *,
    effect: Effect = Effect.ALLOW,
    expires_at: datetime | None = None,
) -> RuleRecord:
    """直接给主体授权节点（同一主体同一节点为 upsert）。"""
    entry = SubjectEntry.parse(subject_key)
    normalized = normalize_node(node)
    async with get_session() as session:
        row = await session.scalar(
            select(SubjectPermission).where(
                SubjectPermission.subject_key == entry.key, SubjectPermission.node == normalized
            )
        )
        if row is None:
            row = SubjectPermission(
                subject_key=entry.key, node=normalized, effect=effect, expires_at=expires_at
            )
            session.add(row)
        else:
            row.effect = effect
            row.expires_at = expires_at
        await session.flush()
        record = RuleRecord(
            subject_key=row.subject_key,
            node=row.node,
            effect=row.effect,
            source="direct",
            expires_at=row.expires_at,
        )
        await session.commit()
    cache.invalidate()
    return record


async def revoke_subject(subject_key: str, node: str) -> None:
    """撤销主体的直接授权。"""
    entry = SubjectEntry.parse(subject_key)
    normalized = normalize_node(node)
    async with get_session() as session:
        await session.execute(
            delete(SubjectPermission).where(
                SubjectPermission.subject_key == entry.key, SubjectPermission.node == normalized
            )
        )
        await session.commit()
    cache.invalidate()


async def list_roles() -> list[RoleInfo]:
    """列出全部角色（含父角色名与角色自身授权）。"""
    async with get_session() as session:
        roles = list((await session.scalars(select(PermRole).order_by(PermRole.name))).all())
        if not roles:
            return []
        by_id = {role.id: role for role in roles}
        graph = await _inheritance_adjacency(session)
        perms = list((await session.scalars(select(RolePermission))).all())

    perms_by_role: dict[int, list[RuleRecord]] = {}
    for perm in perms:
        role = by_id.get(perm.role_id)
        if role is None:
            continue
        perms_by_role.setdefault(role.id, []).append(
            RuleRecord(
                subject_key=f"role:{role.name}",
                node=perm.node,
                effect=perm.effect,
                source="role",
                role_name=role.name,
                role_priority=role.priority,
                expires_at=perm.expires_at,
            )
        )

    infos: list[RoleInfo] = []
    for role in roles:
        parents = tuple(
            sorted(by_id[pid].name for pid in graph.get(role.id, ()) if pid in by_id)
        )
        infos.append(
            RoleInfo(
                id=role.id,
                name=role.name,
                description=role.description,
                priority=role.priority,
                parents=parents,
                permissions=tuple(sorted(perms_by_role.get(role.id, ()), key=lambda r: r.node)),
                created_at=role.created_at,
            )
        )
    return infos


async def list_rules(subject_key: str) -> list[RuleRecord]:
    """一个主体的直接授权（不含经角色继承的规则）。"""
    entry = SubjectEntry.parse(subject_key)
    async with get_session() as session:
        rows = list(
            (
                await session.scalars(
                    select(SubjectPermission)
                    .where(SubjectPermission.subject_key == entry.key)
                    .order_by(SubjectPermission.node)
                )
            ).all()
        )
    return [
        RuleRecord(
            subject_key=row.subject_key,
            node=row.node,
            effect=row.effect,
            source="direct",
            expires_at=row.expires_at,
        )
        for row in rows
    ]


async def subject_summary(subject_key: str) -> SubjectSummary:
    """一个主体的直接规则 + 已指派角色名（按名称排序）。"""
    entry = SubjectEntry.parse(subject_key)
    rules = await list_rules(entry.key)
    async with get_session() as session:
        rows = (
            await session.execute(
                select(PermRole.name, SubjectRole.expires_at)
                .join(SubjectRole, SubjectRole.role_id == PermRole.id)
                .where(SubjectRole.subject_key == entry.key)
            )
        ).all()
    roles = sorted(name for name, expires_at in rows if not is_expired(expires_at, utcnow()))
    return SubjectSummary(subject_key=entry.key, roles=tuple(roles), rules=tuple(rules))


async def load_rules(
    subject_keys: Iterable[str], *, now: datetime
) -> dict[str, list[RuleRecord]]:
    """一次性装载一批主体的全部规则：直接授权 + 角色闭包授权。

    角色继承图只展开一次；角色指派与角色授权的过期时间取最早者写进 `RuleRecord`，
    因此缓存钳制不需要再回头看 `SubjectRole`。
    """
    keys = list(dict.fromkeys(subject_keys))
    result: dict[str, list[RuleRecord]] = {}
    if not keys:
        return result

    async with get_session() as session:
        for row in (
            await session.scalars(
                select(SubjectPermission).where(SubjectPermission.subject_key.in_(keys))
            )
        ).all():
            if is_expired(row.expires_at, now):
                continue
            result.setdefault(row.subject_key, []).append(
                RuleRecord(
                    subject_key=row.subject_key,
                    node=row.node,
                    effect=row.effect,
                    source="direct",
                    expires_at=row.expires_at,
                )
            )

        links = [
            link
            for link in (
                await session.scalars(select(SubjectRole).where(SubjectRole.subject_key.in_(keys)))
            ).all()
            if not is_expired(link.expires_at, now)
        ]
        if not links:
            return result

        graph = await _inheritance_adjacency(session)
        closures = {link.id: _expand(link.role_id, graph) for link in links}
        role_ids = set().union(*closures.values())
        if not role_ids:
            return result

        roles = {
            role.id: role
            for role in (
                await session.scalars(select(PermRole).where(PermRole.id.in_(role_ids)))
            ).all()
        }
        perms_by_role: dict[int, list[RolePermission]] = {}
        for perm in (
            await session.scalars(
                select(RolePermission).where(RolePermission.role_id.in_(role_ids))
            )
        ).all():
            if not is_expired(perm.expires_at, now):
                perms_by_role.setdefault(perm.role_id, []).append(perm)

    for link in links:
        records: list[RuleRecord] = []
        for role_id in closures[link.id]:
            role = roles.get(role_id)
            if role is None:
                continue
            for perm in perms_by_role.get(role_id, ()):
                records.append(
                    RuleRecord(
                        subject_key=link.subject_key,
                        node=perm.node,
                        effect=perm.effect,
                        source="role",
                        role_name=role.name,
                        role_priority=role.priority,
                        expires_at=earliest(link.expires_at, perm.expires_at),
                    )
                )
        if records:
            result.setdefault(link.subject_key, []).extend(records)
    return result
