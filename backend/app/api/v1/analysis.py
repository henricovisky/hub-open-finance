from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import List, Optional, Tuple

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import require_user_or_hermes_token
from app.core.database import get_db_session
from app.models.base import FinancialContext, UserRole
from app.models.finance import Account, AccountType, Category, Transaction, TransactionStatus, TransactionType
from app.models.investment import AssetClass, Bill, Investment, WealthSnapshot
from app.models.user import User
from app.schemas.analysis import EmergencyReserveResponse, NetWorthMonth, NetWorthResponse

router = APIRouter(prefix="/analysis", tags=["analysis"])

# Classes de ativo tratadas como elegíveis para a reserva (liquidez), por hipótese explícita.
ELIGIBLE_INVESTMENT_CLASSES = ("RENDA_FIXA",)
BILL_OPEN_STATUSES = ("OPEN", "CLOSED", "OVERDUE")


def _month_start(d: date) -> date:
    return d.replace(day=1)


def _add_months(d: date, months: int) -> date:
    total = (d.year * 12 + (d.month - 1)) + months
    year, month = divmod(total, 12)
    return date(year, month + 1, 1)


def _as_utc_start(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=timezone.utc)


def _context_scope(current_user: User) -> Optional[FinancialContext]:
    """Admin vê tudo; membro vê apenas o contexto Casa (HOUSEHOLD)."""
    if current_user.role == UserRole.ADMIN:
        return None
    return FinancialContext.HOUSEHOLD


def _scope_account(query, ctx: Optional[FinancialContext]):
    if ctx is not None:
        query = query.where(Account.owner_context == ctx)
    return query


def _to_decimal(value) -> Decimal:
    if value is None:
        return Decimal("0.00")
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


async def _cash_balance(db: AsyncSession, ctx: Optional[FinancialContext]) -> Decimal:
    stmt = select(func.coalesce(func.sum(Account.current_balance), 0)).select_from(Account).where(
        Account.is_active.is_(True),
        Account.is_hidden.is_(False),
        Account.type.in_((AccountType.BANK, AccountType.OTHER)),
    )
    stmt = _scope_account(stmt, ctx)
    return _to_decimal((await db.execute(stmt)).scalar_one())


async def _investments_balance(
    db: AsyncSession,
    ctx: Optional[FinancialContext],
    classes: Optional[Tuple[str, ...]] = None,
) -> Decimal:
    stmt = (
        select(func.coalesce(func.sum(Investment.balance), 0))
        .select_from(Investment)
        .join(Account, Investment.account_id == Account.id)
        .outerjoin(AssetClass, Investment.asset_class_id == AssetClass.id)
        .where(Account.is_hidden.is_(False))
    )
    if ctx is not None:
        stmt = stmt.where(Account.owner_context == ctx)
    if classes is not None:
        stmt = stmt.where(AssetClass.code.in_(classes))
    return _to_decimal((await db.execute(stmt)).scalar_one())


async def _credit_card_debt(db: AsyncSession, ctx: Optional[FinancialContext]) -> Decimal:
    stmt = select(Bill).options(selectinload(Bill.account)).where(Bill.status.in_(BILL_OPEN_STATUSES))
    bills = (await db.execute(stmt)).scalars().all()
    total = Decimal("0.00")
    for bill in bills:
        account = bill.account
        if account is None or account.is_hidden:
            continue
        if ctx is not None:
            owner = account.owner_context.value if hasattr(account.owner_context, "value") else str(account.owner_context)
            if owner.upper() != ctx.value:
                continue
        remaining = max(Decimal("0.00"), _to_decimal(bill.total_amount) - _to_decimal(bill.paid_amount))
        total += remaining
    return total


