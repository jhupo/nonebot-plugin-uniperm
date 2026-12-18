"""Persist grants and load active rules, including inherited permissions."""

from collections.abc import AsyncIterator, Iterable, Mapping, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from datetime import datetime

from nonebot import logger
from nonebot.utils import escape_tag
from nonebot_plugin_orm import get_session
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession
from tarina.lang.model import LangItem

from .cache import cache
from .consts import log
from .decision import RuleRecord
from .errors import ErrorCode, UniPermError
from .i18n import Lang
from .models import PermRole, RoleInheritance, RolePermission, SubjectPermission, SubjectRole
from .nodes import normalize_node
from .subjects import SubjectEntry
from .utils import Effect, earliest, ensure_utc, is_expired, utcnow


@dataclass(frozen=True)
class RoleInfo:
    """Role metadata, direct parents and permissions."""

    id: int
    name: str
    description: str
    priority: int
    parents: tuple[str, ...]
    permissions: tuple[RuleRecord, ...]
    created_at: datetime


@dataclass(frozen=True)
class SubjectSummary:
    """Direct rules and assigned roles for one subject."""

    subject_key: str
    roles: tuple[str, ...]
    rules: tuple[RuleRecord, ...]


@logger.catch
def _log_change(template: LangItem, **fields: object) -> None:
    """Logging must not turn a committed write into a failed API call."""
    message = template(**fields).replace("\r", r"\r").replace("\n", r"\n")
    log("INFO", escape_tag(message))


def _expiry(value: datetime | None) -> datetime | None:
    # SQLite returns naive UTC timestamps even for timezone-aware columns.
    return ensure_utc(value) if value is not None else None


def _norm_role(name: str) -> str:
    return name.strip().lower()


@asynccontextmanager
async def _write_session(*, lock_graph: bool = False) -> AsyncIterator[AsyncSession]:
    """Acquire locks before reading, and invalidate immediately after commit."""
    async with get_session() as session:
        if session.get_bind().dialect.name == "sqlite":
            # SQLite ignores FOR UPDATE. Reserve the writer before checking invariants.
            await session.execute(text("BEGIN IMMEDIATE"))
        elif lock_graph:
            # Even disjoint new edges can complete the same cycle.
            await session.execute(select(PermRole.id).order_by(PermRole.id).with_for_update())
        yield session
        await session.commit()
        cache.invalidate()


async def _require_role(session: AsyncSession, name: str) -> PermRole:
    normalized = _norm_role(name)
    role = await session.scalar(select(PermRole).where(PermRole.name == normalized).with_for_update())
    if role is None:
        raise UniPermError(ErrorCode.ROLE_NOT_FOUND, role=normalized)
    return role


async def _inheritance_adjacency(session: AsyncSession) -> dict[int, list[int]]:
    """Load child-to-parent edges."""
    graph: dict[int, list[int]] = {}
    for role_id, parent_id in (
        await session.execute(select(RoleInheritance.role_id, RoleInheritance.parent_role_id))
    ).all():
        graph.setdefault(role_id, []).append(parent_id)
    return graph


def _expand(role_id: int, graph: Mapping[int, Sequence[int]]) -> set[int]:
    """Return all reachable ancestors, including the starting role."""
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
    """Create a uniquely named role."""
    normalized = _norm_role(name)
    async with _write_session() as session:
        exists = await session.scalar(select(PermRole.id).where(PermRole.name == normalized))
        if exists is not None:
            raise UniPermError(ErrorCode.ROLE_EXISTS, role=normalized)
        role = PermRole(name=normalized, priority=priority, description=description)
        session.add(role)
        # Flush to read generated values before commit expires attributes.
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
    _log_change(Lang.uniperm.log.created, role=normalized, priority=priority)
    return info


async def delete_role(name: str) -> None:
    """Delete a role together with its grants, assignments and inheritance edges."""
    async with _write_session() as session:
        role = await _require_role(session, name)
        await session.execute(delete(RolePermission).where(RolePermission.role_id == role.id))
        await session.execute(delete(SubjectRole).where(SubjectRole.role_id == role.id))
        await session.execute(
            delete(RoleInheritance).where(
                (RoleInheritance.role_id == role.id) | (RoleInheritance.parent_role_id == role.id)
            )
        )
        await session.delete(role)
    _log_change(Lang.uniperm.log.deleted, role=_norm_role(name))


