from datetime import datetime, timezone

from nonebot import require
from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

require("nonebot_plugin_orm")

from nonebot_plugin_orm import Model


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class PermRole(Model):
    __tablename__ = "uniperm_role"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    description: Mapped[str] = mapped_column(String(256), default="", nullable=False)
    priority: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class RoleInheritance(Model):
    __tablename__ = "uniperm_role_inherit"
    __table_args__ = (
        UniqueConstraint("role_id", "parent_role_id", name="uq_uniperm_role_inherit"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    role_id: Mapped[int] = mapped_column(
        ForeignKey("uniperm_role.id", ondelete="CASCADE"), index=True, nullable=False
    )
    parent_role_id: Mapped[int] = mapped_column(
        ForeignKey("uniperm_role.id", ondelete="CASCADE"), index=True, nullable=False
    )


class RolePermission(Model):
    __tablename__ = "uniperm_role_permission"
    __table_args__ = (
        UniqueConstraint("role_id", "node", name="uq_uniperm_role_perm_node"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    role_id: Mapped[int] = mapped_column(
        ForeignKey("uniperm_role.id", ondelete="CASCADE"), index=True, nullable=False
    )
    node: Mapped[str] = mapped_column(String(128), nullable=False)
    effect: Mapped[str] = mapped_column(String(16), default="allow", nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    granted_by: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class SubjectRole(Model):
    __tablename__ = "uniperm_subject_role"
    __table_args__ = (
        UniqueConstraint("subject_key", "role_id", name="uq_uniperm_subject_role"),
        Index("idx_uniperm_subject_role_key", "subject_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    subject_key: Mapped[str] = mapped_column(String(256), nullable=False)
    role_id: Mapped[int] = mapped_column(
        ForeignKey("uniperm_role.id", ondelete="CASCADE"), index=True, nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    granted_by: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )


class SubjectPermission(Model):
    __tablename__ = "uniperm_subject_permission"
    __table_args__ = (
        UniqueConstraint("subject_key", "node", name="uq_uniperm_subject_perm_node"),
        Index("idx_uniperm_subject_perm_key", "subject_key"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    subject_key: Mapped[str] = mapped_column(String(256), nullable=False)
    node: Mapped[str] = mapped_column(String(128), nullable=False)
    effect: Mapped[str] = mapped_column(String(16), default="allow", nullable=False)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    granted_by: Mapped[str] = mapped_column(String(128), default="", nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utcnow, nullable=False
    )
