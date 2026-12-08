"""判定缓存：唯一有状态的类，全库共用一个实例。"""

from collections import OrderedDict
from collections.abc import Iterable
from datetime import datetime, timedelta

from .config import plugin_config
from .decision import Decision
from .utils import utcnow

CacheKey = tuple[int, tuple[str, ...], str]


class DecisionCache:
    """带有效期的 LRU 判定缓存。

    条目的有效期由调用方给出（`min(ttl, 相关规则里最早的 expires_at)`），因此
    「规则过期导致结论变化」不会因为缓存而漏判；任何写操作调用 `invalidate()`。
    """

    def __init__(self, *, ttl_seconds: int, max_entries: int) -> None:
        self._ttl = timedelta(seconds=max(0, ttl_seconds))
        self._max_entries = max(0, max_entries)
        self._version = 0
        self._entries: OrderedDict[CacheKey, tuple[datetime, Decision]] = OrderedDict()

    @property
    def ttl(self) -> timedelta:
        """缓存条目的最长存活时间。"""
        return self._ttl

    def get(self, subject_keys: Iterable[str], node: str) -> Decision | None:
        """取缓存；未命中或已失效返回 `None`。"""
        if not self._ttl or not self._max_entries:
            return None
        key = self._key(subject_keys, node)
        entry = self._entries.get(key)
        if entry is None:
            return None
        valid_until, decision = entry
        if utcnow() >= valid_until:
            del self._entries[key]
            return None
        self._entries.move_to_end(key)
        return decision

    def set(
        self,
        subject_keys: Iterable[str],
        node: str,
        decision: Decision,
        *,
        valid_until: datetime,
    ) -> None:
        """写入缓存。`valid_until` 是绝对 UTC 时刻。"""
        if not self._ttl or not self._max_entries:
            return
        key = self._key(subject_keys, node)
        self._entries[key] = (valid_until, decision)
        self._entries.move_to_end(key)
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)

    def invalidate(self) -> None:
        """任何写操作后调用：bump 版本号并清空。"""
        self._version += 1
        self._entries.clear()

    def _key(self, subject_keys: Iterable[str], node: str) -> CacheKey:
        return (self._version, tuple(subject_keys), node)


cache = DecisionCache(
    ttl_seconds=plugin_config.uniperm_cache_ttl_seconds,
    max_entries=plugin_config.uniperm_cache_max_entries,
)
