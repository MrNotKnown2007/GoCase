"""Index common editor queries and foreign key lookups.

Revision ID: 0005
Revises: 0004
"""
from alembic import op
from alembic.util import CommandError

revision = "0005"
down_revision = "0004"
branch_labels = None
depends_on = None

INDEXES = [
    ("workspace_memberships", "ix_workspace_memberships_user_accepted", ["user_id", "accepted"], None),
    ("page_favorites", "ix_page_favorites_user_id", ["user_id"], None),
    ("table_cells", "ix_table_cells_column_table", ["column_id", "table_id"], None),
    ("pages", "ix_pages_workspace_created_id", ["workspace_id", "created_at", "id"], "ix_pages_workspace_id"),
    ("page_blocks", "ix_page_blocks_page_position_id", ["page_id", "position", "id"], "ix_page_blocks_page_id"),
    ("table_columns", "ix_table_columns_table_position_id", ["table_id", "position", "id"], "ix_table_columns_table_id"),
    ("table_rows", "ix_table_rows_table_position_id", ["table_id", "position", "id"], "ix_table_rows_table_id"),
]


def require_postgresql():
    if op.get_context().dialect.name != "postgresql":
        raise CommandError("Revision 0005 requires PostgreSQL; SQLite tests use ORM create_all.")


def upgrade():
    require_postgresql()
    for table, name, columns, old_name in INDEXES:
        op.create_index(name, table, columns)
        if old_name:
            op.drop_index(old_name, table_name=table)


def downgrade():
    require_postgresql()
    for table, name, columns, old_name in reversed(INDEXES):
        if old_name:
            op.create_index(old_name, table, columns[:1])
        op.drop_index(name, table_name=table)
