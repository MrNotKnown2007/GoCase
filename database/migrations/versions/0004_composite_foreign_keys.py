"""Enforce same-workspace page parents and same-table cells.

Revision ID: 0004
Revises: 0003
"""
from alembic import op
from alembic.util import CommandError
import sqlalchemy as sa

revision = "0004"
down_revision = "0003"
branch_labels = None
depends_on = None


def require_postgresql():
    if op.get_context().dialect.name != "postgresql":
        raise CommandError("Revision 0004 requires PostgreSQL; SQLite tests use ORM create_all.")


def upgrade():
    require_postgresql()
    # Existing inconsistent rows cause the transaction to fail; no rows are deleted.
    op.create_unique_constraint("uq_pages_id_workspace", "pages", ["id", "workspace_id"])
    op.create_unique_constraint("uq_table_rows_id_table", "table_rows", ["id", "table_id"])
    op.create_unique_constraint("uq_table_columns_id_table", "table_columns", ["id", "table_id"])

    op.create_foreign_key(
        "fk_pages_parent_workspace", "pages", "pages",
        ["parent_id", "workspace_id"], ["id", "workspace_id"],
        ondelete="CASCADE",
    )
    op.drop_constraint("pages_parent_id_fkey", "pages", type_="foreignkey")

    op.add_column("table_cells", sa.Column("table_id", sa.Uuid(), nullable=True))
    op.execute("""
        UPDATE table_cells AS c
        SET table_id = r.table_id
        FROM table_rows AS r
        WHERE c.row_id = r.id
    """)
    op.alter_column("table_cells", "table_id", existing_type=sa.Uuid(), nullable=False)
    op.create_foreign_key(
        "fk_table_cells_row_table", "table_cells", "table_rows",
        ["row_id", "table_id"], ["id", "table_id"], ondelete="CASCADE",
    )
    op.create_foreign_key(
        "fk_table_cells_column_table", "table_cells", "table_columns",
        ["column_id", "table_id"], ["id", "table_id"], ondelete="CASCADE",
    )
    op.drop_constraint("table_cells_row_id_fkey", "table_cells", type_="foreignkey")
    op.drop_constraint("table_cells_column_id_fkey", "table_cells", type_="foreignkey")
    op.create_index("ix_table_cells_table_id", "table_cells", ["table_id"])


def downgrade():
    require_postgresql()
    op.create_foreign_key("table_cells_row_id_fkey", "table_cells", "table_rows",
                          ["row_id"], ["id"], ondelete="CASCADE")
    op.create_foreign_key("table_cells_column_id_fkey", "table_cells", "table_columns",
                          ["column_id"], ["id"], ondelete="CASCADE")
    op.drop_constraint("fk_table_cells_column_table", "table_cells", type_="foreignkey")
    op.drop_constraint("fk_table_cells_row_table", "table_cells", type_="foreignkey")
    op.drop_index("ix_table_cells_table_id", table_name="table_cells")
    op.drop_column("table_cells", "table_id")

    op.create_foreign_key("pages_parent_id_fkey", "pages", "pages",
                          ["parent_id"], ["id"], ondelete="CASCADE")
    op.drop_constraint("fk_pages_parent_workspace", "pages", type_="foreignkey")
    op.drop_constraint("uq_table_columns_id_table", "table_columns", type_="unique")
    op.drop_constraint("uq_table_rows_id_table", "table_rows", type_="unique")
    op.drop_constraint("uq_pages_id_workspace", "pages", type_="unique")
