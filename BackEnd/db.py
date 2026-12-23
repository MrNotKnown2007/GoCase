
from os import getenv
from uuid import UUID, uuid4
from pathlib import Path
from typing import AsyncGenerator

from dotenv import load_dotenv
from fastapi import Depends
from fastapi_users.db import SQLAlchemyBaseUserTableUUID, SQLAlchemyUserDatabase
from sqlalchemy import BigInteger, ForeignKey, String, Uuid, event, inspect
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


# Настройки подключения к базе данных
DB_PATH = Path(__file__).resolve().parent / "test.db"
load_dotenv(DB_PATH.with_name(".env"))

DATABASE_URL = getenv("DATABASE_URL") or (
    f"sqlite+aiosqlite:///{DB_PATH.as_posix()}"
)


class Base(DeclarativeBase):
    pass


class User(SQLAlchemyBaseUserTableUUID, Base):
    full_name: Mapped[str | None] = mapped_column(nullable=True)


class AuthSession(Base):
    __tablename__ = "auth_sessions"
    id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    user_id: Mapped[UUID] = mapped_column(ForeignKey("user.id", ondelete="CASCADE"), index=True)
    refresh_hash: Mapped[str] = mapped_column(String(64))
    password_marker: Mapped[str] = mapped_column(String(64))
    expires_at: Mapped[int] = mapped_column(BigInteger, index=True)


engine = create_async_engine(DATABASE_URL)


# Включение внешних ключей для SQLite
if engine.dialect.name == "sqlite":

    @event.listens_for(engine.sync_engine, "connect")
    def enable_sqlite_foreign_keys(dbapi_connection, connection_record):
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()


async_session_maker = async_sessionmaker(
    engine,
    expire_on_commit=False
)


def upgrade_legacy_sqlite_cells(conn):
    """Backfill the table reference in old local DBs without rebuilding tables.

    PostgreSQL uses Alembic 0004. SQLite create_all cannot add this column to
    an existing table; missing it also breaks version snapshots on every edit.
    """
    inspector = inspect(conn)
    if not inspector.has_table("table_cells"):
        return
    if "table_id" in {column["name"] for column in inspector.get_columns("table_cells")}:
        return
    invalid = conn.exec_driver_sql("""
        SELECT COUNT(*) FROM table_cells AS cell
        LEFT JOIN table_rows AS r ON r.id = cell.row_id
        LEFT JOIN table_columns AS c ON c.id = cell.column_id
        WHERE r.id IS NULL OR c.id IS NULL
           OR r.table_id IS NULL OR c.table_id IS NULL
           OR r.table_id <> c.table_id
    """).scalar_one()
    if invalid:
        raise RuntimeError(
            "Cannot upgrade local table_cells: orphaned or cross-table cells. "
            "Repair the references before restarting; no cells were changed."
        )
    conn.exec_driver_sql("ALTER TABLE table_cells ADD COLUMN table_id CHAR(32)")
    conn.exec_driver_sql("""
        UPDATE table_cells SET table_id = (
            SELECT table_id FROM table_rows WHERE table_rows.id = table_cells.row_id
        )
    """)
    conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_table_cells_table_id ON table_cells (table_id)")
    conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_table_cells_column_table ON table_cells (column_id, table_id)")


async def create_db_and_tables():
    async with engine.begin() as conn:
        # SQLite is a local development fallback, not the Alembic production DB.
        # Upgrade an existing local pages table without discarding user data.
        if engine.dialect.name == "sqlite":
            await conn.run_sync(upgrade_legacy_sqlite_cells)
            pages_columns = await conn.run_sync(
                lambda c: {x["name"] for x in inspect(c).get_columns("pages")}
                if inspect(c).has_table("pages") else set()
            )
            if pages_columns:
                if "deleted_at" not in pages_columns:
                    await conn.exec_driver_sql("ALTER TABLE pages ADD COLUMN deleted_at DATETIME")
                if "deletion_batch_id" not in pages_columns:
                    await conn.exec_driver_sql("ALTER TABLE pages ADD COLUMN deletion_batch_id CHAR(32)")
                if "is_private" not in pages_columns:
                    await conn.exec_driver_sql("ALTER TABLE pages ADD COLUMN is_private BOOLEAN NOT NULL DEFAULT 0")
                await conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_pages_workspace_deleted_at ON pages (workspace_id, deleted_at)")
                await conn.exec_driver_sql("CREATE INDEX IF NOT EXISTS ix_pages_deletion_batch_id ON pages (deletion_batch_id)")
            table_columns = await conn.run_sync(
                lambda c: {x["name"] for x in inspect(c).get_columns("page_tables")}
                if inspect(c).has_table("page_tables") else set()
            )
            if table_columns and "appearance" not in table_columns:
                await conn.exec_driver_sql("ALTER TABLE page_tables ADD COLUMN appearance JSON NOT NULL DEFAULT '{}'")

        await conn.run_sync(Base.metadata.create_all)

        user_columns = await conn.run_sync(
            lambda sync_conn: {
                column["name"]
                for column in inspect(sync_conn).get_columns("user")
            }
        )

        if "full_name" not in user_columns:
            await conn.exec_driver_sql(
                'ALTER TABLE "user" ADD COLUMN full_name VARCHAR'
            )


async def get_async_session() -> AsyncGenerator[AsyncSession, None]:
    async with async_session_maker() as session:
        yield session


async def get_user_db(
    session: AsyncSession = Depends(get_async_session)
):
    yield SQLAlchemyUserDatabase(session, User)
