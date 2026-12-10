"""Add database-level constraints for editor data.

Revision ID: 0003
Revises: 0002
"""
from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None

CHECKS = {
    "workspace_memberships": [
        [
            "ck_workspace_memberships_role",
            "role IN ('editor', 'reader')"
        ]
    ],
    "pages": [
        [
            "ck_pages_not_self_parent",
            "parent_id IS NULL OR parent_id <> id"
        ]
    ],
    "page_blocks": [
        [
            "ck_page_blocks_type",
            "type IN ('text', 'heading', 'list', 'subpage', 'quote', 'divider', 'link', 'image', 'video', 'audio', 'code', 'file', 'bookmark', 'table')"
        ],
        [
            "ck_page_blocks_position",
            "position >= 0"
        ]
    ],
    "table_columns": [
        [
            "ck_table_columns_type",
            "type IN ('text', 'number', 'date', 'select')"
        ],
        [
            "ck_table_columns_position",
            "position >= 0"
        ]
    ],
    "table_rows": [
        [
            "ck_table_rows_position",
            "position >= 0"
        ]
    ]
}

def upgrade():
    # A PostgreSQL migration is transactional: invalid existing records cause
    # the upgrade to fail instead of silently changing or deleting user data.
    # Batch mode also supports SQLite migrations in development.
    for table, constraints in CHECKS.items():
        with op.batch_alter_table(table) as batch:
            for name, expression in constraints:
                batch.create_check_constraint(name, expression)


def downgrade():
    for table, constraints in reversed(list(CHECKS.items())):
        with op.batch_alter_table(table) as batch:
            for name, _ in reversed(constraints):
                batch.drop_constraint(name, type_="check")
