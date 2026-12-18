"""Process-local LRU cache for permission decisions."""

from __future__ import annotations

from collections import OrderedDict
from collections.abc import Iterable
from datetime import datetime, timedelta
from typing import TYPE_CHECKING

from .config import plugin_config
from .utils import utcnow

if TYPE_CHECKING:
    from .decision import Decision

CacheKey = tuple[tuple[str, ...], str]


class DecisionCache:
    """Advance the version on invalidation to fence in-flight reads."""

    def __init__(self, *, ttl_seconds: int, max_entries: int) -> None:
        self._ttl = timedelta(seconds=ttl_seconds)
        self._max_entries = max_entries
        self.version = 0
        self._entries: OrderedDict[CacheKey, tuple[datetime, Decision]] = OrderedDict()

    @property
    def ttl(self) -> timedelta:
        return self._ttl

    def get(self, subject_keys: Iterable[str], node: str) -> Decision | None:
        if not self._ttl or not self._max_entries:
            return None
        key = (tuple(subject_keys), node)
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
        if not self._ttl or not self._max_entries:
            return
        key = (tuple(subject_keys), node)
        self._entries[key] = (valid_until, decision)
        self._entries.move_to_end(key)
        while len(self._entries) > self._max_entries:
            self._entries.popitem(last=False)

    def invalidate(self) -> None:
        self.version += 1
        self._entries.clear()


cache = DecisionCache(
    ttl_seconds=plugin_config.uniperm_cache_ttl_seconds,
    max_entries=plugin_config.uniperm_cache_max_entries,
)
