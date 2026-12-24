"""
Schemas Pydantic para faturas de cartão (`BillRead`), investimentos e patrimônio consolidado.
"""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, ConfigDict
from app.models.base import FinancialContext


class BillRead(BaseModel):
    """Fatura de cartão de crédito enriquecida com nome e contexto da conta vinculada."""

    id: uuid.UUID
    account_id: uuid.UUID
    card_id: Optional[uuid.UUID] = None
    pluggy_bill_id: str
    due_date: datetime
    closing_date: Optional[datetime] = None
    total_amount: Decimal
    paid_amount: Optional[Decimal] = None
    minimum_payment_amount: Optional[Decimal] = None
    status: str
    account_name: Optional[str] = None
    owner_context: Optional[FinancialContext] = None

    model_config = ConfigDict(from_attributes=True)


class InvestmentRead(BaseModel):
    """Posição individual de investimento com sua classe de ativo e metadados de rentabilidade."""

    id: uuid.UUID
    account_id: uuid.UUID
    pluggy_investment_id: str
    code: Optional[str] = None
    name: str
    type: str
    subtype: Optional[str] = None
    asset_class_id: Optional[uuid.UUID] = None
    asset_class_code: Optional[str] = None
    asset_class_name: Optional[str] = None
    manual_asset_class_id: Optional[uuid.UUID] = None
    is_manual_override: bool = False
    balance: Decimal
    invested_amount: Optional[Decimal] = None
    quantity: Optional[Decimal] = None
    value: Optional[Decimal] = None
    currency: str = "BRL"
    due_date: Optional[datetime] = None
    rate: Optional[Decimal] = None
    rate_type: Optional[str] = None
    status: str = "ACTIVE"
    account_name: Optional[str] = None
    owner_context: Optional[FinancialContext] = None

    model_config = ConfigDict(from_attributes=True)


class InvestmentPositionItem(BaseModel):
    """Sub-posição individual exibida ao expandir um grupo de investimentos."""

    id: uuid.UUID
    account_name: Optional[str] = None
    balance: Decimal
    invested_amount: Optional[Decimal] = None
    quantity: Optional[Decimal] = None
    due_date: Optional[datetime] = None
    rate: Optional[Decimal] = None
    rate_type: Optional[str] = None
    status: str = "ACTIVE"

    model_config = ConfigDict(from_attributes=True)


class GroupedInvestmentPosition(BaseModel):
    """Agrupamento de posições de mesma instituição e produto (ex.: vários CDBs do mesmo banco)."""

    name: str
    institution: str
    asset_class_code: Optional[str] = None
    asset_class_name: Optional[str] = None
    balance: Decimal
    invested_amount: Decimal
    positions_count: int
    positions: List[InvestmentPositionItem]


class AssetAllocationItem(BaseModel):
    """Fatia de alocação patrimonial de uma classe de ativo (valor absoluto e percentual)."""

    asset_class_code: str
    asset_class_name: str
    balance: Decimal
    percentage: Decimal

    model_config = ConfigDict(from_attributes=True)


class WealthSummary(BaseModel):
    """Resumo atual do patrimônio líquido consolidado e segmentado por contexto, com alocação."""

    snapshot_date: date
    cash_balance: Decimal
    investment_balance: Decimal
    credit_card_debt: Decimal
    net_worth: Decimal
    household_net_worth: Decimal
    personal_net_worth: Decimal
    asset_allocation: List[AssetAllocationItem]

    model_config = ConfigDict(from_attributes=True)


class WealthSnapshotRead(BaseModel):
    """Registro histórico diário de patrimônio líquido e composição por classe de ativo."""

    id: uuid.UUID
    snapshot_date: date
    cash_balance: Decimal
    investment_balance: Decimal
    credit_card_debt: Decimal
    net_worth: Decimal
    household_net_worth: Decimal
    personal_net_worth: Decimal
    items: List[AssetAllocationItem] = []

    model_config = ConfigDict(from_attributes=True)


class AssetAllocationTargetRead(BaseModel):
    """Leitura de uma alocação-alvo configurada por classe de ativo e contexto."""

    id: uuid.UUID
    asset_class_id: uuid.UUID
    asset_class_code: str
    asset_class_name: str
    context: str
    target_pct: Decimal
    updated_by: Optional[uuid.UUID] = None
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class InvestmentAssetClassUpdate(BaseModel):
    """Payload para reclassificar manualmente um ativo (null restaura classificação do sync)."""

    asset_class_id: Optional[uuid.UUID] = None


class AssetAllocationTargetUpsert(BaseModel):
    """Payload de criação ou atualização de alocação-alvo percentual."""

    asset_class_id: uuid.UUID
    context: str = "ALL"
    target_pct: Decimal


class PortfolioAllocationItem(BaseModel):
    """Item consolidado de alocação atual vs. alvo por classe de ativos."""

    name: str
    currentVal: float
    current: float
    target: float

    model_config = ConfigDict(from_attributes=True)


class SimulateContributionRequest(BaseModel):
    """Parâmetros de entrada para simulação de aporte de rebalanceamento (apenas compras)."""

    amount: Decimal
    context: Optional[str] = None


class SimulateContributionResponseItem(BaseModel):
    """Sugestão de distribuição de aporte para uma classe de ativo específica."""

    asset_class_code: str
    asset_class_name: str
    current_balance: Decimal
    current_pct: float
    target_pct: float
    suggested_amount: Decimal
    suggested_pct: float
    new_balance: Decimal
    new_pct: float

    model_config = ConfigDict(from_attributes=True)


class SimulateContributionResponse(BaseModel):
    """Resultado consolidado da simulação de aporte."""

    total_amount: Decimal
    items: List[SimulateContributionResponseItem]

    model_config = ConfigDict(from_attributes=True)


class AssetClassCreate(BaseModel):
    """Schema para criação de uma nova classe de ativos."""

    name: str
    code: str


class AssetClassUpdate(BaseModel):
    """Schema para atualização parcial de uma classe de ativos."""

    name: Optional[str] = None
    code: Optional[str] = None


class AssetClassRead(BaseModel):
    """Schema para leitura de uma classe de ativos com contagem opcional de ativos vinculados."""

    id: uuid.UUID
    name: str
    code: str
    created_at: datetime
    investment_count: Optional[int] = None

    model_config = ConfigDict(from_attributes=True)
