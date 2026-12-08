"""依赖注入：`require_perm` / `perm_guard` / `explain` 与 `PermCtx`。"""

from collections.abc import Awaitable, Callable
from typing import Annotated

from nonebot import logger
from nonebot.adapters import Bot, Event
from nonebot.internal.matcher import Matcher
from nonebot.params import Depends
from nonebot.permission import SUPERUSER, Permission

from .config import plugin_config
from .decision import Decision
from .engine import evaluate
from .nodes import normalize_node
from .subjects import PermContext, resolve_context
from .utils import Effect

# 拒绝文案完全由业务方提供；uniperm 不内置任何文案。
DenyHandler = Callable[[PermContext, Decision], Awaitable[str | None]]

PermCtx = Annotated[PermContext, Depends(resolve_context)]


async def explain(
    bot: Bot,
    event: Event,
    node: str,
    *,
    context: PermContext | None = None,
) -> Decision:
    """唯一判定出口：superuser 旁路 + 主体链判定。

    `context` 可由调用方传入以复用已解析的上下文。
    """
    target = normalize_node(node)
    if plugin_config.uniperm_superuser_bypass and await SUPERUSER(bot, event):
        return Decision(
            node=target,
            allowed=True,
            effect=Effect.ALLOW,
            reason="superuser",
            matched_subject="superuser",
            checked_subjects=("superuser",),
        )
    ctx = context if context is not None else await resolve_context(bot, event)
    return await evaluate([entry.key for entry in ctx.subjects], target)


async def _reject(
    bot: Bot,
    event: Event,
    ctx: PermContext,
    decision: Decision,
    on_deny: DenyHandler | None,
) -> None:
    """记录拒绝并把文案交给业务方的 `on_deny`。"""
    logger.debug(
        f"[uniperm] 拒绝 node={decision.node} subject={decision.matched_subject} "
        f"reason={decision.reason} effect={decision.effect}"
    )
    if on_deny is None:
        return
    try:
        text = await on_deny(ctx, decision)
    except Exception as exc:
        logger.warning(f"[uniperm] on_deny 回调异常: {exc!r}")
        return
    if text:
        try:
            await bot.send(event, text)
        except Exception as exc:
            logger.warning(f"[uniperm] 发送拒绝文案失败: {exc!r}")


def require_perm(node: str, *, on_deny: DenyHandler | None = None) -> Permission:
    """返回一个 nonebot `Permission`。

    被拒绝时若 `on_deny` 返回字符串，会尝试通过 `bot.send` 发出；返回 `None` 则静默。
    """
    target = normalize_node(node)

    async def _checker(bot: Bot, event: Event) -> bool:
        ctx = await resolve_context(bot, event)
        decision = await explain(bot, event, target, context=ctx)
        if decision.allowed:
            return True
        await _reject(bot, event, ctx, decision, on_deny)
        return False

    return Permission(_checker)


def perm_guard(node: str, *, on_deny: DenyHandler | None = None) -> Depends:
    """返回一个可直接当 `handle()` 参数的 `Depends`：拒绝时 `matcher.finish()`。"""
    target = normalize_node(node)

    async def _guard(bot: Bot, event: Event, matcher: Matcher) -> None:
        ctx = await resolve_context(bot, event)
        decision = await explain(bot, event, target, context=ctx)
        if decision.allowed:
            return
        await _reject(bot, event, ctx, decision, on_deny)
        await matcher.finish()

    return Depends(_guard)
