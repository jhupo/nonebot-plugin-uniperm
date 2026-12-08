"""缓存：有效期钳制、LRU 与失效。"""

from datetime import timedelta

from uniperm import Decision, Effect
from uniperm.cache import DecisionCache
from uniperm.utils import utcnow


def _decision(node: str = "kb.write", allowed: bool = True) -> Decision:
    return Decision(
        node=node,
        allowed=allowed,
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


def test_valid_until_clamps_ttl():
    """`valid_until` 早于 ttl 时以 `valid_until` 为准。"""
    cache = _cache(ttl=3600)
    soon = utcnow() + timedelta(milliseconds=1)
    cache.set(["user:qq:1"], "kb.write", _decision(), valid_until=soon)
    assert cache.get(["user:qq:1"], "kb.write") is not None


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
    cache.get(["a"], "n")  # a 变成最近使用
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
