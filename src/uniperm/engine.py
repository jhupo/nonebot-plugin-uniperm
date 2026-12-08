"""判定引擎：装载规则 -> 纯函数判定 -> 缓存。"""

from collections.abc import Iterable
from datetime import datetime

from . import store
from .cache import cache
from .config import plugin_config
from .decision import Decision, decide, earliest_expiry
from .nodes import normalize_node
from .subjects import SubjectEntry
from .utils import ensure_utc, utcnow


async def evaluate(
    subject_keys: Iterable[str],
    node: str,
    *,
    now: datetime | None = None,
) -> Decision:
    """判定 `subject_keys` 这条主体链对 `node` 的权限。

    传入 `now` 时跳过缓存（测试与回溯用）；否则走缓存。
    """
    target = normalize_node(node)
    keys = tuple(dict.fromkeys(key.strip() for key in subject_keys if key.strip()))
    if not keys:
        keys = ("default",)

    if now is None:
        cached = cache.get(keys, target)
        if cached is not None:
            return cached

    moment = now or utcnow()
    chain = tuple(SubjectEntry.parse(key) for key in keys)
    rules = await store.load_rules(keys, now=moment)
    decision = decide(
        chain,
        rules,
        target,
        now=moment,
        default_effect=plugin_config.uniperm_default_effect,
    )

    if now is None:
        valid_until = moment + cache.ttl
        expiry = earliest_expiry(chain, rules, target, now=moment)
        if expiry is not None:
            valid_until = min(valid_until, ensure_utc(expiry))
        cache.set(keys, target, decision, valid_until=valid_until)
    return decision
