"""Add display_name to financial_connections

Revision ID: 1796944129
Revises: add_institution_context
Create Date: 2025-12-10

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# Identificadores de revisão usados pelo Alembic.
revision: str = "1796944129"
down_revision: Union[str, None] = "add_institution_context"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Adiciona nome de exibição editável pelo usuário às conexões financeiras."""
    op.add_column(
        "financial_connections",
        sa.Column("display_name", sa.String(255), nullable=True),
    )


def downgrade() -> None:
    """Remove a coluna `display_name` da tabela de conexões."""
    op.drop_column("financial_connections", "display_name")
