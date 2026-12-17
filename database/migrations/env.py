import asyncio

from alembic import context
from alembic.autogenerate import compare_metadata
from alembic.util import CommandError
from sqlalchemy import CheckConstraint, Column, DateTime, ForeignKey, ForeignKeyConstraint, Index, JSON, MetaData, String, Table, Text, Uuid, UniqueConstraint, pool
from sqlalchemy.ext.asyncio import create_async_engine

import editor_models
from db import Base, DATABASE_URL


def run_migrations_offline():
    context.configure(
        url=DATABASE_URL,
        target_metadata=Base.metadata,
        literal_binds=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations(connection):
    context.configure(connection=connection, target_metadata=Base.metadata)
    with context.begin_transaction():
        if context.get_x_argument(as_dictionary=True).get("verify_baseline") == "true":
            migration_context = context.get_context()
            if migration_context.get_current_heads():
                raise CommandError("This database is already versioned. Use alembic upgrade head.")
            # The unversioned schema must match revision 0001, not the latest
            # ORM metadata (which now also contains auth_sessions from 0002).
            baseline = MetaData()
            for table in Base.metadata.sorted_tables:
                if table.name not in {"auth_sessions", "table_cells", "files", "page_visits", "file_activity", "page_grants", "pages", "page_versions", "page_version_files", "page_tables"}:
                    table.to_metadata(baseline)
            Table(
                "page_tables", baseline,
                Column("id", Uuid(), primary_key=True),
                Column("block_id", Uuid(), ForeignKey("page_blocks.id", ondelete="CASCADE"), nullable=False),
                Column("name", String(200), nullable=False),
                UniqueConstraint("block_id"),
            )
            # Revision 0004 replaced the page's original parent FK and added
            # composite keys to pages, rows and columns. Reconstruct the
            # original 0001 constraints for legacy PostgreSQL baseline checks.
            added_constraints = {
                "uq_pages_id_workspace", "fk_pages_parent_workspace",
                "uq_table_columns_id_table", "uq_table_rows_id_table",
            }
            for table in baseline.tables.values():
                for constraint in list(table.constraints):
                    if isinstance(constraint, CheckConstraint) or constraint.name in added_constraints:
                        table.constraints.remove(constraint)
            # Reconstruct revision 0001 directly: later search columns must not
            # be included in the comparison with an unversioned legacy DB.
            pages = Table(
                "pages", baseline,
                Column("id", Uuid(), primary_key=True),
                Column("workspace_id", Uuid(), ForeignKey("workspaces.id", ondelete="CASCADE"), nullable=False),
                Column("parent_id", Uuid(), ForeignKey("pages.id", ondelete="CASCADE"), nullable=True),
                Column("title", String(200), nullable=False),
                Column("content", Text(), nullable=False),
                Column("created_at", DateTime(timezone=True), nullable=False),
                Column("updated_at", DateTime(timezone=True), nullable=False),
            )
            Index("ix_pages_parent_id", pages.c.parent_id)
            Table(
                "table_cells", baseline,
                Column("row_id", Uuid(), ForeignKey("table_rows.id", ondelete="CASCADE"), primary_key=True),
                Column("column_id", Uuid(), ForeignKey("table_columns.id", ondelete="CASCADE"), primary_key=True),
                Column("value", JSON(), nullable=False),
            )
            # Revision 0005 adds indexes and replaces four single-column ones.
            new_indexes = {
                "ix_workspace_memberships_user_accepted",
                "ix_page_favorites_user_id",
                "ix_table_cells_column_table",
                "ix_pages_workspace_created_id",
                "ix_page_blocks_page_position_id",
                "ix_table_columns_table_position_id",
                "ix_table_rows_table_position_id",
            }
            for table in baseline.tables.values():
                for index in list(table.indexes):
                    if index.name in new_indexes:
                        table.indexes.remove(index)
            for table_name, index_name, column_name in [
                ("pages", "ix_pages_workspace_id", "workspace_id"),
                ("page_blocks", "ix_page_blocks_page_id", "page_id"),
                ("table_columns", "ix_table_columns_table_id", "table_id"),
                ("table_rows", "ix_table_rows_table_id", "table_id"),
            ]:
                Index(index_name, baseline.tables[table_name].c[column_name])
            differences = compare_metadata(migration_context, baseline)
            if differences:
                raise CommandError(f"Existing schema differs from the baseline: {differences!r}")
        context.run_migrations()


async def run_migrations_online():
    engine = create_async_engine(DATABASE_URL, poolclass=pool.NullPool)
    try:
        async with engine.connect() as connection:
            await connection.run_sync(run_migrations)
    finally:
        await engine.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
