"""Cache lifetime, LRU eviction and invalidation."""

from datetime import timedelta

from uniperm import Decision, Effect, NodeSpec, SubjectEntry, declare, grant_subject, revoke_subject, store
from uniperm.cache import DecisionCache, cache
from uniperm.engine import evaluate
from uniperm.utils import utcnow


def _decision(node: str = "kb.write", allowed: bool = True) -> Decision:
    return Decision(
        node=node,
        effect=Effect.ALLOW if allowed else Effect.DENY,
        reason="default",
    )


def _cache(ttl: int = 300, max_entries: int = 3) -> DecisionCache:
    return DecisionCache(ttl_seconds=ttl, max_entries=max_entries)


def test_miss_returns_none():
    assert _cache().get(["user:qq:1"], "kb.write") is None


def test_hit_returns_same_decision():
    cache = _cache()
    decision = _decision()
    cache.set(["user:qq:1"], "kb.write", decision, valid_until=utcnow() + timedelta(seconds=60))
    assert cache.get(["user:qq:1"], "kb.write") is decision


def test_expired_entry_is_dropped():
    cache = _cache()
    cache.set(["user:qq:1"], "kb.write", _decision(), valid_until=utcnow() - timedelta(seconds=1))
    assert cache.get(["user:qq:1"], "kb.write") is None


def test_valid_until_clamps_ttl(monkeypatch):
    """The absolute deadline takes precedence over a longer TTL."""
    cache = _cache(ttl=3600)
    now = utcnow()
    monkeypatch.setattr("uniperm.cache.utcnow", lambda: now)
    soon = now + timedelta(seconds=1)
    cache.set(["user:qq:1"], "kb.write", _decision(), valid_until=soon)
    assert cache.get(["user:qq:1"], "kb.write") is not None
    now = soon
    assert cache.get(["user:qq:1"], "kb.write") is None


def test_invalidate_clears_everything():
    cache = _cache()
    cache.set(["user:qq:1"], "kb.write", _decision(), valid_until=utcnow() + timedelta(seconds=60))
    cache.invalidate()
    assert cache.get(["user:qq:1"], "kb.write") is None


def test_lru_evicts_oldest():
    cache = _cache(max_entries=2)
    future = utcnow() + timedelta(seconds=60)
    cache.set(["a"], "n", _decision("n"), valid_until=future)
    cache.set(["b"], "n", _decision("n"), valid_until=future)
    cache.get(["a"], "n")
    cache.set(["c"], "n", _decision("n"), valid_until=future)
    assert cache.get(["b"], "n") is None
    assert cache.get(["a"], "n") is not None
    assert cache.get(["c"], "n") is not None


def test_zero_ttl_disables_cache():
    cache = _cache(ttl=0)
    cache.set(["a"], "n", _decision(), valid_until=utcnow() + timedelta(seconds=60))
    assert cache.get(["a"], "n") is None


def test_zero_capacity_disables_cache():
    cache = _cache(max_entries=0)
    cache.set(["a"], "n", _decision(), valid_until=utcnow() + timedelta(seconds=60))
    assert cache.get(["a"], "n") is None


def test_key_includes_node_and_chain():
    cache = _cache()
    future = utcnow() + timedelta(seconds=60)
    cache.set(["a"], "n1", _decision("n1"), valid_until=future)
    assert cache.get(["a"], "n2") is None
    assert cache.get(["b"], "n1") is None


def test_ttl_property():
    assert _cache(ttl=120).ttl == timedelta(seconds=120)


async def test_revocation_during_read_does_not_repopulate_cache(monkeypatch):
    subjects = (SubjectEntry.parse("default"),)
    await grant_subject("default", "kb.read")
    load = store.load_rules

    async def revoke_after_read(keys, *, now):
        rules = await load(keys, now=now)
        await revoke_subject("default", "kb.read")
        return rules

    with monkeypatch.context() as patch:
        patch.setattr(store, "load_rules", revoke_after_read)
        await evaluate(subjects, "kb.read")
    assert cache.get(["default"], "kb.read") is None
    assert not (await evaluate(subjects, "kb.read")).allowed


async def test_late_node_default_invalidates_fallback():
    subjects = (SubjectEntry.parse("default"),)
    node = "tests.late_default"
    assert not (await evaluate(subjects, node)).allowed
    declare(NodeSpec(node, Effect.ALLOW))
    assert (await evaluate(subjects, node)).allowed


async def test_only_winner_expiry_limits_cache(monkeypatch):
    now = utcnow()
    monkeypatch.setattr("uniperm.cache.utcnow", lambda: now)
    monkeypatch.setattr("uniperm.engine.utcnow", lambda: now)
    subjects = (SubjectEntry.parse("default"),)
    await grant_subject("default", "kb.*", effect=Effect.DENY, expires_at=now + timedelta(seconds=1))
    await grant_subject("default", "kb.read", expires_at=now + timedelta(seconds=2))
    first = await evaluate(subjects, "kb.read")
    assert first.allowed
    now += timedelta(seconds=1)
    assert await evaluate(subjects, "kb.read") is first
    now += timedelta(seconds=1)
    assert not (await evaluate(subjects, "kb.read")).allowed
