from enum import Enum
from typing import Any, cast

from nonebot.adapters import Bot, Event
from nonebot.adapters import Message as BaseMessage
from nonebot.adapters import MessageSegment as BaseMessageSegment
from nonebot_plugin_alconna.uniseg.builder import MessageBuilder, build
from nonebot_plugin_alconna.uniseg.constraint import SupportAdapter, SupportScope
from nonebot_plugin_alconna.uniseg.exporter import MessageExporter, Target, export
from nonebot_plugin_alconna.uniseg.loader import BaseLoader
from nonebot_plugin_alconna.uniseg.segment import (
    At,
    AtAll,
    Audio,
    File,
    Image,
    Text,
    Video,
)


class _DingTalkAdapter(str, Enum):
    dingtalk = "dingtalk"


def _load_dingtalk_message_classes() -> tuple[type[Any], type[Any]]:
    try:
        from nonebot.adapters.dingtalk.message import Message, MessageSegment

        return Message, MessageSegment
    except Exception:
        pass

    class _FallbackSegment(BaseMessageSegment["_FallbackMessage"]):
        @classmethod
        def get_message_class(cls) -> type["_FallbackMessage"]:
            return _FallbackMessage

        def __str__(self) -> str:
            return str(self.data.get("text", "")) if self.type == "text" else f"[{self.type}]"

        def is_text(self) -> bool:
            return self.type == "text"

        @staticmethod
        def text(text: str) -> "_FallbackSegment":
            return _FallbackSegment("text", {"text": text})

        @staticmethod
        def at(user_id: str | None = None, *, is_all: bool = False) -> "_FallbackSegment":
            return _FallbackSegment("at", {"user_id": user_id, "is_all": is_all})

        @staticmethod
        def image(source: Any, *, name: str | None = None) -> "_FallbackSegment":
            return _FallbackSegment("image", {"source": source, "name": name})

        @staticmethod
        def file(source: Any, *, name: str | None = None) -> "_FallbackSegment":
            return _FallbackSegment("file", {"source": source, "name": name})

    class _FallbackMessage(BaseMessage[_FallbackSegment]):
        @classmethod
        def get_segment_class(cls) -> type[_FallbackSegment]:
            return _FallbackSegment

        @staticmethod
        def _construct(msg: str):
            yield _FallbackSegment.text(msg)

    return _FallbackMessage, _FallbackSegment


class DingTalkMessageBuilder(MessageBuilder):
    @classmethod
    def get_adapter(cls) -> SupportAdapter:
        return cast(SupportAdapter, _DingTalkAdapter.dingtalk)

    @build("text")
    def text(self, seg: BaseMessageSegment) -> Text:
        return Text(str(seg.data.get("text", "")))

    @build("markdown")
    def markdown(self, seg: BaseMessageSegment) -> Text:
        return Text(str(seg.data.get("text", "")))

    @build("at")
    def at(self, seg: BaseMessageSegment) -> At | AtAll | None:
        if seg.data.get("is_all"):
            return AtAll()
        uid = seg.data.get("user_id")
        if isinstance(uid, str) and uid:
            return At("user", uid)
        return None

    @build("image")
    def image(self, seg: BaseMessageSegment) -> Image:
        return Image(
            id=seg.data.get("download_code") or seg.data.get("media_id"),
            url=seg.data.get("url"),
            name=seg.data.get("name") or "image.png",
        )

    @build("file")
    def file(self, seg: BaseMessageSegment) -> File:
        return File(
            id=seg.data.get("download_code") or seg.data.get("media_id"),
            name=seg.data.get("name") or "file.bin",
        )

    @build("audio")
    def audio(self, seg: BaseMessageSegment) -> Audio:
        return Audio(
            id=seg.data.get("download_code"),
            name=seg.data.get("name") or "audio",
        )

    @build("video")
    def video(self, seg: BaseMessageSegment) -> Video:
        return Video(
            id=seg.data.get("download_code"),
            name=seg.data.get("name") or "video",
        )


