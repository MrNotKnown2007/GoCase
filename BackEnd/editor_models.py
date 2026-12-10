"""Модели редактора. Все идентификаторы UUID, совместимые с SQLite/PostgreSQL."""
from uuid import UUID, uuid4
from datetime import datetime, timezone

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text, JSON, UniqueConstraint, Uuid
from sqlalchemy.orm import Mapped, mapped_column
from db import Base


def now():
    return datetime.now(timezone.utc)


class Workspace(Base):
    __tablename__ = 'workspaces'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    owner_id: Mapped[UUID] = mapped_column(ForeignKey('user.id', ondelete='CASCADE'), index=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Membership(Base):
    __tablename__ = 'workspace_memberships'
    __table_args__ = (
        CheckConstraint("role IN ('editor', 'reader')", name="ck_workspace_memberships_role"),
    )
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey('user.id', ondelete='CASCADE'), primary_key=True)
    role: Mapped[str] = mapped_column(String(20))
    accepted: Mapped[bool] = mapped_column(default=False)


class Page(Base):
    __tablename__ = 'pages'
    __table_args__ = (
        CheckConstraint("parent_id IS NULL OR parent_id <> id", name="ck_pages_not_self_parent"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), index=True)
    parent_id: Mapped[UUID | None] = mapped_column(ForeignKey('pages.id', ondelete='CASCADE'), index=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)


class Favorite(Base):
    __tablename__ = 'page_favorites'
    page_id: Mapped[UUID] = mapped_column(ForeignKey('pages.id', ondelete='CASCADE'), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey('user.id', ondelete='CASCADE'), primary_key=True)


class Block(Base):
    __tablename__ = 'page_blocks'
    __table_args__ = (
        CheckConstraint("type IN ('text', 'heading', 'list', 'subpage', 'quote', 'divider', 'link', 'image', 'video', 'audio', 'code', 'file', 'bookmark', 'table')", name="ck_page_blocks_type"),
        CheckConstraint("position >= 0", name="ck_page_blocks_position"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    page_id: Mapped[UUID] = mapped_column(ForeignKey('pages.id', ondelete='CASCADE'), index=True)
    type: Mapped[str] = mapped_column(String(30))
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    position: Mapped[int] = mapped_column(Integer)


class PageTable(Base):
    __tablename__ = 'page_tables'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    block_id: Mapped[UUID] = mapped_column(ForeignKey('page_blocks.id', ondelete='CASCADE'), unique=True)
    name: Mapped[str] = mapped_column(String(200))


class TableColumn(Base):
    __tablename__ = 'table_columns'
    __table_args__ = (
        CheckConstraint("type IN ('text', 'number', 'date', 'select')", name="ck_table_columns_type"),
        CheckConstraint("position >= 0", name="ck_table_columns_position"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    table_id: Mapped[UUID] = mapped_column(ForeignKey('page_tables.id', ondelete='CASCADE'), index=True)
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(20))
    options: Mapped[list] = mapped_column(JSON, default=list)
    position: Mapped[int] = mapped_column(Integer)


class TableRow(Base):
    __tablename__ = 'table_rows'
    __table_args__ = (
        CheckConstraint("position >= 0", name="ck_table_rows_position"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    table_id: Mapped[UUID] = mapped_column(ForeignKey('page_tables.id', ondelete='CASCADE'), index=True)
    position: Mapped[int] = mapped_column(Integer)


class TableCell(Base):
    __tablename__ = 'table_cells'
    row_id: Mapped[UUID] = mapped_column(ForeignKey('table_rows.id', ondelete='CASCADE'), primary_key=True)
    column_id: Mapped[UUID] = mapped_column(ForeignKey('table_columns.id', ondelete='CASCADE'), primary_key=True)
    value: Mapped[object] = mapped_column(JSON, nullable=False)
