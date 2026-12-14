"""Search collections, page visits and recoverable trash."""
from alembic import op
import sqlalchemy as sa

revision = '0007'
down_revision = '0006'
branch_labels = None
depends_on = None


def upgrade():
    op.add_column('pages', sa.Column('is_private', sa.Boolean(), nullable=False, server_default=sa.false()))
    op.add_column('pages', sa.Column('deleted_at', sa.DateTime(timezone=True), nullable=True))
    op.add_column('pages', sa.Column('deletion_batch_id', sa.Uuid(), nullable=True))
    op.create_index('ix_pages_workspace_deleted_at', 'pages', ['workspace_id', 'deleted_at'])
    op.create_index('ix_pages_deletion_batch_id', 'pages', ['deletion_batch_id'])
    op.create_table('page_grants',
        sa.Column('page_id', sa.Uuid(), sa.ForeignKey('pages.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('user.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('role', sa.String(20), nullable=False),
        sa.CheckConstraint("role IN ('editor', 'reader')", name='ck_page_grants_role'))
    op.create_index('ix_page_grants_user_id', 'page_grants', ['user_id'])
    op.create_table('page_visits',
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('user.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('page_id', sa.Uuid(), sa.ForeignKey('pages.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('opened_at', sa.DateTime(timezone=True), nullable=False))
    op.create_index('ix_page_visits_user_opened_at', 'page_visits', ['user_id', 'opened_at'])
    op.create_table('file_activity',
        sa.Column('user_id', sa.Uuid(), sa.ForeignKey('user.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('file_id', sa.Uuid(), sa.ForeignKey('files.id', ondelete='CASCADE'), primary_key=True),
        sa.Column('opened_at', sa.DateTime(timezone=True), nullable=True),
        sa.Column('favorite', sa.Boolean(), nullable=False))
    op.create_index('ix_file_activity_user_opened_at', 'file_activity', ['user_id', 'opened_at'])


def downgrade():
    # Never silently resurrect deleted documents or destroy their contents.
    # Restore/archive trash explicitly before rolling back this revision.
    from alembic.util import CommandError
    bind = op.get_bind()
    if bind.execute(sa.text('SELECT 1 FROM pages WHERE deleted_at IS NOT NULL LIMIT 1')).first():
        raise CommandError('Restore or explicitly archive/delete trashed pages before downgrade 0007.')
    if bind.execute(sa.text('SELECT 1 FROM pages WHERE is_private LIMIT 1')).first() or bind.execute(sa.text('SELECT 1 FROM page_grants LIMIT 1')).first():
        raise CommandError('Resolve private pages and direct grants before downgrade 0007.')
    op.drop_index('ix_page_grants_user_id', table_name='page_grants')
    op.drop_table('page_grants')
    op.drop_index('ix_file_activity_user_opened_at', table_name='file_activity')
    op.drop_table('file_activity')
    op.drop_index('ix_page_visits_user_opened_at', table_name='page_visits')
    op.drop_table('page_visits')
    op.drop_index('ix_pages_deletion_batch_id', table_name='pages')
    op.drop_index('ix_pages_workspace_deleted_at', table_name='pages')
    op.drop_column('pages', 'deletion_batch_id')
    op.drop_column('pages', 'deleted_at')
    op.drop_column('pages', 'is_private')
