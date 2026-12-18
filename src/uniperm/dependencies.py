"""NoneBot permission checks and post-match guards."""

from collections.abc import Awaitable, Callable
from typing import Annotated

from nonebot.adapters import Bot, Event
from nonebot.internal.params import DependsInner
from nonebot.matcher import Matcher
from nonebot.params import Depends
from nonebot.permission import SUPERUSER, Permission

from .config import plugin_config
from .decision import Decision
from .engine import evaluate
from .nodes import normalize_node
from .subjects import PermContext, resolve_context
from .utils import Effect

DenyHandler = Callable[[PermContext, Decision], Awaitable[str | None]]


async def _bypass(bot: Bot, event: Event) -> bool:
    return plugin_config.uniperm_superuser_bypass and await SUPERUSER(bot, event)


async def _permission_context(bot: Bot, event: Event) -> PermContext | None:
    """None exclusively represents the superuser fast path, never a failed lookup."""
    return None if await _bypass(bot, event) else await resolve_context(bot, event)


_CheckContext = Annotated[PermContext | None, Depends(_permission_context)]


async def _handler_context(bot: Bot, event: Event, ctx: _CheckContext) -> PermContext:
    # A handler explicitly requesting identity needs it even for a superuser.
    return ctx if ctx is not None else await resolve_context(bot, event)


PermCtx = Annotated[PermContext, Depends(_handler_context)]


async def explain(
    bot: Bot,
    event: Event,
    node: str,
    *,
    context: PermContext | None = None,
) -> Decision:
    """Explain a raw permission node, optionally reusing the event context."""
    target = normalize_node(node)
    if await _bypass(bot, event):
        return Decision(
            node=target,
            effect=Effect.ALLOW,
            reason="superuser",
            matched_subject="superuser",
            checked_subjects=("superuser",),
        )
    ctx = context if context is not None else await resolve_context(bot, event)
    return await evaluate(ctx.subjects, target)


def require_perm(node: str) -> Permission:
    """Check silently: NoneBot runs permissions before matching command rules."""
    target = normalize_node(node)

    async def _checker(ctx: _CheckContext) -> bool:
        return ctx is None or (await evaluate(ctx.subjects, target)).allowed

    return Permission(_checker)


def perm_guard(node: str, *, on_deny: DenyHandler | None = None) -> DependsInner:
    """Finish a matched handler on denial, optionally replying through the matcher."""
    target = normalize_node(node)

    async def _guard(matcher: Matcher, ctx: _CheckContext) -> None:
        if ctx is None:
            return
        decision = await evaluate(ctx.subjects, target)
        if not decision.allowed:
            text = await on_deny(ctx, decision) if on_deny else None
            await matcher.finish(text or None)

    return Depends(_guard)
