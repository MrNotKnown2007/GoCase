"""Модели редактора. Все идентификаторы UUID, совместимые с SQLite/PostgreSQL."""
from uuid import UUID, uuid4
from datetime import datetime, timezone

from sqlalchemy import BigInteger, false, text, CheckConstraint, DateTime, ForeignKey, ForeignKeyConstraint, Index, Integer, String, Text, JSON, UniqueConstraint, Uuid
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
        Index("ix_workspace_memberships_user_accepted", "user_id", "accepted"),
        CheckConstraint("role IN ('editor', 'reader')", name="ck_workspace_memberships_role"),
    )
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey('user.id', ondelete='CASCADE'), primary_key=True)
    role: Mapped[str] = mapped_column(String(20))
    accepted: Mapped[bool] = mapped_column(default=False)


class Page(Base):
    __tablename__ = 'pages'
    __table_args__ = (
        Index("ix_pages_workspace_created_id", "workspace_id", "created_at", "id"),
        Index("ix_pages_workspace_deleted_at", "workspace_id", "deleted_at"),
        Index("ix_pages_deletion_batch_id", "deletion_batch_id"),
        CheckConstraint("parent_id IS NULL OR parent_id <> id", name="ck_pages_not_self_parent"),
        UniqueConstraint("id", "workspace_id", name="uq_pages_id_workspace"),
        ForeignKeyConstraint(["parent_id", "workspace_id"], ["pages.id", "pages.workspace_id"], name="fk_pages_parent_workspace", ondelete="CASCADE"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    workspace_id: Mapped[UUID] = mapped_column(ForeignKey('workspaces.id', ondelete='CASCADE'))
    parent_id: Mapped[UUID | None] = mapped_column(Uuid, index=True)
    title: Mapped[str] = mapped_column(String(200))
    content: Mapped[str] = mapped_column(Text, default='')
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, onupdate=now)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    deletion_batch_id: Mapped[UUID | None] = mapped_column(Uuid, nullable=True)
    is_private: Mapped[bool] = mapped_column(default=False, server_default=false())


class PageGrant(Base):
    __tablename__ = 'page_grants'
    __table_args__ = (
        CheckConstraint("role IN ('editor', 'reader')", name='ck_page_grants_role'),
        Index('ix_page_grants_user_id', 'user_id'),
    )
    page_id: Mapped[UUID] = mapped_column(ForeignKey('pages.id', ondelete='CASCADE'), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey('user.id', ondelete='CASCADE'), primary_key=True)
    role: Mapped[str] = mapped_column(String(20))


class PageVisit(Base):
    __tablename__ = 'page_visits'
    __table_args__ = (Index('ix_page_visits_user_opened_at', 'user_id', 'opened_at'),)
    user_id: Mapped[UUID] = mapped_column(ForeignKey('user.id', ondelete='CASCADE'), primary_key=True)
    page_id: Mapped[UUID] = mapped_column(ForeignKey('pages.id', ondelete='CASCADE'), primary_key=True)
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class Favorite(Base):
    __tablename__ = 'page_favorites'
    __table_args__ = (
        Index("ix_page_favorites_user_id", "user_id"),
    )
    page_id: Mapped[UUID] = mapped_column(ForeignKey('pages.id', ondelete='CASCADE'), primary_key=True)
    user_id: Mapped[UUID] = mapped_column(ForeignKey('user.id', ondelete='CASCADE'), primary_key=True)


class Block(Base):
    __tablename__ = 'page_blocks'
    __table_args__ = (
        Index("ix_page_blocks_page_position_id", "page_id", "position", "id"),
        CheckConstraint("type IN ('text', 'heading', 'list', 'subpage', 'quote', 'divider', 'link', 'image', 'video', 'audio', 'code', 'file', 'bookmark', 'table')", name="ck_page_blocks_type"),
        CheckConstraint("position >= 0", name="ck_page_blocks_position"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    page_id: Mapped[UUID] = mapped_column(ForeignKey('pages.id', ondelete='CASCADE'))
    type: Mapped[str] = mapped_column(String(30))
    content: Mapped[dict] = mapped_column(JSON, default=dict)
    position: Mapped[int] = mapped_column(Integer)


class PageTable(Base):
    __tablename__ = 'page_tables'
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    block_id: Mapped[UUID] = mapped_column(ForeignKey('page_blocks.id', ondelete='CASCADE'), unique=True)
    name: Mapped[str] = mapped_column(String(200))
    appearance: Mapped[dict] = mapped_column(JSON, default=dict, server_default=text("'{}'"))


class TableColumn(Base):
    __tablename__ = 'table_columns'
    __table_args__ = (
        Index("ix_table_columns_table_position_id", "table_id", "position", "id"),
        CheckConstraint("type IN ('text', 'number', 'date', 'select')", name="ck_table_columns_type"),
        CheckConstraint("position >= 0", name="ck_table_columns_position"),
        UniqueConstraint("id", "table_id", name="uq_table_columns_id_table"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    table_id: Mapped[UUID] = mapped_column(ForeignKey('page_tables.id', ondelete='CASCADE'))
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[str] = mapped_column(String(20))
    options: Mapped[list] = mapped_column(JSON, default=list)
    position: Mapped[int] = mapped_column(Integer)


class TableRow(Base):
    __tablename__ = 'table_rows'
    __table_args__ = (
        Index("ix_table_rows_table_position_id", "table_id", "position", "id"),
        CheckConstraint("position >= 0", name="ck_table_rows_position"),
        UniqueConstraint("id", "table_id", name="uq_table_rows_id_table"),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    table_id: Mapped[UUID] = mapped_column(ForeignKey('page_tables.id', ondelete='CASCADE'))
    position: Mapped[int] = mapped_column(Integer)


class TableCell(Base):
    __tablename__ = 'table_cells'
    __table_args__ = (
        Index("ix_table_cells_column_table", "column_id", "table_id"),
        ForeignKeyConstraint(["row_id", "table_id"], ["table_rows.id", "table_rows.table_id"], name="fk_table_cells_row_table", ondelete="CASCADE"),
        ForeignKeyConstraint(["column_id", "table_id"], ["table_columns.id", "table_columns.table_id"], name="fk_table_cells_column_table", ondelete="CASCADE"),
    )
    row_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    column_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    table_id: Mapped[UUID] = mapped_column(Uuid, index=True)
    value: Mapped[object] = mapped_column(JSON, nullable=False)


class StoredFile(Base):
    __tablename__ = "files"

    __table_args__ = (
        UniqueConstraint("block_id", name="uq_files_block_id"),
        UniqueConstraint("storage_key", name="uq_files_storage_key"),
        CheckConstraint(
            "size_bytes >= 0", name="ck_files_size_bytes"
        ),
        CheckConstraint(
            "length(trim(original_name)) > 0",
            name="ck_files_original_name"
        ),
        CheckConstraint(
            "length(trim(storage_key)) > 0",
            name="ck_files_storage_key"
        ),
        CheckConstraint(
            "length(trim(mime_type)) > 0",
            name="ck_files_mime_type"
        ),
    )

    id: Mapped[UUID] = mapped_column(
        Uuid, primary_key=True, default=uuid4
    )
    block_id: Mapped[UUID] = mapped_column(
        ForeignKey("page_blocks.id", ondelete="CASCADE")
    )
    uploaded_by: Mapped[UUID | None] = mapped_column(
        ForeignKey("user.id", ondelete="SET NULL"),
        index=True
    )
    original_name: Mapped[str] = mapped_column(String(255))
    storage_key: Mapped[str] = mapped_column(String(255))
    mime_type: Mapped[str] = mapped_column(String(255))
    size_bytes: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=now
    )


class FileActivity(Base):
    """Personal lists for uploaded file metadata; binary storage is separate."""
    __tablename__ = 'file_activity'
    __table_args__ = (Index('ix_file_activity_user_opened_at', 'user_id', 'opened_at'),)
    user_id: Mapped[UUID] = mapped_column(ForeignKey('user.id', ondelete='CASCADE'), primary_key=True)
    file_id: Mapped[UUID] = mapped_column(ForeignKey('files.id', ondelete='CASCADE'), primary_key=True)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    favorite: Mapped[bool] = mapped_column(default=False)

class PageVersion(Base):
    """Immutable snapshot of a page's own content."""
    __tablename__ = 'page_versions'
    __table_args__ = (
        UniqueConstraint('page_id', 'number', name='uq_page_versions_page_number'),
        CheckConstraint('number >= 1', name='ck_page_versions_number'),
    )
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    page_id: Mapped[UUID] = mapped_column(ForeignKey('pages.id', ondelete='CASCADE'))
    number: Mapped[int] = mapped_column(Integer)
    author_id: Mapped[UUID | None] = mapped_column(ForeignKey('user.id', ondelete='SET NULL'))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    action: Mapped[str] = mapped_column(String(30))
    snapshot: Mapped[dict] = mapped_column(JSON)


class VersionFile(Base):
    """References to immutable binary objects retained by a page version."""
    __tablename__ = 'page_version_files'
    version_id: Mapped[UUID] = mapped_column(ForeignKey('page_versions.id', ondelete='CASCADE'), primary_key=True)
    file_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True)
    storage_key: Mapped[str] = mapped_column(String(255), index=True)