async def add_role_inheritance(role: str, parent: str) -> None:
    """Add an inheritance edge unless it would create a cycle."""
    async with _write_session(lock_graph=True) as session:
        child = await _require_role(session, role)
        upper = await _require_role(session, parent)
        graph = await _inheritance_adjacency(session)
        if child.id in _expand(upper.id, graph):
            raise UniPermError(ErrorCode.CYCLIC_INHERITANCE, child=child.name, parent=upper.name)
        if upper.id in graph.get(child.id, ()):
            return
        session.add(RoleInheritance(role_id=child.id, parent_role_id=upper.id))
    _log_change(Lang.uniperm.log.inherited, child=_norm_role(role), parent=_norm_role(parent))


async def remove_role_inheritance(role: str, parent: str) -> None:
    """Remove a direct inheritance edge."""
    async with _write_session(lock_graph=True) as session:
        child = await _require_role(session, role)
        upper = await _require_role(session, parent)
        result = await session.execute(
            delete(RoleInheritance).where(
                RoleInheritance.role_id == child.id,
                RoleInheritance.parent_role_id == upper.id,
            )
        )
    if result.rowcount > 0:
        _log_change(Lang.uniperm.log.uninherit, child=_norm_role(role), parent=_norm_role(parent))


async def grant_role_permission(
    role: str,
    node: str,
    *,
    effect: Effect = Effect.ALLOW,
    expires_at: datetime | None = None,
) -> RuleRecord:
    """Set a role permission, replacing any previous rule on the same node."""
    normalized = normalize_node(node)
    expires_at = _expiry(expires_at)
    async with _write_session() as session:
        target = await _require_role(session, role)
        row = await session.scalar(
            select(RolePermission).where(RolePermission.role_id == target.id, RolePermission.node == normalized)
        )
        changed = row is None or row.effect != effect or _expiry(row.expires_at) != expires_at
        if row is None:
            row = RolePermission(role_id=target.id, node=normalized, effect=effect, expires_at=expires_at)
            session.add(row)
        elif changed:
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
    if changed:
        _log_change(
            Lang.uniperm.log.granted,
            subject=record.subject_key,
            node=record.node,
            effect=record.effect.value,
            expiry=record.expires_at,
        )
    return record


async def revoke_role_permission(role: str, node: str) -> None:
    """Remove a role permission."""
    normalized = normalize_node(node)
    async with _write_session() as session:
        target = await _require_role(session, role)
        result = await session.execute(
            delete(RolePermission).where(RolePermission.role_id == target.id, RolePermission.node == normalized)
        )
    if result.rowcount > 0:
        _log_change(Lang.uniperm.log.revoked, subject=f"role:{_norm_role(role)}", node=normalized)


async def assign_role(subject_key: str, role: str, *, expires_at: datetime | None = None) -> str:
    """Assign a role and return its normalized name."""
    entry = SubjectEntry.parse(subject_key)
    expires_at = _expiry(expires_at)
    async with _write_session() as session:
        target = await _require_role(session, role)
        row = await session.scalar(
            select(SubjectRole).where(SubjectRole.subject_key == entry.key, SubjectRole.role_id == target.id)
        )
        changed = row is None or _expiry(row.expires_at) != expires_at
        if row is None:
            session.add(SubjectRole(subject_key=entry.key, role_id=target.id, expires_at=expires_at))
        elif changed:
            row.expires_at = expires_at
        name = target.name
    if changed:
        _log_change(Lang.uniperm.log.assigned, subject=entry.key, role=name, expiry=expires_at)
    return name


async def unassign_role(subject_key: str, role: str) -> str:
    """Remove a role assignment and return the normalized role name."""
    entry = SubjectEntry.parse(subject_key)
    async with _write_session() as session:
        target = await _require_role(session, role)
        result = await session.execute(
            delete(SubjectRole).where(SubjectRole.subject_key == entry.key, SubjectRole.role_id == target.id)
        )
        name = target.name
    if result.rowcount > 0:
        _log_change(Lang.uniperm.log.unassigned, subject=entry.key, role=name)
    return name


