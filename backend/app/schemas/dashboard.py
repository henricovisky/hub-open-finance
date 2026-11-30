import uuid
from datetime import datetime
from decimal import Decimal
from typing import List, Optional
from pydantic import BaseModel, ConfigDict
from app.models.base import FinancialContext


class DashboardOverviewResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    as_of: datetime
    context_applied: str  # HOUSEHOLD, PERSONAL, ou ALL
    liquid_balance: Decimal
    monthly_income: Decimal
    monthly_expenses: Decimal
    monthly_net: Decimal
    pending_bills_amount: Decimal
    three_month_avg_income: Decimal
    three_month_avg_expenses: Decimal
    net_worth: Decimal
    has_attention_connections: bool
    has_stale_connections: bool
    total_budget: Optional[Decimal] = Decimal("0.00")
    total_budget_diff: Optional[Decimal] = Decimal("0.00")
    essential_spent: Optional[Decimal] = Decimal("0.00")
    non_essential_spent: Optional[Decimal] = Decimal("0.00")
    account_name: Optional[str] = None
    month_elapsed_pct: Optional[float] = None
    period: Optional[str] = None


class MonthlyCashflowItem(BaseModel):
    month: str  # "YYYY-MM"
    income: Decimal
    expenses: Decimal
    net: Decimal
    three_month_avg_expenses: Optional[Decimal] = None


class CategoryExpenseSummaryItem(BaseModel):
    category_id: Optional[uuid.UUID] = None
    category_name: str
    icon: Optional[str] = None
    color: Optional[str] = None
    is_essential: bool = True
    included_items: Optional[str] = None
    budget_amount: Decimal = Decimal("0.00")
    total_amount: Decimal = Decimal("0.00")
    difference: Decimal = Decimal("0.00")
    percentage_budget: Decimal = Decimal("0.00")
    percentage: Decimal = Decimal("0.00")
    three_month_avg: Decimal = Decimal("0.00")
    variation_vs_avg_pct: Optional[Decimal] = None


class WeeklyDayItem(BaseModel):
    date: str  # YYYY-MM-DD
    weekday: str  # Seg, Ter, ...
    amount: Decimal
    tx_count: int
    is_today: bool = False
    is_future: bool = False


class WeeklyTrendItem(BaseModel):
    label: str
    start_date: str
    end_date: str
    amount: Decimal
    is_current: bool = False


class WeeklyCategoryDriver(BaseModel):
    category_id: Optional[uuid.UUID] = None
    name: str
    color: Optional[str] = None
    amount: Decimal
    tx_count: int
    pct_of_week: float


class WeeklyTransactionHighlight(BaseModel):
    id: uuid.UUID
    date: datetime
    description: str
    amount: Decimal
    category_name: str


class WeeklyPulseResponse(BaseModel):
    as_of: datetime
    context_applied: str
    scope: str  # "day_to_day" | "all"
    period: str  # "YYYY-MM"
    week_start: str
    week_end: str
    week_label: str
    days_elapsed_in_week: int
    days_remaining_in_week: int
    spent_this_week: Decimal
    weekly_target: Decimal
    remaining_this_week: Decimal
    pct_of_target: float
    target_source: str  # "budget" | "avg_3m" | "none"
    status: str  # "ON_TRACK" | "ATTENTION" | "OVER"
    avg_previous_weeks: Decimal
    variation_vs_prev_weeks_pct: Optional[float] = None
    daily_breakdown: List[WeeklyDayItem]
    recent_weeks: List[WeeklyTrendItem]
    top_categories: List[WeeklyCategoryDriver]
    top_transactions: List[WeeklyTransactionHighlight]
    story_headline: str
    liquid_balance: Decimal = Decimal("0.00")
    planned_weekly_target: Decimal = Decimal("0.00")
    is_balance_capped: bool = False



class YearOverYearComparison(BaseModel):
    month: str  # "YYYY-MM" do ano anterior
    has_data: bool = False
    is_comparable: bool = False
    income: Decimal = Decimal("0.00")
    expenses: Decimal = Decimal("0.00")
    net: Decimal = Decimal("0.00")
    expenses_variation_pct: Optional[float] = None


class RecurringReminderItem(BaseModel):
    source: str  # "bill" | "recurring_rule" | "auto_detected"
    title: str
    category_name: Optional[str] = None
    expected_amount: Decimal
    due_date: Optional[str] = None  # YYYY-MM-DD
    due_day: Optional[int] = None
    days_until_due: Optional[int] = None
    status: str  # "UPCOMING" | "DUE_SOON" | "POSSIBLY_OVERDUE" | "OPEN_BILL"
    already_paid_this_month: bool = False


class CategoryDeviationItem(BaseModel):
    category_name: str
    current_amount: Decimal
    three_month_avg: Decimal
    variation_vs_3m_pct: Optional[float] = None


class HermesBriefingResponse(BaseModel):
    generated_at: datetime
    context_applied: str
    period: str
    liquid_balance: Decimal
    pending_bills_amount: Decimal
    weekly_pulse: WeeklyPulseResponse
    monthly_summary: dict
    last_3_months: List[MonthlyCashflowItem]
    same_month_last_year: YearOverYearComparison
    top_category_deviations: List[CategoryDeviationItem]
    recurring_reminders: List[RecurringReminderItem]
    alerts: List[str]
    compact_markdown: str
