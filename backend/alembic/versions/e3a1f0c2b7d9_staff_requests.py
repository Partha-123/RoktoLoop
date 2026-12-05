"""staff requests: a member asks to become hospital staff; an admin decides

Revision ID: e3a1f0c2b7d9
Revises: d52f8c1ab7e4
Create Date: 2026-12-05

Additive only: one new table, nothing existing is changed.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'e3a1f0c2b7d9'
down_revision: Union[str, Sequence[str], None] = 'd52f8c1ab7e4'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        'staff_requests',
        sa.Column('id', sa.String(length=36), nullable=False),
        sa.Column('user_id', sa.String(length=36), nullable=False),
        sa.Column('hospital_id', sa.String(length=36), nullable=False),
        sa.Column('job_title', sa.String(length=80), nullable=False),
        sa.Column('note', sa.String(length=300), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('review_note', sa.String(length=200), nullable=False),
        sa.Column('reviewed_by', sa.String(length=36), nullable=True),
        sa.Column('reviewed_at', sa.DateTime(), nullable=True),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.CheckConstraint("status IN ('pending','approved','rejected','cancelled')", name='ck_staff_request_status'),
        sa.ForeignKeyConstraint(['hospital_id'], ['hospitals.id']),
        sa.ForeignKeyConstraint(['user_id'], ['users.id'], ondelete='CASCADE'),
        sa.PrimaryKeyConstraint('id'),
    )
    with op.batch_alter_table('staff_requests', schema=None) as batch_op:
        batch_op.create_index(batch_op.f('ix_staff_requests_hospital_id'), ['hospital_id'], unique=False)
        batch_op.create_index(batch_op.f('ix_staff_requests_status'), ['status'], unique=False)
        batch_op.create_index(batch_op.f('ix_staff_requests_user_id'), ['user_id'], unique=False)

    if op.get_bind().dialect.name == 'postgresql':
        # Same protection as every other table (see c41d7e90a2b3).
        op.execute("""
        DO $$ DECLARE r text; BEGIN
          ALTER TABLE staff_requests ENABLE ROW LEVEL SECURITY;
          FOREACH r IN ARRAY ARRAY['anon','authenticated'] LOOP
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = r) THEN
              EXECUTE format('REVOKE ALL ON TABLE staff_requests FROM %I', r);
            END IF;
          END LOOP;
        END $$""")


def downgrade() -> None:
    with op.batch_alter_table('staff_requests', schema=None) as batch_op:
        batch_op.drop_index(batch_op.f('ix_staff_requests_user_id'))
        batch_op.drop_index(batch_op.f('ix_staff_requests_status'))
        batch_op.drop_index(batch_op.f('ix_staff_requests_hospital_id'))
    op.drop_table('staff_requests')