async def grant_subject(
    subject_key: str,
    node: str,
    *,
    effect: Effect = Effect.ALLOW,
    expires_at: datetime | None = None,
) -> RuleRecord:
    """Set a direct rule for a subject and node."""
    entry = SubjectEntry.parse(subject_key)
    normalized = normalize_node(node)
    expires_at = _expiry(expires_at)
    async with _write_session() as session:
        row = await session.scalar(
            select(SubjectPermission).where(
                SubjectPermission.subject_key == entry.key, SubjectPermission.node == normalized
            )
        )
        changed = row is None or row.effect != effect or _expiry(row.expires_at) != expires_at
        if row is None:
            row = SubjectPermission(subject_key=entry.key, node=normalized, effect=effect, expires_at=expires_at)
            session.add(row)
        elif changed:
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
    if changed:
        _log_change(
            Lang.uniperm.log.granted,
            subject=record.subject_key,
            node=record.node,
            effect=record.effect.value,
            expiry=record.expires_at,
        )
    return record


async def revoke_subject(subject_key: str, node: str) -> None:
    """Remove a direct subject permission."""
    entry = SubjectEntry.parse(subject_key)
    normalized = normalize_node(node)
    async with _write_session() as session:
        result = await session.execute(
            delete(SubjectPermission).where(
                SubjectPermission.subject_key == entry.key, SubjectPermission.node == normalized
            )
        )
    if result.rowcount > 0:
        _log_change(Lang.uniperm.log.revoked, subject=entry.key, node=normalized)


async def list_roles() -> list[RoleInfo]:
    """List roles with their own rules and parent names."""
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
        parents = tuple(sorted(by_id[pid].name for pid in graph.get(role.id, ()) if pid in by_id))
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
    """List direct rules, excluding inherited permissions."""
    entry = SubjectEntry.parse(subject_key)
    async with get_session() as session:
        return await _direct_rules(session, entry.key)


async def _direct_rules(session: AsyncSession, key: str) -> list[RuleRecord]:
    rows = await session.scalars(
        select(SubjectPermission).where(SubjectPermission.subject_key == key).order_by(SubjectPermission.node)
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
    """List direct rules and active role assignments in name order."""
    entry = SubjectEntry.parse(subject_key)
    async with get_session() as session:
        rules = await _direct_rules(session, entry.key)
        rows = (
            await session.execute(
                select(PermRole.name, SubjectRole.expires_at)
                .join(SubjectRole, SubjectRole.role_id == PermRole.id)
                .where(SubjectRole.subject_key == entry.key)
            )
        ).all()
    now = utcnow()
    roles = sorted(name for name, expires_at in rows if not is_expired(expires_at, now))
    return SubjectSummary(subject_key=entry.key, roles=tuple(roles), rules=tuple(rules))


async def load_rules(subject_keys: Iterable[str], *, now: datetime) -> dict[str, list[RuleRecord]]:
    """Load active rules. Role rules expire with the assignment or grant, whichever ends first."""
    keys = list(dict.fromkeys(subject_keys))
    result: dict[str, list[RuleRecord]] = {}
    if not keys:
        return result

    async with get_session() as session:
        for row in (
            await session.scalars(select(SubjectPermission).where(SubjectPermission.subject_key.in_(keys)))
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
            for link in (await session.scalars(select(SubjectRole).where(SubjectRole.subject_key.in_(keys)))).all()
            if not is_expired(link.expires_at, now)
        ]
        if not links:
            return result

        graph = await _inheritance_adjacency(session)
        closures = {role_id: _expand(role_id, graph) for role_id in {link.role_id for link in links}}
        role_ids = set().union(*closures.values())

        roles = {
            role.id: role for role in (await session.scalars(select(PermRole).where(PermRole.id.in_(role_ids)))).all()
        }
        perms_by_role: dict[int, list[RolePermission]] = {}
        for perm in (await session.scalars(select(RolePermission).where(RolePermission.role_id.in_(role_ids)))).all():
            if not is_expired(perm.expires_at, now):
                perms_by_role.setdefault(perm.role_id, []).append(perm)

    for link in links:
        records: list[RuleRecord] = []
        for role_id in closures[link.role_id]:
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
