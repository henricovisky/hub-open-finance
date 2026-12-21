from datetime import date
from decimal import Decimal
from typing import List, Optional

from pydantic import BaseModel


class EmergencyReserveResponse(BaseModel):
    """Diagnóstico da reserva de emergência (meses de gastos essenciais cobertos)."""

    reference_date: date
    lookback_months: int
    target_months: int
    essential_monthly_avg: Decimal
    target_amount: Decimal
    cash_balance: Decimal
    eligible_investments: Decimal
    eligible_balance: Decimal
    covered_months: Optional[float]
    shortfall: Decimal
    status: str
    essential_categories: List[str]
    notes: List[str]


class NetWorthMonth(BaseModel):
    month: str
    snapshot_date: date
    cash_balance: Decimal
    investment_balance: Decimal
    credit_card_debt: Decimal
    net_worth: Decimal
    change_from_previous: Optional[Decimal]
    change_pct_from_previous: Optional[float]


class NetWorthResponse(BaseModel):
    """Balanço patrimonial atual e série mensal (ativos menos passivos)."""

    reference_date: date
    cash_balance: Decimal
    investment_balance: Decimal
    total_assets: Decimal
    credit_card_debt: Decimal
    other_debts: Decimal
    total_liabilities: Decimal
    net_worth: Decimal
    monthly_series: List[NetWorthMonth]
    notes: List[str]


class SavingsMonth(BaseModel):
    month: str
    is_partial: bool
    income: Decimal
    expenses: Decimal
    net: Decimal
    savings_rate_pct: Optional[float]


class SavingsRateResponse(BaseModel):
    reference_date: date
    months: int
    series: List[SavingsMonth]
    average_rate_pct: Optional[float]
    notes: List[str]


class AnalysisAlert(BaseModel):
    type: str
    severity: str
    title: str
    detail: str
    reference: Optional[str] = None
    amount: Optional[Decimal] = None


class AlertsResponse(BaseModel):
    reference_date: date
    alerts: List[AnalysisAlert]
    counts_by_type: dict


class MonthlyClosingResponse(BaseModel):
    month: str
    is_partial: bool
    income: Decimal
    expenses: Decimal
    savings: Decimal
    savings_rate_pct: Optional[float]
    net_worth_end: Optional[Decimal]
    net_worth_change: Optional[Decimal]
    highlights: List[str]
    action: str
    telegram_text: str
    send_enabled: bool = False
