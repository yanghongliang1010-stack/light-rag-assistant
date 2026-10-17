"""Persist account roles and isolated personal conversation snapshots."""
from alembic import op
import sqlalchemy as sa
revision = '0042_account_access_history'
down_revision = '0041_creative_workspace'
branch_labels = None
depends_on = None

def upgrade():
    op.add_column('app_user', sa.Column('role', sa.String(16), nullable=False, server_default='user'))
    users = sa.table('app_user', sa.column('user_id', sa.Uuid(as_uuid=False)),
        sa.column('role', sa.String()), sa.column('email', sa.String()),
        sa.column('accepted_terms_version', sa.String()), sa.column('created_at', sa.DateTime()))
    owner = sa.select(users.c.user_id).where(users.c.email.is_(None),
        users.c.accepted_terms_version.is_(None)).order_by(users.c.created_at, users.c.user_id).limit(1).scalar_subquery()
    op.execute(users.update().where(users.c.user_id == owner).values(role='admin'))
    # Batch operation also supports the isolated SQLite browser/test databases.
    with op.batch_alter_table('app_user') as batch:
        batch.create_check_constraint('ck_app_user_role', "role IN ('admin', 'user')")
    op.create_table('account_conversation_history',
        sa.Column('user_id', sa.Uuid(as_uuid=False), sa.ForeignKey('app_user.user_id'), primary_key=True),
        sa.Column('revision', sa.Integer(), nullable=False),
        sa.Column('workspace', sa.JSON(), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False))

def downgrade():
    op.drop_table('account_conversation_history')
    with op.batch_alter_table('app_user') as batch:
        batch.drop_constraint('ck_app_user_role', type_='check')
        batch.drop_column('role')
