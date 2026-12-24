"""
Primitivas compartilhadas pelos modelos ORM do SQLAlchemy.

Define a classe declarativa `Base`, o mixin de auditoria temporal `TimestampMixin`
(com timestamps sempre em UTC) e os enums transversais de contexto financeiro e papel.
"""

import enum
import uuid
from datetime import datetime, timezone
from sqlalchemy import DateTime
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base declarativa padrão para todos os modelos."""
    pass


class TimestampMixin:
    """Mixin que adiciona created_at e updated_at em UTC."""

    # Data/hora de criação preenchida automaticamente no insert em UTC
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    # Data/hora da última atualização renovada automaticamente pelo ORM em updates
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
        nullable=False,
    )


class FinancialContext(str, enum.Enum):
    """
    Contextos atribuídos dinamicamente pelo Administrador na plataforma.
    Nenhuma conta é acoplada fixamente em código.
    CONSOLIDATED representa a visão unificada de todos os contextos.
    """
    HOUSEHOLD = "HOUSEHOLD"
    PERSONAL = "PERSONAL"
    INVESTMENT = "INVESTMENT"
    WORK = "WORK"
    OTHER = "OTHER"
    CONSOLIDATED = "CONSOLIDATED"


class UserRole(str, enum.Enum):
    """Papéis de acesso RBAC dos usuários do Hub Financeiro."""
    ADMIN = "ADMIN"
    MEMBER = "MEMBER"
