"""Role inheritance, cascading deletion and expiry."""

import asyncio
from datetime import timedelta

import pytest

from uniperm import (
    Effect,
    UniPermError,
    add_role_inheritance,
    assign_role,
    create_role,
    delete_role,
    grant_role_permission,
    grant_subject,
    list_roles,
    list_rules,
    remove_role_inheritance,
    revoke_subject,
    store,
    subject_summary,
    unassign_role,
)
from uniperm.errors import ErrorCode
from uniperm.utils import utcnow

USER = "user:qq:20002"
OTHER = "user:qq:20003"


async def test_create_role_and_list():
    await create_role("Admin", priority=10, description="管理员")
    roles = await list_roles()
    assert [role.name for role in roles] == ["admin"]
    assert roles[0].priority == 10
    assert roles[0].description == "管理员"


async def test_create_duplicate_role_raises():
    await create_role("admin")
    with pytest.raises(UniPermError) as exc:
        await create_role("ADMIN")
    assert exc.value.code is ErrorCode.ROLE_EXISTS


async def test_role_not_found():
    with pytest.raises(UniPermError) as exc:
        await grant_role_permission("ghost", "kb.write")
    assert exc.value.code is ErrorCode.ROLE_NOT_FOUND


async def test_grant_and_load_direct_rules():
    await grant_subject(USER, "kb.write", effect=Effect.ALLOW)
    rules = await store.load_rules([USER], now=utcnow())
    assert [rule.node for rule in rules[USER]] == ["kb.write"]
    assert rules[USER][0].source == "direct"


async def test_grant_subject_validates_subject_key():
    with pytest.raises(UniPermError) as exc:
        await grant_subject("@bob", "kb.write")
    assert exc.value.code is ErrorCode.INVALID_SUBJECT


async def test_grant_subject_validates_node():
    with pytest.raises(UniPermError) as exc:
        await grant_subject(USER, "kb..write")
    assert exc.value.code is ErrorCode.INVALID_NODE


async def test_grant_is_upsert():
    await grant_subject(USER, "kb.write", effect=Effect.ALLOW)
    await grant_subject(USER, "kb.write", effect=Effect.DENY)
    rules = await list_rules(USER)
    assert len(rules) == 1
    assert rules[0].effect is Effect.DENY


async def test_revoke_subject():
    await grant_subject(USER, "kb.write")
    await revoke_subject(USER, "kb.write")
    assert await list_rules(USER) == []


async def test_role_closure_expands_inheritance():
    await create_role("base")
    await create_role("admin")
    await add_role_inheritance("admin", "base")
    await grant_role_permission("base", "kb.write")
    await assign_role(USER, "admin")

    rules = await store.load_rules([USER], now=utcnow())
    assert [rule.role_name for rule in rules[USER]] == ["base"]


async def test_role_closure_is_transitive():
    await create_role("a")
    await create_role("b")
    await create_role("c")
    await add_role_inheritance("c", "b")
    await add_role_inheritance("b", "a")
    await grant_role_permission("a", "kb.write")
    await assign_role(USER, "c")

    rules = await store.load_rules([USER], now=utcnow())
    assert [rule.role_name for rule in rules[USER]] == ["a"]


async def test_cycle_detection():
    await create_role("a")
    await create_role("b")
    await add_role_inheritance("b", "a")
    with pytest.raises(UniPermError) as exc:
        await add_role_inheritance("a", "b")
    assert exc.value.code is ErrorCode.CYCLIC_INHERITANCE


async def test_self_inheritance_is_cycle():
    await create_role("a")
    with pytest.raises(UniPermError) as exc:
        await add_role_inheritance("a", "a")
    assert exc.value.code is ErrorCode.CYCLIC_INHERITANCE


async def test_remove_inheritance():
    await create_role("a")
    await create_role("b")
    await add_role_inheritance("b", "a")
    await grant_role_permission("a", "kb.write")
    await assign_role(USER, "b")
    await remove_role_inheritance("b", "a")
    rules = await store.load_rules([USER], now=utcnow())
    assert USER not in rules


async def test_delete_role_leaves_no_orphans():
    await create_role("base")
    await create_role("admin")
    await add_role_inheritance("admin", "base")
    await grant_role_permission("base", "kb.write")
    await assign_role(USER, "admin")
    await assign_role(OTHER, "base")

    await delete_role("base")

    roles = await list_roles()
    assert [role.name for role in roles] == ["admin"]
    assert roles[0].parents == ()
    assert roles[0].permissions == ()
    assert (await subject_summary(USER)).roles == ("admin",)
    assert (await subject_summary(OTHER)).roles == ()
    assert await store.load_rules([USER, OTHER], now=utcnow()) == {}


