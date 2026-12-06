"""profession on users; staff requests carry an ID card photo and a kind (join | profession)

Revision ID: f7b2c4d81e05
Revises: e3a1f0c2b7d9
Create Date: 2026-12-05

Additive: new columns with defaults; hospital_id on staff_requests becomes optional (profession requests
have no hospital). Existing staff get their profession from their approved request.
"""
from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = 'f7b2c4d81e05'
down_revision: Union[str, Sequence[str], None] = 'e3a1f0c2b7d9'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.add_column(sa.Column('profession', sa.String(length=80), server_default='', nullable=False))
    with op.batch_alter_table('staff_requests', schema=None) as batch_op:
        batch_op.add_column(sa.Column('kind', sa.String(length=12), server_default='join', nullable=False))
        batch_op.add_column(sa.Column('id_card', sa.LargeBinary(), nullable=True))
        batch_op.add_column(sa.Column('id_card_type', sa.String(length=20), server_default='', nullable=False))
        batch_op.alter_column('hospital_id', existing_type=sa.String(length=36), nullable=True)
        batch_op.create_index(batch_op.f('ix_staff_requests_kind'), ['kind'], unique=False)
        batch_op.create_check_constraint('ck_staff_request_kind', "kind IN ('join','profession')")
    # Staff approved before this change: their profession is the job they gave when they asked.
    op.execute("""
        UPDATE users SET profession = (
            SELECT s.job_title FROM staff_requests s
            WHERE s.user_id = users.id AND s.status = 'approved' AND s.kind = 'join'
            ORDER BY s.reviewed_at DESC LIMIT 1)
        WHERE role = 'hospital_staff' AND EXISTS (
            SELECT 1 FROM staff_requests s WHERE s.user_id = users.id AND s.status = 'approved' AND s.kind = 'join')""")


def downgrade() -> None:
    op.execute("DELETE FROM staff_requests WHERE kind = 'profession' OR hospital_id IS NULL")
    with op.batch_alter_table('staff_requests', schema=None) as batch_op:
        batch_op.drop_constraint('ck_staff_request_kind', type_='check')
        batch_op.drop_index(batch_op.f('ix_staff_requests_kind'))
        batch_op.alter_column('hospital_id', existing_type=sa.String(length=36), nullable=False)
        batch_op.drop_column('id_card_type')
        batch_op.drop_column('id_card')
        batch_op.drop_column('kind')
    with op.batch_alter_table('users', schema=None) as batch_op:
        batch_op.drop_column('profession')
