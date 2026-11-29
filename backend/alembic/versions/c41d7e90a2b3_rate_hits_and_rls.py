"""shared rate limits; lock tables away from Supabase's public data API

Revision ID: c41d7e90a2b3
Revises: b8f0f8e4fbba
"""
from alembic import op
import sqlalchemy as sa

revision = 'c41d7e90a2b3'
down_revision = 'b8f0f8e4fbba'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('rate_hits',
                    sa.Column('key', sa.String(length=64), nullable=False),
                    sa.Column('window_start', sa.Integer(), nullable=False),
                    sa.Column('hits', sa.Integer(), nullable=False),
                    sa.PrimaryKeyConstraint('key', 'window_start'))
    if op.get_bind().dialect.name == 'postgresql':
        # Row-level security with NO policies: the owner (our API) works as before,
        # Supabase's anon/authenticated API roles can read and write nothing.
        op.execute("""
        DO $$ DECLARE t record; r text; BEGIN
          FOR t IN SELECT tablename FROM pg_tables WHERE schemaname = current_schema() LOOP
            EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t.tablename);
            FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
              IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
                EXECUTE format('REVOKE ALL ON TABLE %I FROM %I', t.tablename, r);
              END IF;
            END LOOP;
          END LOOP;
        END $$""")


def downgrade() -> None:
    # Row-level security is deliberately left on: turning it off could expose data.
    op.drop_table('rate_hits')
