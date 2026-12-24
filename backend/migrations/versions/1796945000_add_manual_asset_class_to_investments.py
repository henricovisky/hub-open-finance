"""Add manual_asset_class_id to investments

Revision ID: 1796945000
Revises: 1796944289
Create Date: 2025-12-10

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# Identificadores de revisão usados pelo Alembic.
revision: str = "1796945000"
down_revision: Union[str, None] = "1796944289"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Adiciona `manual_asset_class_id` em `investments` para preservar reclassificações manuais."""
    op.add_column(
        "investments",
        sa.Column("manual_asset_class_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_foreign_key(
        "fk_investments_manual_asset_class_id",
        "investments",
        "asset_classes",
        ["manual_asset_class_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index(
        op.f("ix_investments_manual_asset_class_id"),
        "investments",
        ["manual_asset_class_id"],
        unique=False,
    )


def downgrade() -> None:
    """Remove índice, FK e coluna `manual_asset_class_id` de `investments`."""
    op.drop_index(op.f("ix_investments_manual_asset_class_id"), table_name="investments")
    op.drop_constraint("fk_investments_manual_asset_class_id", "investments", type_="foreignkey")
    op.drop_column("investments", "manual_asset_class_id")
