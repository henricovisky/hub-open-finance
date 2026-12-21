"""add_asset_class_locked_to_investments

Revision ID: 7a1c9e4d2b60
Revises: dd0e2a04227b
Create Date: 2026-12-21 16:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = '7a1c9e4d2b60'
down_revision: Union[str, None] = 'dd0e2a04227b'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        'investments',
        sa.Column('asset_class_locked', sa.Boolean(), server_default='false', nullable=False),
    )


def downgrade() -> None:
    op.drop_column('investments', 'asset_class_locked')
