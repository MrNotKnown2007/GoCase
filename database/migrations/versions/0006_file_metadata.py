from alembic import op
from alembic.util import CommandError
import sqlalchemy as sa

revision = "0006"
down_revision = "0005"
branch_labels = None
depends_on = None


def require_postgresql():
    if op.get_context().dialect.name != "postgresql":
        raise CommandError("Revision 0006 requires PostgreSQL.")


def upgrade():
    require_postgresql()

    op.create_table(
        "files",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("block_id", sa.Uuid(), nullable=False),
        sa.Column("uploaded_by", sa.UUID(), nullable=True),
        sa.Column("original_name", sa.String(255), nullable=False),
        sa.Column("storage_key", sa.String(255), nullable=False),
        sa.Column("mime_type", sa.String(255), nullable=False),
        sa.Column("size_bytes", sa.BigInteger(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),

        sa.ForeignKeyConstraint(
            ["block_id"], ["page_blocks.id"],
            ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["uploaded_by"], ["user.id"],
            ondelete="SET NULL"
        ),

        sa.UniqueConstraint(
            "block_id", name="uq_files_block_id"
        ),
        sa.UniqueConstraint(
            "storage_key", name="uq_files_storage_key"
        ),

        sa.CheckConstraint(
            "size_bytes >= 0", name="ck_files_size_bytes"
        ),
        sa.CheckConstraint(
            "length(trim(original_name)) > 0",
            name="ck_files_original_name"
        ),
        sa.CheckConstraint(
            "length(trim(storage_key)) > 0",
            name="ck_files_storage_key"
        ),
        sa.CheckConstraint(
            "length(trim(mime_type)) > 0",
            name="ck_files_mime_type"
        ),
    )

    op.create_index(
        "ix_files_uploaded_by", "files", ["uploaded_by"]
    )


def downgrade():
    require_postgresql()
    op.drop_index("ix_files_uploaded_by", table_name="files")
    op.drop_table("files")
