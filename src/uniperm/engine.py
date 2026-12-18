"""Load active rules and cache decisions for normalized permission nodes."""

from collections.abc import Sequence
from datetime import datetime

from . import store
from .cache import cache
from .config import plugin_config
from .consts import log
from .decision import Decision, decide
from .i18n import Lang
from .nodes import node_default
from .subjects import SubjectEntry
from .utils import ensure_utc, utcnow


async def evaluate(subjects: Sequence[SubjectEntry], node: str, *, now: datetime | None = None) -> Decision:
    """Evaluate a resolved chain. Explicit timestamps bypass the live cache."""
    keys = tuple(entry.key for entry in subjects)
    if now is None:
        cached = cache.get(keys, node)
        if cached is not None:
            return cached

    version = cache.version
    moment = now or utcnow()
    rules = await store.load_rules(keys, now=moment)
    decision = decide(
        subjects,
        rules,
        node,
        node_default=node_default(node),
        default_effect=plugin_config.uniperm_default_effect,
    )
    log("TRACE", Lang.uniperm.log.decision(node=node, effect=decision.effect.value, reason=decision.reason))
    if now is None and version == cache.version:
        valid_until = moment + cache.ttl
        # Losing rules can only expire, never become stronger while the winner is active.
        if decision.matched_rule and decision.matched_rule.expires_at is not None:
            valid_until = min(valid_until, ensure_utc(decision.matched_rule.expires_at))
        cache.set(keys, node, decision, valid_until=valid_until)
    return decision
