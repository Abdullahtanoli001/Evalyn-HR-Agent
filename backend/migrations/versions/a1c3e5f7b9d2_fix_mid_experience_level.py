"""fix_mid_experience_level

Revision ID: a1c3e5f7b9d2
Revises: 98b7f714713f
Create Date: 2026-04-23 15:10:00.000000

"""
from typing import Sequence, Union

from alembic import op


revision: str = 'a1c3e5f7b9d2'
down_revision: Union[str, Sequence[str], None] = '98b7f714713f'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # Rows saved before the enum rename still carry 'MID'.
    # The Python enum only knows MID_SENIOR, so SQLAlchemy crashes on read.
    op.execute(
        "UPDATE posts SET experience_level = 'MID_SENIOR' "
        "WHERE experience_level::text = 'MID'"
    )


def downgrade() -> None:
    # Cannot safely reverse: we no longer know which MID_SENIOR rows were
    # originally MID vs legitimately MID_SENIOR.
    pass
