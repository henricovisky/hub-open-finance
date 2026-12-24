"""Add asset_allocation_targets table

Revision ID: 1796944289
Revises: 1796944129
Create Date: 2025-12-10

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

# Identificadores de revisão usados pelo Alembic.
revision: str = "1796944289"
down_revision: Union[str, None] = "1796944129"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Cria a tabela de alocações-alvo percentuais por classe de ativo e contexto."""
    op.create_table(
        "asset_allocation_targets",
        sa.Column("id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_class_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("context", sa.String(50), nullable=False),
        sa.Column("target_pct", sa.Numeric(6, 2), nullable=False),
        sa.Column("updated_by", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["asset_class_id"], ["asset_classes.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["updated_by"], ["users.id"], ondelete="SET NULL"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("asset_class_id", "context", name="uq_asset_allocation_target_class_context"),
    )
    op.create_index(
        op.f("ix_asset_allocation_targets_asset_class_id"),
        "asset_allocation_targets",
        ["asset_class_id"],
        unique=False,
    )
    op.create_index(
        op.f("ix_asset_allocation_targets_context"),
        "asset_allocation_targets",
        ["context"],
        unique=False,
    )


def downgrade() -> None:
    """Remove os índices e a tabela `asset_allocation_targets`."""
    op.drop_index(op.f("ix_asset_allocation_targets_context"), table_name="asset_allocation_targets")
    op.drop_index(op.f("ix_asset_allocation_targets_asset_class_id"), table_name="asset_allocation_targets")
    op.drop_table("asset_allocation_targets")