async def test_expired_direct_rule_is_not_loaded():
    await grant_subject(USER, "kb.write", expires_at=utcnow() - timedelta(minutes=1))
    assert await store.load_rules([USER], now=utcnow()) == {}


async def test_expired_role_assignment_is_not_loaded():
    await create_role("admin")
    await grant_role_permission("admin", "kb.write")
    await assign_role(USER, "admin", expires_at=utcnow() - timedelta(minutes=1))
    assert await store.load_rules([USER], now=utcnow()) == {}


async def test_expired_role_permission_is_not_loaded():
    await create_role("admin")
    await grant_role_permission("admin", "kb.write", expires_at=utcnow() - timedelta(minutes=1))
    await assign_role(USER, "admin")
    assert await store.load_rules([USER], now=utcnow()) == {}


async def test_role_rule_expiry_is_earliest_of_link_and_permission():
    await create_role("admin")
    link_exp = utcnow() + timedelta(minutes=1)
    perm_exp = utcnow() + timedelta(hours=1)
    await grant_role_permission("admin", "kb.write", expires_at=perm_exp)
    await assign_role(USER, "admin", expires_at=link_exp)
    rules = await store.load_rules([USER], now=utcnow())
    assert rules[USER][0].expires_at == link_exp


async def test_subject_summary_reports_roles_and_rules():
    await create_role("admin")
    await assign_role(USER, "admin")
    await grant_subject(USER, "kb.write")
    summary = await subject_summary(USER)
    assert summary.subject_key == USER
    assert summary.roles == ("admin",)
    assert [rule.node for rule in summary.rules] == ["kb.write"]


async def test_assign_role_returns_normalized_name():
    await create_role("admin")
    assert await assign_role(USER, " ADMIN ") == "admin"
    assert await unassign_role(USER, "ADMIN") == "admin"


async def test_load_rules_isolated_per_subject():
    await grant_subject(USER, "kb.write")
    rules = await store.load_rules([USER, OTHER], now=utcnow())
    assert set(rules) == {USER}


async def test_load_rules_empty_keys():
    assert await store.load_rules([], now=utcnow()) == {}


async def test_opposite_edges_cannot_commit_a_cycle():
    await create_role("left")
    await create_role("right")
    results = await asyncio.gather(
        add_role_inheritance("left", "right"),
        add_role_inheritance("right", "left"),
        return_exceptions=True,
    )
    assert results.count(None) == 1
    error = next(result for result in results if result is not None)
    assert isinstance(error, UniPermError) and error.code is ErrorCode.CYCLIC_INHERITANCE
    assert sum(len(role.parents) for role in await list_roles()) == 1


async def test_concurrent_delete_does_not_leave_assignments():
    await create_role("old")
    deleted, assigned = await asyncio.gather(delete_role("old"), assign_role(USER, "old"), return_exceptions=True)
    assert deleted is None
    if assigned != "old":
        assert isinstance(assigned, UniPermError) and assigned.code is ErrorCode.ROLE_NOT_FOUND
    await create_role("new")
    assert not (await subject_summary(USER)).roles


async def test_expiry_boundary_and_naive_utc():
    now = utcnow()
    await grant_subject(USER, "kb.write", expires_at=now.replace(tzinfo=None))
    assert USER in await store.load_rules([USER], now=now - timedelta(seconds=1))
    assert await store.load_rules([USER], now=now) == {}


async def test_committed_changes_logged_once_and_escaped(monkeypatch):
    from uniperm.cache import cache

    messages = []
    monkeypatch.setattr(store, "log", lambda level, text: messages.append((level, text, cache.version)))
    version = cache.version
    subject = "user:qq:<red>alice"
    expiry = utcnow() + timedelta(hours=1)
    await grant_subject(subject, "test.read", expires_at=expiry)
    await grant_subject(subject, "test.read", expires_at=expiry)
    await revoke_subject(subject, "test.read")
    await revoke_subject(subject, "test.read")
    assert len(messages) == 2
    assert messages[0][2] > version
    assert all(level == "INFO" and r"\<red>alice" in text for level, text, _ in messages)


async def test_failed_commit_not_logged(monkeypatch):
    from sqlalchemy.ext.asyncio import AsyncSession

    async def fail(self):
        raise RuntimeError("commit failed")

    messages = []
    monkeypatch.setattr(AsyncSession, "commit", fail)
    monkeypatch.setattr(store, "log", lambda level, text: messages.append(text))
    with pytest.raises(RuntimeError, match="commit failed"):
        await grant_subject(USER, "test.write")
    assert not messages
    assert not await list_rules(USER)


async def test_log_failure_cannot_undo_committed_grant(monkeypatch):
    def fail(*args):
        raise RuntimeError("unavailable log sink")

    monkeypatch.setattr(store, "log", fail)
    await grant_subject(USER, "test.read")
    assert [rule.node for rule in await list_rules(USER)] == ["test.read"]
