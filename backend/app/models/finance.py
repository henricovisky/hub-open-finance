"""
Modelos ORM do núcleo financeiro: contas, cartões, categorias e transações.

Representa a camada transacional sincronizada do Open Finance e enriquecida com
contexto (`HOUSEHOLD`, `PERSONAL`, etc.), categorização orçamentária e flags analíticas.
"""

import enum
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional
from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, Numeric, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from app.models.base import Base, FinancialContext, TimestampMixin


class AccountType(str, enum.Enum):
    """Tipos principais de conta financeira suportados pela plataforma."""
    BANK = "BANK"
    CREDIT = "CREDIT"
    INVESTMENT = "INVESTMENT"
    OTHER = "OTHER"


class TransactionType(str, enum.Enum):
    """Classificação normalizada da natureza de uma movimentação."""
    INCOME = "INCOME"
    EXPENSE = "EXPENSE"
    TRANSFER = "TRANSFER"
    REFUND = "REFUND"
    INVESTMENT = "INVESTMENT"
    UNKNOWN = "UNKNOWN"


class TransactionStatus(str, enum.Enum):
    """Ciclo de liquidação da transação."""
    PENDING = "PENDING"
    POSTED = "POSTED"
    CANCELED = "CANCELED"
    DELETED = "DELETED"


class Account(Base, TimestampMixin):
    """
    Conta bancária, carteira de investimento ou cartão de crédito.

    Colunas e índices relevantes:
        - `connection_id`: FK indexada para `financial_connections.id`.
        - `pluggy_account_id`: ID externo único indexado para idempotência do sync.
        - `owner_context`: Contexto padrão herdado pelas transações da conta.
        - `is_hidden`: Oculta contas secundárias/arquivadas das visões padrão do dashboard.
    """
    __tablename__ = "accounts"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("financial_connections.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    pluggy_account_id: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    name: Mapped[str] = mapped_column(String(255), nullable=False)
    type: Mapped[AccountType] = mapped_column(String(50), nullable=False)
    subtype: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    currency: Mapped[str] = mapped_column(String(10), default="BRL", nullable=False)
    current_balance: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    available_balance: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    credit_limit: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    owner_context: Mapped[FinancialContext] = mapped_column(
        String(50),
        default=FinancialContext.HOUSEHOLD,
        nullable=False,
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    is_hidden: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false", nullable=False)
    source_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    last_synced_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relacionamentos com cascata para remoção consistente de dados dependentes
    connection = relationship("FinancialConnection", back_populates="accounts")
    card: Mapped[Optional["Card"]] = relationship(
        "Card",
        back_populates="account",
        uselist=False,
        cascade="all, delete-orphan",
    )
    transactions: Mapped[List["Transaction"]] = relationship(
        "Transaction",
        back_populates="account",
        cascade="all, delete-orphan",
    )
    bills = relationship("Bill", back_populates="account", cascade="all, delete-orphan")
    investments = relationship("Investment", back_populates="account", cascade="all, delete-orphan")


class Card(Base, TimestampMixin):
    """
    Metadados de cartão de crédito vinculado a uma conta do tipo CREDIT.

    Invariante: relação 1:1 garantida pela restrição `unique=True` em `account_id`.
    """
    __tablename__ = "cards"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    display_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    last_four_digits: Mapped[Optional[str]] = mapped_column(String(4), nullable=True)
    closing_day: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    due_day: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    limit_amount: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)
    available_limit: Mapped[Optional[Decimal]] = mapped_column(Numeric(18, 2), nullable=True)

    # Relacionamentos 1:1 com Account e 1:N com faturas (Bill)
    account: Mapped["Account"] = relationship("Account", back_populates="card")
    bills = relationship("Bill", back_populates="card")


class Category(Base, TimestampMixin):
    """
    Categorias financeiras por contexto (Casa / Pessoal) com meta mensal de orçamento.

    Campos chave:
        - `parent_id`: Auto-referência opcional para hierarquia de subcategorias (`SET NULL`).
        - `budget_amount`: Teto mensal planejado usado nos painéis de orçamento e pulso semanal.
        - `is_essential`: Diferencia despesas essenciais (base para reserva de emergência) de estilo de vida.
    """
    __tablename__ = "categories"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    context: Mapped[FinancialContext] = mapped_column(String(50), nullable=False)
    icon: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    color: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    parent_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="SET NULL"),
        nullable=True,
    )
    budget_amount: Mapped[Optional[Decimal]] = mapped_column(
        Numeric(18, 2),
        default=Decimal("0.00"),
        nullable=True,
    )
    is_essential: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
    )
    included_items: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
    )


class Transaction(Base):
    """
    Movimentação financeira unificada e normalizada.

    Índices:
        - `account_id`, `pluggy_transaction_id` (unique), `date`, `type`, `category_id` e `context`
          aceleram filtros temporais, agregações por categoria e recorte por contexto.
    """
    __tablename__ = "transactions"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    pluggy_transaction_id: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    date: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, index=True)
    posted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    description: Mapped[str] = mapped_column(String(500), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(18, 2), nullable=False)
    currency: Mapped[str] = mapped_column(String(10), default="BRL", nullable=False)
    type: Mapped[TransactionType] = mapped_column(String(50), nullable=False, index=True)
    status: Mapped[TransactionStatus] = mapped_column(String(50), default=TransactionStatus.POSTED, nullable=False)
    provider_category: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    category_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("categories.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    context: Mapped[FinancialContext] = mapped_column(String(50), nullable=False, index=True)
    # Sinaliza transferências entre contas próprias ou lançamentos ignorados nos gráficos
    is_internal_transfer: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_ignored_in_analytics: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    counterparty: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    installment_number: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    installment_total: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    provider_created_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_updated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    first_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    deleted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    # Relacionamentos com conta de origem e categoria opcional
    account: Mapped["Account"] = relationship("Account", back_populates="transactions")
    category: Mapped[Optional["Category"]] = relationship("Category")
