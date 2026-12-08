"""uniperm 的单一异常类型。

所有可预期的失败都抛 `UniPermError(code, **params)`：
- `code` 决定 i18n 键（`error.<code>`）；
- `params` 是该 code 固定的占位符键集合，命令层直接喂给 `t()`。

不再有异常子类树——没有任何调用方按类型 `except`，子类只被用来取 i18n 键。
"""

from enum import StrEnum


class ErrorCode(StrEnum):
    """错误码，同时就是 i18n 键 `error.<code>`。"""

    INVALID_NODE = "invalid_node"
    INVALID_SUBJECT = "invalid_subject"
    INVALID_DURATION = "invalid_duration"
    ROLE_NOT_FOUND = "role_not_found"
    ROLE_EXISTS = "role_already_exists"
    CYCLIC_INHERITANCE = "cyclic_inheritance"
    NODE_CONFLICT = "node_conflict"
    INTERNAL = "internal_error"


class UniPermError(Exception):
    """uniperm 唯一的异常类型。"""

    def __init__(self, code: ErrorCode, **params: object) -> None:
        self.code = code
        self.params = params
        super().__init__(f"{code.value} {params}" if params else code.value)
