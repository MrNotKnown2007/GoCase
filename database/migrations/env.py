import asyncio

from alembic import context
from alembic.autogenerate import compare_metadata
from alembic.util import CommandError
from sqlalchemy import CheckConstraint, Column, ForeignKey, ForeignKeyConstraint, JSON, MetaData, Table, Uuid, pool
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
                if table.name not in {"auth_sessions", "table_cells"}:
                    table.to_metadata(baseline)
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
            pages = baseline.tables["pages"]
            # Remove the old composite FK elements from column/table metadata.
            for fk in list(pages.foreign_keys):
                if fk.constraint.name == "fk_pages_parent_workspace":
                    pages.foreign_keys.remove(fk)
                    fk.parent.foreign_keys.remove(fk)
            pages.append_constraint(ForeignKeyConstraint(
                ["parent_id"], ["pages.id"], ondelete="CASCADE"
            ))
            Table(
                "table_cells", baseline,
                Column("row_id", Uuid(), ForeignKey("table_rows.id", ondelete="CASCADE"), primary_key=True),
                Column("column_id", Uuid(), ForeignKey("table_columns.id", ondelete="CASCADE"), primary_key=True),
                Column("value", JSON(), nullable=False),
            )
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
