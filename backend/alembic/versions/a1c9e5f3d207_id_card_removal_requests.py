"""staff requests may also ask an admin to remove an ID card picture

Revision ID: a1c9e5f3d207
Revises: f7b2c4d81e05
Create Date: 2026-12-06

Only widens a CHECK constraint; no data changes.
"""
from typing import Sequence, Union

from alembic import op

revision: str = 'a1c9e5f3d207'
down_revision: Union[str, Sequence[str], None] = 'f7b2c4d81e05'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table('staff_requests', schema=None) as batch_op:
        batch_op.drop_constraint('ck_staff_request_kind', type_='check')
        batch_op.create_check_constraint('ck_staff_request_kind', "kind IN ('join','profession','card_removal')")


def downgrade() -> None:
    op.execute("DELETE FROM staff_requests WHERE kind = 'card_removal'")
    with op.batch_alter_table('staff_requests', schema=None) as batch_op:
        batch_op.drop_constraint('ck_staff_request_kind', type_='check')
        batch_op.create_check_constraint('ck_staff_request_kind', "kind IN ('join','profession')")
