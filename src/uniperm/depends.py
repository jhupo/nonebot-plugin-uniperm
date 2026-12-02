from typing import Annotated, Any

from nonebot import logger
from nonebot.adapters import Bot, Event
from nonebot.matcher import Matcher
from nonebot.params import Depends
from nonebot.permission import SUPERUSER, Permission

from .config import plugin_config
from .i18n import t
from .registry import normalize_node
from .schemas import EvalResult, PermContext
from .services import uniperm_service
from .subjects import resolve_perm_context


async def _get_perm_context(bot: Bot, event: Event) -> PermContext:
    return await resolve_perm_context(bot, event)


PermCtx = Annotated[PermContext, Depends(_get_perm_context)]


async def explain_perm(
    bot: Bot,
    event: Event,
    node: str,
    *,
    context: PermContext | None = None,
) -> EvalResult:
    """Evaluate a permission node for (bot, event) and return a full explainable trace."""
    norm_node = normalize_node(node)
    if plugin_config.uniperm_superuser_bypass and await SUPERUSER(bot, event):
        return EvalResult(
            node=norm_node,
            allowed=True,
            effect="allow",
            reason="superuser_bypass",
            matched_subject="superuser",
            checked_subjects=["superuser"],
        )

    ctx = context or await resolve_perm_context(bot, event)
    subject_keys = [entry.key for entry in ctx.subjects]
    return await uniperm_service.evaluate(subject_keys, norm_node)


async def check_perm(bot: Bot, event: Event, node: str) -> bool:
    """Boolean permission check suitable for programmatic checks inside handlers or tools."""
    result = await explain_perm(bot, event, node)
    return result.allowed


def require_perm(node: str, *, deny_reply: bool | None = None) -> Permission:
    """Create a standard NoneBot2 Permission checking the given permission node."""
    norm_node = normalize_node(node)

    async def _checker(bot: Bot, event: Event) -> bool:
        result = await explain_perm(bot, event, norm_node)
        if result.allowed:
            return True
        logger.debug(
            f"[uniperm] denied node='{norm_node}' reason='{result.reason}' "
            f"subjects={result.checked_subjects}"
        )
        should_reply = plugin_config.uniperm_deny_reply if deny_reply is None else deny_reply
        if should_reply:
            try:
                await bot.send(event, t("reply.denied", node=norm_node))
            except Exception as exc:
                logger.warning(f"[uniperm] failed to send deny reply: {exc}")
        return False

    return Permission(_checker)


def perm_guard(node: str, *, deny_reply: bool | None = None) -> Any:
    """Create a parameterless handler guard for AlconnaMatcher.assign or matcher handlers."""
    norm_node = normalize_node(node)

    async def _guard(bot: Bot, event: Event, matcher: Matcher) -> None:
        result = await explain_perm(bot, event, norm_node)
        if result.allowed:
            return
        logger.debug(
            f"[uniperm] denied node='{norm_node}' reason='{result.reason}' "
            f"subjects={result.checked_subjects}"
        )
        should_reply = plugin_config.uniperm_deny_reply if deny_reply is None else deny_reply
        if should_reply:
            await matcher.finish(t("reply.denied", node=norm_node))
        await matcher.finish()

    return Depends(_guard)
