"""
Schemas Pydantic para contas, cartões, transações e categorias financeiras.

Inclui normalização de aliases retrocompatíveis em `CategoryCreate` e preenchimento
de campos derivados (`budget_limit`, `type`) em `CategoryResponse`.
"""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any, List, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator
from app.models.base import FinancialContext
from app.models.finance import AccountType, TransactionStatus, TransactionType


class CardResponse(BaseModel):
    """Metadados públicos de um cartão de crédito associado a uma conta."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    display_name: Optional[str] = None
    last_four_digits: Optional[str] = None
    closing_day: Optional[int] = None
    due_day: Optional[int] = None
    limit_amount: Optional[Decimal] = None
    available_limit: Optional[Decimal] = None


class AccountResponse(BaseModel):
    """Representação completa de conta bancária, cartão ou investimento."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    connection_id: uuid.UUID
    pluggy_account_id: str
    name: str
    type: AccountType
    subtype: Optional[str] = None
    currency: str
    current_balance: Optional[Decimal] = None
    available_balance: Optional[Decimal] = None
    credit_limit: Optional[Decimal] = None
    owner_context: FinancialContext
    is_active: bool
    is_hidden: bool = False
    last_synced_at: Optional[datetime] = None
    card: Optional[CardResponse] = None


class AccountUpdate(BaseModel):
    """Payload de atualização parcial de conta (renomeação, contexto, ativação e visibilidade)."""

    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = Field(default=None, max_length=255)
    owner_context: Optional[FinancialContext] = None
    is_active: Optional[bool] = None
    is_hidden: Optional[bool] = None


class TransactionCategoryResponse(BaseModel):
    """Resumo embutido da categoria vinculada a uma transação."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    color: Optional[str] = None


class TransactionResponse(BaseModel):
    """Movimentação financeira serializada com metadados de categoria, contexto e parcelas."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    account_id: uuid.UUID
    pluggy_transaction_id: str
    date: datetime
    posted_at: Optional[datetime] = None
    description: str
    amount: Decimal
    currency: str
    type: TransactionType
    status: TransactionStatus
    provider_category: Optional[str] = None
    category_id: Optional[uuid.UUID] = None
    category: Optional[TransactionCategoryResponse] = None
    context: FinancialContext
    is_internal_transfer: bool
    is_ignored_in_analytics: bool
    counterparty: Optional[str] = None
    installment_number: Optional[int] = None
    installment_total: Optional[int] = None


class TransactionListResponse(BaseModel):
    """Envelope paginado da listagem de transações."""

    results: List[TransactionResponse]
    total: int
    page: int
    page_size: int


class TransactionUpdate(BaseModel):
    """
    Payload de edição manual de transação.

    `apply_to_similar=True` sinaliza ao endpoint para propagar a categoria/contexto
    para outras movimentações com descrição semelhante.
    """

    model_config = ConfigDict(extra="forbid")
    category_id: Optional[uuid.UUID] = None
    context: Optional[FinancialContext] = None
    is_ignored_in_analytics: Optional[bool] = None
    apply_to_similar: Optional[bool] = False


class CategoryCreate(BaseModel):
    """
    Payload de criação/edição de categoria com suporte a aliases do frontend.

    Validações (`handle_aliases_and_defaults`):
        - Mapeia `budget_limit` para `budget_amount` quando `budget_amount` está ausente ou zerado.
        - Converte `type` (`ESSENTIAL` / `LIFESTYLE` / `NON_ESSENTIAL` / etc.) no booleano `is_essential`.
    """

    name: str = Field(min_length=1, max_length=100)
    context: FinancialContext = FinancialContext.HOUSEHOLD
    icon: Optional[str] = Field(default=None, max_length=50)
    color: Optional[str] = Field(default=None, max_length=20)
    parent_id: Optional[uuid.UUID] = None
    budget_amount: Optional[Decimal] = Decimal("0.00")
    budget_limit: Optional[Decimal] = None
    is_essential: bool = True
    type: Optional[str] = None
    included_items: Optional[str] = Field(default=None, max_length=255)

    @model_validator(mode="before")
    @classmethod
    def handle_aliases_and_defaults(cls, data: Any) -> Any:
        """
        Normaliza campos de entrada legados/alternativos antes da validação de tipos.

        Entradas:
            data: Dicionário bruto ou objeto recebido no corpo da requisição.

        Retorno:
            Dados ajustados com `budget_amount` e `is_essential` consistentes.
        """
        if isinstance(data, dict):
            # Normaliza budget_limit -> budget_amount
            if "budget_limit" in data and data["budget_limit"] is not None and "budget_amount" not in data:
                data["budget_amount"] = data["budget_limit"]
            elif "budget_limit" in data and data["budget_limit"] is not None and (data.get("budget_amount") is None or data.get("budget_amount") == Decimal("0.00")):
                data["budget_amount"] = data["budget_limit"]

            # Normaliza type -> is_essential
            if "type" in data and data["type"] is not None:
                t = str(data["type"]).upper()
                if t in ("LIFESTYLE", "NON_ESSENTIAL", "NAO_ESSENCIAL", "OPTIONAL"):
                    data["is_essential"] = False
                elif t in ("ESSENTIAL", "ESSENCIAL"):
                    data["is_essential"] = True
        return data


class CategoryResponse(BaseModel):
    """Resposta serializada de categoria com campos derivados (`budget_limit` e `type`) preenchidos."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    context: FinancialContext
    icon: Optional[str] = None
    color: Optional[str] = None
    parent_id: Optional[uuid.UUID] = None
    budget_amount: Optional[Decimal] = Decimal("0.00")
    budget_limit: Optional[Decimal] = None
    is_essential: bool = True
    type: Optional[str] = None
    included_items: Optional[str] = None

    @model_validator(mode="after")
    def populate_derived_fields(self) -> "CategoryResponse":
        """
        Preenche os aliases de leitura (`budget_limit` e `type`) após carregar do ORM.

        Retorno:
            A própria instância com os campos derivados sincronizados.
        """
        if self.budget_limit is None:
            self.budget_limit = self.budget_amount
        if self.type is None:
            self.type = "ESSENTIAL" if self.is_essential else "LIFESTYLE"
        return self


class CategoryUpdate(BaseModel):
    """Campos editáveis de uma categoria existente (o contexto não é alterado)."""

    model_config = ConfigDict(extra="forbid")
    name: Optional[str] = Field(default=None, min_length=1, max_length=100)
    icon: Optional[str] = Field(default=None, max_length=50)
    color: Optional[str] = Field(default=None, max_length=20)
    parent_id: Optional[uuid.UUID] = None
    budget_amount: Optional[Decimal] = None
    budget_limit: Optional[Decimal] = None
    is_essential: Optional[bool] = None
    included_items: Optional[str] = Field(default=None, max_length=255)

    @model_validator(mode="after")
    def normalize_budget(self) -> "CategoryUpdate":
        """Garante compatibilidade caso o cliente envie apenas o alias `budget_limit`."""
        if self.budget_amount is None and self.budget_limit is not None:
            self.budget_amount = self.budget_limit
        return self
