import asyncio

from alembic import context
from alembic.autogenerate import compare_metadata
from alembic.util import CommandError
from sqlalchemy import pool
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
            differences = compare_metadata(migration_context, Base.metadata)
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
