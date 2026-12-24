"""Add institution_context to financial_connections

Revision ID: add_institution_context
Revises: dd0e2a04227b
Create Date: 2025-12-10

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa

# Identificadores de revisão usados pelo Alembic.
revision: str = "add_institution_context"
down_revision: Union[str, None] = "dd0e2a04227b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    """Adiciona a coluna opcional de contexto padrão na tabela de conexões."""
    op.add_column(
        "financial_connections",
        sa.Column("institution_context", sa.String(50), nullable=True),
    )


def downgrade() -> None:
    """Remove a coluna `institution_context` da tabela de conexões."""
    op.drop_column("financial_connections", "institution_context")
