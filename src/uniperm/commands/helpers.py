from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from nonebot import logger
from nonebot.exception import MatcherException
from nonebot.matcher import Matcher
from nonebot_plugin_alconna import At

from ..exceptions import InvalidSubjectError, UniPermError
from ..i18n import t
from ..schemas import PermContext
from ..subjects import normalize_subject_key


def resolve_target_subject(raw: Any, ctx: PermContext) -> str:
    """Resolve an @At segment, shortcut ('me' / 'here'), or explicit subject key."""
    scope = ctx.scope or "unknown"
    if isinstance(raw, At):
        return f"user:{scope}:{raw.target}"
    text = str(raw).strip()
    if text == "me":
        if not ctx.user_id:
            raise InvalidSubjectError("me")
        return f"user:{scope}:{ctx.user_id}"
    if text in ("here", "this-group"):
        if not ctx.scene_id:
            raise InvalidSubjectError(text)
        return f"scene:{scope}:{ctx.scene_id}"
    return normalize_subject_key(text)


def format_expiry_suffix(expires_at: datetime | None) -> str:
    if expires_at is None:
        return ""
    return f" (exp={expires_at.strftime('%Y-%m-%d %H:%M UTC')})"


async def run_perm_command(
    matcher: Matcher,
    subcmd: str,
    action: Callable[[], Awaitable[str]],
) -> None:
    try:
        output = await action()
    except MatcherException:
        raise
    except UniPermError as exc:
        logger.warning(f"[uniperm] /perm {subcmd} error code='{exc.code}': {exc}")
        await matcher.finish(t(f"error.{exc.code}", **exc.params))
    await matcher.finish(output)
