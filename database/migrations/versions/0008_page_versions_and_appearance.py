"""Page content versions and table appearance."""
from alembic import op
from alembic.util import CommandError
import sqlalchemy as sa

revision = '0008'
down_revision = '0007'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('page_tables', sa.Column('appearance', sa.JSON(), nullable=False,
                                          server_default=sa.text("'{}'")))
    op.create_table(
        'page_versions',
        sa.Column('id', sa.Uuid(), primary_key=True),
        sa.Column('page_id', sa.Uuid(), sa.ForeignKey('pages.id', ondelete='CASCADE'), nullable=False),
        sa.Column('number', sa.Integer(), nullable=False),
        sa.Column('author_id', sa.Uuid(), sa.ForeignKey('user.id', ondelete='SET NULL')),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('action', sa.String(30), nullable=False),
        sa.Column('snapshot', sa.JSON(), nullable=False),
        sa.UniqueConstraint('page_id', 'number', name='uq_page_versions_page_number'),
        sa.CheckConstraint('number >= 1', name='ck_page_versions_number'),
    )
    op.create_table(
        'page_version_files',
        sa.Column('version_id', sa.Uuid(), sa.ForeignKey('page_versions.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('file_id', sa.Uuid(), primary_key=True),
        sa.Column('storage_key', sa.String(255), nullable=False),
    )
    op.create_index('ix_page_version_files_storage_key', 'page_version_files', ['storage_key'])


def downgrade():
    db = op.get_bind()
    if db.execute(sa.text('SELECT 1 FROM page_versions LIMIT 1')).first():
        raise CommandError('Archive page history before downgrading 0008.')
    if db.execute(sa.text("SELECT 1 FROM page_tables WHERE CAST(appearance AS TEXT) <> '{}' LIMIT 1")).first():
        raise CommandError('Archive table appearance before downgrading 0008.')
    op.drop_index('ix_page_version_files_storage_key', table_name='page_version_files')
    op.drop_table('page_version_files')
    op.drop_table('page_versions')
    op.drop_column('page_tables', 'appearance')
