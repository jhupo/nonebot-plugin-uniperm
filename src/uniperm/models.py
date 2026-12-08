"""ORM 模型：五张表，无外键约束，级联删除由 store 显式处理。"""

from datetime import datetime

from nonebot_plugin_orm import Model
from sqlalchemy import DateTime, Enum, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .utils import Effect, utcnow

# 落库值取 `Effect` 的 value（allow/deny），与历史数据一致；不用 PG 原生枚举，
# 免得迁移时还要管类型创建/删除。
EFFECT_TYPE = Enum(
    Effect,
    values_callable=lambda enum: [member.value for member in enum],
    native_enum=False,
    length=16,
    name="uniperm_effect",
)


class PermRole(Model):
    """角色。"""

    __tablename__ = "uniperm_role"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    description: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class RoleInheritance(Model):
    """角色继承边：`role_id` 继承 `parent_role_id`。"""

    __tablename__ = "uniperm_role_inherit"
    __table_args__ = (
        UniqueConstraint("role_id", "parent_role_id", name="uq_uniperm_role_inherit"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    role_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    parent_role_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)


class RolePermission(Model):
    """角色上的节点授权。"""

    __tablename__ = "uniperm_role_permission"
    __table_args__ = (
        UniqueConstraint("role_id", "node", name="uq_uniperm_role_perm_node"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    role_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    node: Mapped[str] = mapped_column(String(128), nullable=False)
    effect: Mapped[Effect] = mapped_column(EFFECT_TYPE, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SubjectRole(Model):
    """主体 -> 角色指派。"""

    __tablename__ = "uniperm_subject_role"
    __table_args__ = (
        UniqueConstraint("subject_key", "role_id", name="uq_uniperm_subject_role"),
        Index("idx_uniperm_subject_role_key", "subject_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    subject_key: Mapped[str] = mapped_column(String(256), nullable=False)
    role_id: Mapped[int] = mapped_column(Integer, index=True, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class SubjectPermission(Model):
    """直接挂在主体上的节点授权。"""

    __tablename__ = "uniperm_subject_permission"
    __table_args__ = (
        UniqueConstraint("subject_key", "node", name="uq_uniperm_subject_perm_node"),
        Index("idx_uniperm_subject_perm_key", "subject_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    subject_key: Mapped[str] = mapped_column(String(256), nullable=False)
    node: Mapped[str] = mapped_column(String(128), nullable=False)
    effect: Mapped[Effect] = mapped_column(EFFECT_TYPE, nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