class DingTalkMessageExporter(MessageExporter[Any]):
    def get_message_type(self) -> type[Any]:
        msg_cls, _ = _load_dingtalk_message_classes()
        return msg_cls

    @classmethod
    def get_adapter(cls) -> SupportAdapter:
        return cast(SupportAdapter, _DingTalkAdapter.dingtalk)

    def get_target(self, event: Event, bot: Bot | None = None) -> Target:
        conv = getattr(event, "conversation", None)
        sender = getattr(event, "sender", None)
        if conv is not None:
            kind = str(getattr(conv, "kind", "unknown") or "unknown").lower()
            if kind == "private":
                uid = str(
                    getattr(sender, "staff_id", None)
                    or getattr(sender, "id", None)
                    or event.get_user_id()
                )
                return Target(
                    uid,
                    private=True,
                    adapter=self.get_adapter(),
                    self_id=bot.self_id if bot else None,
                    scope=SupportScope.ding,
                )
            cid = str(getattr(conv, "id", None) or "")
            if cid:
                return Target(
                    cid,
                    adapter=self.get_adapter(),
                    self_id=bot.self_id if bot else None,
                    scope=SupportScope.ding,
                )
        return Target(
            event.get_user_id(),
            private=True,
            adapter=self.get_adapter(),
            self_id=bot.self_id if bot else None,
            scope=SupportScope.ding,
        )

    def get_message_id(self, event: Event) -> str:
        msg_id = getattr(event, "msg_id", None)
        if msg_id:
            return str(msg_id)
        try:
            return event.get_session_id()
        except Exception:
            return str(id(event))

    @export
    async def text(self, seg: Text, bot: Bot | None) -> Any:
        _, seg_cls = _load_dingtalk_message_classes()
        return seg_cls.text(seg.text)

    @export
    async def at(self, seg: At, bot: Bot | None) -> Any:
        _, seg_cls = _load_dingtalk_message_classes()
        return seg_cls.at(seg.target)

    @export
    async def at_all(self, seg: AtAll, bot: Bot | None) -> Any:
        _, seg_cls = _load_dingtalk_message_classes()
        return seg_cls.at(is_all=True)

    @export
    async def image(self, seg: Image, bot: Bot | None) -> Any:
        _, seg_cls = _load_dingtalk_message_classes()
        source: Any = seg.raw or seg.path or seg.url or seg.id
        if source is None:
            raise ValueError("DingTalk image segment requires raw, path, url, or id.")
        return seg_cls.image(source, name=seg.name)

    @export
    async def file(self, seg: File, bot: Bot | None) -> Any:
        _, seg_cls = _load_dingtalk_message_classes()
        source: Any = seg.raw or seg.path or seg.id
        if source is None:
            raise ValueError("DingTalk file segment requires raw, path, or id.")
        return seg_cls.file(source, name=seg.name)

    async def send_to(self, target: Target | Event, bot: Bot, message: Any, **kwargs: Any) -> Any:
        if isinstance(target, Event):
            return await bot.send(target, message, **kwargs)
        if target.private:
            return await bot.call_api(
                "send_message",
                user_ids=[target.id],
                msg_key="sampleText",
                msg_param={"content": str(message)},
            )
        return await bot.call_api(
            "send_message",
            group_id=target.id,
            msg_key="sampleText",
            msg_param={"content": str(message)},
        )


class Loader(BaseLoader):
    def get_adapter(self) -> SupportAdapter:
        return cast(SupportAdapter, _DingTalkAdapter.dingtalk)

    def get_builder(self) -> MessageBuilder:
        return DingTalkMessageBuilder()

    def get_exporter(self) -> MessageExporter[Any]:
        return DingTalkMessageExporter()


def register_dingtalk_uniseg() -> None:
    """Ensure the dingtalk uniseg loader is registered even if loaded after uniseg."""
    from nonebot_plugin_alconna.uniseg import adapters as uniseg_adapters

    key = _DingTalkAdapter.dingtalk.value
    if key not in uniseg_adapters.loaders:
        uniseg_adapters.loaders[key] = Loader()
    if key not in uniseg_adapters.BUILDER_MAPPING:
        uniseg_adapters.BUILDER_MAPPING[key] = uniseg_adapters.loaders[key].get_builder()
    if key not in uniseg_adapters.EXPORTER_MAPPING:
        uniseg_adapters.EXPORTER_MAPPING[key] = uniseg_adapters.loaders[key].get_exporter()


__all__ = [
    "DingTalkMessageBuilder",
    "DingTalkMessageExporter",
    "Loader",
    "register_dingtalk_uniseg",
]