@router.get("/emergency-reserve", response_model=EmergencyReserveResponse)
async def get_emergency_reserve(
    target_months: int = Query(6, ge=3, le=12, description="Meses de gastos essenciais que a reserva deve cobrir (3 a 6 recomendado)."),
    lookback_months: int = Query(3, ge=1, le=12, description="Meses fechados usados para a média de gastos essenciais."),
    include_renda_fixa: bool = Query(True, description="Considera investimentos de Renda Fixa como elegíveis para a reserva."),
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_user_or_hermes_token),
):
    """
    Calcula a reserva de emergência:
    - Gasto essencial médio dos últimos N meses fechados (categorias marcadas como essenciais).
    - Saldo elegível = saldo em contas bancárias ativas e não ocultas + Renda Fixa (opcional).
    - Meses de cobertura, alvo e quanto falta.
    """
    ctx = _context_scope(current_user)
    today = date.today()
    window_end = _month_start(today)
    window_start = _add_months(window_end, -lookback_months)

    stmt = (
        select(Category.name, func.coalesce(func.sum(Transaction.amount), 0))
        .select_from(Transaction)
        .join(Account, Transaction.account_id == Account.id)
        .join(Category, Transaction.category_id == Category.id)
        .where(
            Transaction.type == TransactionType.EXPENSE,
            Transaction.status == TransactionStatus.POSTED,
            Transaction.deleted_at.is_(None),
            Transaction.is_internal_transfer.is_(False),
            Transaction.is_ignored_in_analytics.is_(False),
            Transaction.date >= _as_utc_start(window_start),
            Transaction.date < _as_utc_start(window_end),
            Category.is_essential.is_(True),
            Account.is_hidden.is_(False),
        )
    )
    if ctx is not None:
        stmt = stmt.where(Account.owner_context == ctx)
    stmt = stmt.group_by(Category.name).order_by(Category.name)

    rows = (await db.execute(stmt)).all()
    # Despesas são armazenadas com valor negativo; estornos positivos reduzem o gasto do mês.
    # Categorias marcadas como essenciais mas com nome de Investimento são aportes (poupança), não gasto de vida.
    essential_categories: List[str] = []
    essential_total = Decimal("0.00")
    for name, amount in rows:
        if "investimento" in name.lower():
            continue
        net_spend = max(Decimal("0.00"), -_to_decimal(amount))
        essential_categories.append(name)
        essential_total += net_spend
    essential_avg = (essential_total / Decimal(lookback_months)).quantize(Decimal("0.01"))

    cash = await _cash_balance(db, ctx)
    eligible_investments = (
        await _investments_balance(db, ctx, ELIGIBLE_INVESTMENT_CLASSES) if include_renda_fixa else Decimal("0.00")
    )
    eligible = cash + eligible_investments
    target = (essential_avg * Decimal(target_months)).quantize(Decimal("0.01"))
    shortfall = max(Decimal("0.00"), target - eligible)

    notes: List[str] = []
    if include_renda_fixa:
        notes.append(
            "Renda Fixa foi incluída como elegível por hipótese; o Hub ainda não registra liquidez diária por ativo."
        )
        notes.append(
            "Cripto, ações, FIIs, fundos, previdência e ativos internacionais não entram na reserva."
        )
    notes.append(
        "Aportes na categoria cujo nome contém 'Investimento' são excluídos dos gastos essenciais, mesmo se marcados como essenciais."
    )
    if not essential_categories:
        notes.append("Nenhuma despesa essencial encontrada na janela; marque categorias como essenciais para melhorar o cálculo.")

    if essential_avg <= 0:
        covered_months = None
        status = "SEM_DADOS"
    else:
        covered_months = float((eligible / essential_avg).quantize(Decimal("0.01")))
        if eligible >= target:
            status = "OK"
        elif eligible >= (essential_avg * Decimal(3)):
            status = "PARCIAL"
        else:
            status = "BAIXO"

    return EmergencyReserveResponse(
        reference_date=today,
        lookback_months=lookback_months,
        target_months=target_months,
        essential_monthly_avg=essential_avg,
        target_amount=target,
        cash_balance=cash,
        eligible_investments=eligible_investments,
        eligible_balance=eligible,
        covered_months=covered_months,
        shortfall=shortfall,
        status=status,
        essential_categories=essential_categories,
        notes=notes,
    )


@router.get("/net-worth", response_model=NetWorthResponse)
async def get_net_worth(
    months: int = Query(12, ge=1, le=60, description="Meses de série histórica a partir dos snapshots patrimoniais."),
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_user_or_hermes_token),
):
    """
    Balanço patrimonial atual e série mensal:
    - Ativos: saldo em contas + investimentos (contas ocultas fora).
    - Passivos: faturas em aberto/fechadas/vencidas ainda não pagas.
    - Patrimônio líquido = ativos - passivos.
    """
    ctx = _context_scope(current_user)
    today = date.today()

    cash = await _cash_balance(db, ctx)
    investments = await _investments_balance(db, ctx)
    card_debt = await _credit_card_debt(db, ctx)
    other_debts = Decimal("0.00")  # O Hub ainda não tem cadastro de empréstimos/financiamentos.
    total_assets = cash + investments
    total_liabilities = card_debt + other_debts
    net_worth = total_assets - total_liabilities

    series_start = _add_months(_month_start(today), -(months - 1))
    snap_stmt = (
        select(WealthSnapshot)
        .where(WealthSnapshot.snapshot_date >= series_start)
        .order_by(WealthSnapshot.snapshot_date.asc())
    )
    snapshots = (await db.execute(snap_stmt)).scalars().all()

    by_month = {}
    for snap in snapshots:
        by_month[snap.snapshot_date.strftime("%Y-%m")] = snap

    series: List[NetWorthMonth] = []
    previous_net: Optional[Decimal] = None
    for month in sorted(by_month):
        snap = by_month[month]
        if current_user.role == UserRole.ADMIN:
            month_net = _to_decimal(snap.net_worth)
            month_cash = _to_decimal(snap.cash_balance)
            month_inv = _to_decimal(snap.investment_balance)
            month_debt = _to_decimal(snap.credit_card_debt)
        else:
            month_net = _to_decimal(snap.household_net_worth)
            month_cash = Decimal("0.00")
            month_inv = Decimal("0.00")
            month_debt = Decimal("0.00")

        change: Optional[Decimal] = None
        change_pct: Optional[float] = None
        if previous_net is not None:
            change = (month_net - previous_net).quantize(Decimal("0.01"))
            if previous_net != 0:
                change_pct = float(((month_net - previous_net) / abs(previous_net) * 100).quantize(Decimal("0.01")))
        previous_net = month_net

        series.append(
            NetWorthMonth(
                month=month,
                snapshot_date=snap.snapshot_date,
                cash_balance=month_cash,
                investment_balance=month_inv,
                credit_card_debt=month_debt,
                net_worth=month_net,
                change_from_previous=change,
                change_pct_from_previous=change_pct,
            )
        )

    notes = [
        "Passivos consideram apenas faturas de cartão abertas, fechadas ou vencidas ainda não pagas; empréstimos e financiamentos não são cadastrados no Hub.",
    ]

    return NetWorthResponse(
        reference_date=today,
        cash_balance=cash,
        investment_balance=investments,
        total_assets=total_assets,
        credit_card_debt=card_debt,
        other_debts=other_debts,
        total_liabilities=total_liabilities,
        net_worth=net_worth,
        monthly_series=series,
        notes=notes,
    )
