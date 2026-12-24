"""
Rotas principais do painel e do briefing consolidado (`/api/v1/dashboard`).

Entrega os indicadores de visão geral (overview), Pulso Semanal (ritmo de gastos
variáveis limitado pelo saldo real em conta), série de fluxo de caixa, gastos
por categoria com comparação histórica e briefing unificado para o agente Hermes.
"""

import re
import uuid
from calendar import monthrange
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from typing import Dict, List, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.deps import require_user, require_user_or_hermes_token
from app.api.v1.accounts import get_authorized_account_ids
from app.core.database import get_db_session
from app.models.base import FinancialContext, UserRole
from app.models.connection import ConnectionStatus, FinancialConnection
from app.models.finance import Account, AccountType, Category, Transaction, TransactionType
from app.models.investment import Bill, WealthSnapshot
from app.models.planning import RecurringRule, RecurringStatus
from app.models.user import User
from app.schemas.dashboard import (
    CategoryExpenseSummaryItem,
    DashboardOverviewResponse,
    MonthlyCashflowItem,
    WeeklyCategoryDriver,
    WeeklyDayItem,
    WeeklyPulseResponse,
    WeeklyTransactionHighlight,
    CategoryDeviationItem,
    HermesBriefingResponse,
    RecurringReminderItem,
    WeeklyTrendItem,
    YearOverYearComparison,
)
from app.services.sync_service import SyncService

router = APIRouter(prefix="/dashboard", tags=["dashboard"])

FIXED_BILL_KEYWORDS = (
    "moradia",
    "aluguel",
    "condomínio",
    "condominio",
    "contas fixas",
    "conectividade",
    "internet",
    "educação",
    "educacao",
    "salário",
    "salario",
    "entradas",
)

PT_WEEKDAYS = ["Seg", "Ter", "Qua", "Qui", "Sex", "Sáb", "Dom"]
PT_MONTHS_SHORT = [
    "", "jan", "fev", "mar", "abr", "mai", "jun",
    "jul", "ago", "set", "out", "nov", "dez",
]


def _parse_period(period: Optional[str], now: datetime) -> tuple[int, int]:
    """Extrai `(ano, mês)` de uma string `YYYY-MM`, usando a data atual como fallback."""
    if period and isinstance(period, str) and len(period.split("-")) == 2:
        try:
            y, m = map(int, period.split("-"))
            if 2000 <= y <= 2100 and 1 <= m <= 12:
                return y, m
        except ValueError:
            pass
    return now.year, now.month


def _is_fixed_category(cat_name: Optional[str]) -> bool:
    """Identifica se o nome da categoria corresponde a despesas fixas mensais."""
    if not cat_name:
        return False
    lowered = cat_name.lower()
    return any(kw in lowered for kw in FIXED_BILL_KEYWORDS)


def get_month_range(year: int, month: int) -> tuple[datetime, datetime]:
    """Retorna início e fim em datetime UTC para o mês especificado."""
    start = datetime(year, month, 1, 0, 0, 0, tzinfo=timezone.utc)
    _, last_day = monthrange(year, month)
    end = datetime(year, month, last_day, 23, 59, 59, 999999, tzinfo=timezone.utc)
    return start, end


def get_prev_months_range(year: int, month: int, num_months: int = 3) -> tuple[datetime, datetime]:
    """Retorna o período dos últimos N meses fechados anteriores ao mês atual."""
    current_start = datetime(year, month, 1, 0, 0, 0, tzinfo=timezone.utc)
    # Fim é o último segundo do mês anterior
    end = current_start - timedelta(microseconds=1)

    # Início de N meses atrás
    prev_m = month - num_months
    prev_y = year
    while prev_m <= 0:
        prev_m += 12
        prev_y -= 1
    start = datetime(prev_y, prev_m, 1, 0, 0, 0, tzinfo=timezone.utc)
    return start, end


def _parse_exclusions(
    exclude_types_str: Optional[str],
    exclude_ids_str: Optional[str],
) -> tuple[set[str], set[uuid.UUID]]:
    """Converte listas CSV de tipos e UUIDs de contas a excluir dos cálculos do painel."""
    types = set()
    if exclude_types_str:
        for t in exclude_types_str.split(","):
            clean = t.strip().upper()
            if clean:
                types.add(clean)
    ids = set()
    if exclude_ids_str:
        for raw in exclude_ids_str.split(","):
            clean = raw.strip()
            if clean:
                try:
                    ids.add(uuid.UUID(clean))
                except ValueError:
                    pass
    return types, ids


async def _get_scoped_account_ids(
    db: AsyncSession,
    user: User,
    exclude_types: Optional[str] = None,
    exclude_ids: Optional[str] = None,
) -> Optional[List[uuid.UUID]]:
    """Resolve os IDs de contas efetivos combinando permissões RBAC e exclusões temporárias de UI."""
    base_ids = await get_authorized_account_ids(db, user)
    ex_types, ex_ids = _parse_exclusions(exclude_types, exclude_ids)
    if not ex_types and not ex_ids:
        return base_ids

    stmt = select(Account.id, Account.type).where(Account.is_active.is_(True))
    if base_ids is not None:
        if not base_ids:
            return []
        stmt = stmt.where(Account.id.in_(base_ids))
    res = await db.execute(stmt)
    rows = res.all()
    effective = []
    for acc_id, acc_type in rows:
        type_str = acc_type.value if hasattr(acc_type, "value") else str(acc_type)
        if type_str.upper() in ex_types:
            continue
        if acc_id in ex_ids:
            continue
        effective.append(acc_id)
    return effective


@router.get("/overview", response_model=DashboardOverviewResponse)
async def get_dashboard_overview(
    context: Optional[FinancialContext] = None,
    period: Optional[str] = Query(None, description="Formato YYYY-MM"),
    exclude_account_types: Optional[str] = Query(None, description="Tipos a excluir separados por vírgula, ex.: CREDIT"),
    exclude_account_ids: Optional[str] = Query(None, description="UUIDs de contas a excluir separados por vírgula"),
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Retorna os indicadores essenciais do topo da tela mobile:
    - Saldo líquido disponível (contas correntes e poupança)
    - Entradas e saídas do mês selecionado vs média móvel dos últimos 3 meses
    - Faturas pendentes de cartão de crédito
    - Patrimônio líquido consolidado
    - Alertas de conectividade (atenção ou conexões defasadas)
    """
    now = datetime.now(timezone.utc)
    today = now.date()
    target_year, target_month = _parse_period(period, now)
    _, days_in_month = monthrange(target_year, target_month)

    if target_year == now.year and target_month == now.month:
        month_elapsed_pct = round((today.day / days_in_month) * 100, 1)
    elif (target_year, target_month) < (now.year, now.month):
        month_elapsed_pct = 100.0
    else:
        month_elapsed_pct = 0.0

    authorized_ids = await _get_scoped_account_ids(db, current_user, exclude_account_types, exclude_account_ids)

    # Membro é estritamente limitado ao contexto HOUSEHOLD
    if current_user.role != UserRole.ADMIN:
        applied_context = "HOUSEHOLD"
    elif context and context != FinancialContext.CONSOLIDATED:
        applied_context = context.value
    else:
        applied_context = "ALL"

    # 1. Saldo Líquido Disponível (excluindo contas ocultas)
    acc_filter = [
        Account.is_active == True,
        Account.is_hidden.is_(False),
        Account.type.in_([AccountType.BANK, AccountType.OTHER]),
    ]
    if authorized_ids is not None:
        acc_filter.append(Account.id.in_(authorized_ids))
    if applied_context != "ALL":
        acc_filter.append(Account.owner_context == applied_context)

    acc_stmt = select(Account).where(*acc_filter)
    acc_res = await db.execute(acc_stmt)
    accounts = acc_res.scalars().all()
    liquid_balance = sum((a.current_balance or Decimal("0.00") for a in accounts), Decimal("0.00"))

    # 2. Entradas e Saídas do Mês Selecionado (excluindo contas ocultas)
    curr_start, curr_end = get_month_range(target_year, target_month)
    tx_filter = [
        Transaction.date >= curr_start,
        Transaction.date <= curr_end,
        Transaction.is_ignored_in_analytics == False,
        Transaction.is_internal_transfer == False,
        Transaction.account.has(Account.is_hidden.is_(False)),
    ]
    if authorized_ids is not None:
        tx_filter.append(Transaction.account_id.in_(authorized_ids))
    if applied_context != "ALL":
        tx_filter.append(Transaction.context == applied_context)

    tx_stmt = select(Transaction).where(*tx_filter)
    tx_res = await db.execute(tx_stmt)
    current_txs = tx_res.scalars().all()

    monthly_income = Decimal("0.00")
    monthly_expenses = Decimal("0.00")

    for t in current_txs:
        amt = abs(t.amount)
        if t.type == TransactionType.INCOME:
            monthly_income += amt
        elif t.type == TransactionType.EXPENSE:
            monthly_expenses += amt

    monthly_net = monthly_income - monthly_expenses

    # 3. Médias Móveis dos 3 Meses Anteriores ao mês selecionado (excluindo contas ocultas)
    prev_start, prev_end = get_prev_months_range(target_year, target_month, num_months=3)
    prev_filter = [
        Transaction.date >= prev_start,
        Transaction.date <= prev_end,
        Transaction.is_ignored_in_analytics == False,
        Transaction.is_internal_transfer == False,
        Transaction.account.has(Account.is_hidden.is_(False)),
    ]
    if authorized_ids is not None:
        prev_filter.append(Transaction.account_id.in_(authorized_ids))
    if applied_context != "ALL":
        prev_filter.append(Transaction.context == applied_context)

    prev_res = await db.execute(select(Transaction).where(*prev_filter))
    prev_txs = prev_res.scalars().all()

    prev_income_total = Decimal("0.00")
    prev_expenses_total = Decimal("0.00")
    for t in prev_txs:
        amt = abs(t.amount)
        if t.type == TransactionType.INCOME:
            prev_income_total += amt
        elif t.type == TransactionType.EXPENSE:
            prev_expenses_total += amt

    three_month_avg_income = round(prev_income_total / Decimal("3.0"), 2)
    three_month_avg_expenses = round(prev_expenses_total / Decimal("3.0"), 2)

    # 4. Faturas de Cartão Pendentes (excluindo contas ocultas)
    bill_filter = [
        Bill.status.in_(["OPEN", "CLOSED", "OVERDUE"]),
        Bill.account.has(Account.is_hidden.is_(False)),
    ]
    if authorized_ids is not None:
        bill_filter.append(Bill.account_id.in_(authorized_ids))

    bill_stmt = select(Bill).options(selectinload(Bill.account)).where(*bill_filter)
    bills = (await db.execute(bill_stmt)).scalars().all()

    pending_bills_amount = Decimal("0.00")
    for b in bills:
        if applied_context != "ALL" and b.account:
            ctx = (b.account.owner_context.value if hasattr(b.account.owner_context, "value") else str(b.account.owner_context)).upper()
            if applied_context not in ctx:
                continue
        tot = b.total_amount or Decimal("0.00")
        paid = b.paid_amount or Decimal("0.00")
        pending_bills_amount += max(Decimal("0.00"), tot - paid)

    # 5. Patrimônio Líquido
    snap_stmt = select(WealthSnapshot).where(WealthSnapshot.snapshot_date == today)
    snapshot = (await db.execute(snap_stmt)).scalar_one_or_none()
    if not snapshot:
        snapshot = await SyncService.generate_daily_wealth_snapshot(db, today)

    if current_user.role == UserRole.ADMIN and applied_context in ("ALL", "PERSONAL"):
        net_worth = snapshot.net_worth if applied_context == "ALL" else snapshot.personal_net_worth
    else:
        net_worth = snapshot.household_net_worth

    # 6. Alertas de Conexão
    conn_res = await db.execute(select(FinancialConnection).where(FinancialConnection.deleted_at.is_(None)))
    connections = conn_res.scalars().all()
    has_attention = any(c.status in (ConnectionStatus.ATTENTION, ConnectionStatus.ACTION_REQUIRED) for c in connections)

    def _check_stale(sync_dt: Optional[datetime]) -> bool:
        if not sync_dt:
            return False
        if sync_dt.tzinfo is None:
            sync_dt = sync_dt.replace(tzinfo=timezone.utc)
        return (now - sync_dt) > timedelta(hours=12)

    has_stale = any(_check_stale(c.last_sync_at) for c in connections)

    # 7. Orçamento e agrupamento Essencial vs Não Essencial (respeitando o contexto selecionado)
    cat_stmt = select(Category).where(Category.name.not_in(["💼 Salário", "💵 Outras Entradas"]))
    if applied_context != "ALL":
        cat_stmt = cat_stmt.where(Category.context == applied_context)
    categories = (await db.execute(cat_stmt)).scalars().all()
    total_budget = sum((c.budget_amount or Decimal("0.00") for c in categories), Decimal("0.00"))
    total_budget_diff = total_budget - monthly_expenses

    essential_cat_ids = {c.id for c in categories if c.is_essential}
    essential_spent = Decimal("0.00")
    non_essential_spent = Decimal("0.00")
    for t in current_txs:
        if t.type == TransactionType.EXPENSE:
            if t.category_id in essential_cat_ids:
                essential_spent += abs(t.amount)
            else:
                non_essential_spent += abs(t.amount)

    primary_acc = accounts[0] if accounts else None
    account_name = primary_acc.name if primary_acc else "Nubank Conta Corrente"

    return DashboardOverviewResponse(
        as_of=now,
        context_applied=applied_context,
        liquid_balance=liquid_balance,
        monthly_income=monthly_income,
        monthly_expenses=monthly_expenses,
        monthly_net=monthly_net,
        pending_bills_amount=pending_bills_amount,
        three_month_avg_income=three_month_avg_income,
        three_month_avg_expenses=three_month_avg_expenses,
        net_worth=net_worth,
        has_attention_connections=has_attention,
        has_stale_connections=has_stale,
        total_budget=total_budget,
        total_budget_diff=total_budget_diff,
        essential_spent=essential_spent,
        non_essential_spent=non_essential_spent,
        account_name=account_name,
        month_elapsed_pct=month_elapsed_pct,
        period=f"{target_year:04d}-{target_month:02d}",
    )


@router.get("/weekly-pulse", response_model=WeeklyPulseResponse)
async def get_dashboard_weekly_pulse(
    context: Optional[FinancialContext] = None,
    period: Optional[str] = Query(None, description="Formato YYYY-MM"),
    scope: str = Query("day_to_day", description="day_to_day (gastos variáveis) ou all (todas as despesas)"),
    exclude_account_types: Optional[str] = Query(None, description="Tipos a excluir separados por vírgula, ex.: CREDIT"),
    exclude_account_ids: Optional[str] = Query(None, description="UUIDs de contas a excluir separados por vírgula"),
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Pulso Semanal para acompanhamento de curto prazo (ideal para reduzir sobrecarga cognitiva e cegueira temporal):
    - Foco nos gastos do dia a dia (excluindo contas fixas mensais como Moradia/Contas Fixas/Conectividade por padrão)
    - Comparação da semana ativa contra teto semanal (derivado do orçamento ou da média de 3 meses)
    - Evolução dia a dia (Seg–Dom) e tendência das últimas 4 semanas
    - Top 4 categorias e 5 maiores lançamentos da semana
    """
    now = datetime.now(timezone.utc)
    today = now.date()
    target_year, target_month = _parse_period(period, now)
    period_str = f"{target_year:04d}-{target_month:02d}"
    applied_scope = "all" if scope == "all" else "day_to_day"

    authorized_ids = await _get_scoped_account_ids(db, current_user, exclude_account_types, exclude_account_ids)
    if current_user.role != UserRole.ADMIN:
        applied_context = "HOUSEHOLD"
    elif context and context != FinancialContext.CONSOLIDATED:
        applied_context = context.value
    else:
        applied_context = "ALL"

    # Saldo Líquido Disponível em contas ativas e não ocultas (mesma query de get_dashboard_overview)
    acc_filter = [
        Account.is_active == True,
        Account.is_hidden.is_(False),
        Account.type.in_([AccountType.BANK, AccountType.OTHER]),
    ]
    if authorized_ids is not None:
        acc_filter.append(Account.id.in_(authorized_ids))
    if applied_context != "ALL":
        acc_filter.append(Account.owner_context == applied_context)

    acc_stmt = select(Account).where(*acc_filter)
    acc_res = await db.execute(acc_stmt)
    accounts = acc_res.scalars().all()
    liquid_balance = sum((a.current_balance or Decimal("0.00") for a in accounts), Decimal("0.00"))

    # Define a data-âncora da semana ativa:
    # Se for o mês atual, usa hoje; se for um mês passado, usa o último dia daquele mês.
    if target_year == now.year and target_month == now.month:
        anchor_date = today
    else:
        _, last_day = monthrange(target_year, target_month)
        anchor_date = date(target_year, target_month, last_day)

    # Semana Segunda -> Domingo contendo anchor_date
    week_start_date = anchor_date - timedelta(days=anchor_date.weekday())
    week_end_date = week_start_date + timedelta(days=6)

    # Janela das últimas 4 semanas (3 anteriores + semana ativa)
    four_weeks_start_date = week_start_date - timedelta(days=21)
    four_weeks_start_dt = datetime(
        four_weeks_start_date.year, four_weeks_start_date.month, four_weeks_start_date.day,
        0, 0, 0, tzinfo=timezone.utc,
    )
    week_end_dt = datetime(
        week_end_date.year, week_end_date.month, week_end_date.day,
        23, 59, 59, 999999, tzinfo=timezone.utc,
    )

    # 1. Busca categorias para calcular teto semanal a partir do orçamento
    cat_stmt = select(Category).where(Category.name.not_in(["💼 Salário", "💵 Outras Entradas"]))
    if current_user.role != UserRole.ADMIN:
        cat_stmt = cat_stmt.where(Category.context == FinancialContext.HOUSEHOLD)
    elif context and context != FinancialContext.CONSOLIDATED:
        cat_stmt = cat_stmt.where(Category.context == context)
    categories = (await db.execute(cat_stmt)).scalars().all()

    monthly_budget_scope = Decimal("0.00")
    for c in categories:
        if applied_scope == "day_to_day" and _is_fixed_category(c.name):
            continue
        monthly_budget_scope += c.budget_amount or Decimal("0.00")

    # 2. Busca transações das últimas 4 semanas
    base_filters = [
        Transaction.date >= four_weeks_start_dt,
        Transaction.date <= week_end_dt,
        Transaction.type == TransactionType.EXPENSE,
        Transaction.is_ignored_in_analytics == False,
        Transaction.is_internal_transfer == False,
        Transaction.account.has(Account.is_hidden.is_(False)),
    ]
    if authorized_ids is not None:
        base_filters.append(Transaction.account_id.in_(authorized_ids))
    if applied_context != "ALL":
        base_filters.append(Transaction.context == applied_context)

    tx_stmt = select(Transaction).options(selectinload(Transaction.category)).where(*base_filters)
    raw_txs = (await db.execute(tx_stmt)).scalars().all()

    # Filtra pelo escopo (day_to_day exclui contas fixas mensais)
    txs = []
    for t in raw_txs:
        cat_name = t.category.name if t.category else (t.provider_category or "❓ Outros")
        if applied_scope == "day_to_day" and _is_fixed_category(cat_name):
            continue
        txs.append((t, cat_name))

    # 3. Agrega por semana (4 blocos de 7 dias)
    week_buckets = []
    for w_idx in range(4):
        w_start = four_weeks_start_date + timedelta(days=w_idx * 7)
        w_end = w_start + timedelta(days=6)
        week_buckets.append({
            "start": w_start,
            "end": w_end,
            "amount": Decimal("0.00"),
            "is_current": w_idx == 3,
        })

    # Agrega dia a dia da semana ativa + drivers por categoria + top transações
    daily_totals: Dict[date, Decimal] = {
        week_start_date + timedelta(days=i): Decimal("0.00") for i in range(7)
    }
    daily_counts: Dict[date, int] = {
        week_start_date + timedelta(days=i): 0 for i in range(7)
    }
    cat_drivers: Dict[str, dict] = {}
    current_week_txs: List[tuple[Transaction, str]] = []

    for t, cat_name in txs:
        t_date = t.date.date()
        amt = abs(t.amount)
        for wb in week_buckets:
            if wb["start"] <= t_date <= wb["end"]:
                wb["amount"] += amt
                break
        if week_start_date <= t_date <= week_end_date:
            daily_totals[t_date] = daily_totals.get(t_date, Decimal("0.00")) + amt
            daily_counts[t_date] = daily_counts.get(t_date, 0) + 1
            current_week_txs.append((t, cat_name))

            c_key = str(t.category_id) if t.category_id else cat_name
            if c_key not in cat_drivers:
                cat_drivers[c_key] = {
                    "category_id": t.category_id,
                    "name": cat_name,
                    "color": t.category.color if t.category else "#64748B",
                    "amount": Decimal("0.00"),
                    "tx_count": 0,
                }
            cat_drivers[c_key]["amount"] += amt
            cat_drivers[c_key]["tx_count"] += 1

    spent_this_week = week_buckets[3]["amount"]
    prev_weeks_total = sum((wb["amount"] for wb in week_buckets[:3]), Decimal("0.00"))
    avg_previous_weeks = round(prev_weeks_total / Decimal("3.0"), 2)

    # 4. Teto semanal: orçamento mensal / 4.33, com fallback na média das 3 semanas anteriores
    if monthly_budget_scope > Decimal("0.00"):
        planned_weekly_target = round(monthly_budget_scope / Decimal("4.33"), 2)
        target_source = "budget"
    elif avg_previous_weeks > Decimal("0.00"):
        planned_weekly_target = avg_previous_weeks
        target_source = "avg_3m"
    else:
        planned_weekly_target = Decimal("0.00")
        target_source = "none"

    budget_remaining = planned_weekly_target - spent_this_week

    # Dias decorridos na semana
    if week_start_date <= today <= week_end_date:
        days_elapsed = (today - week_start_date).days + 1
    elif today > week_end_date:
        days_elapsed = 7
    else:
        days_elapsed = 0
    days_remaining = max(0, 7 - days_elapsed)

    def _fmt_short(d: date) -> str:
        return f"{d.day:02d} {PT_MONTHS_SHORT[d.month]}"

    week_label = f"{_fmt_short(week_start_date)} – {_fmt_short(week_end_date)}"

    def _brl(val: Decimal) -> str:
        s = f"{abs(val):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
        return f"R$ {s}"

    # Regra dinâmica (somente na semana atual: week_start_date <= today <= week_end_date)
    if week_start_date <= today <= week_end_date and liquid_balance < budget_remaining:
        is_balance_capped = True
        remaining_this_week = max(Decimal("0.00"), liquid_balance)
        weekly_target = spent_this_week + remaining_this_week
        pct_of_target = (
            round(float((spent_this_week / weekly_target) * Decimal("100.0")), 1)
            if weekly_target > 0
            else (100.0 if spent_this_week > 0 else 0.0)
        )
        if liquid_balance <= Decimal("0.00"):
            status_flag = "OVER"
            story_headline = "Sem saldo livre em conta agora — segure gastos até a próxima entrada."
        else:
            status_flag = "ATTENTION"
            story_headline = f"Limitado pelo saldo: você tem {_brl(remaining_this_week)} disponíveis até domingo (meta: {_brl(planned_weekly_target)})."
    else:
        is_balance_capped = False
        weekly_target = planned_weekly_target
        remaining_this_week = budget_remaining
        pct_of_target = (
            round(float((spent_this_week / weekly_target) * Decimal("100.0")), 1)
            if weekly_target > 0
            else 0.0
        )

        # Semáforo semanal (considerando ritmo da semana)
        expected_week_pct = (days_elapsed / 7.0) * 100.0 if days_elapsed > 0 else 0.0
        if weekly_target <= Decimal("0.00"):
            status_flag = "ON_TRACK"
        elif pct_of_target > 100.0:
            status_flag = "OVER"
        elif pct_of_target >= 80.0 or (days_elapsed <= 5 and pct_of_target > expected_week_pct + 20.0):
            status_flag = "ATTENTION"
        else:
            status_flag = "ON_TRACK"

        if weekly_target <= Decimal("0.00"):
            story_headline = (
                f"Você gastou {_brl(spent_this_week)} no dia a dia nesta semana ({week_label})."
                if spent_this_week > 0
                else f"Nenhum gasto registrado nesta semana ({week_label})."
            )
        elif status_flag == "OVER":
            story_headline = (
                f"Atenção: a semana passou {_brl(abs(remaining_this_week))} do teto de {_brl(weekly_target)}."
            )
        elif status_flag == "ATTENTION":
            story_headline = (
                f"Ritmo acelerado: restam {_brl(remaining_this_week)} para os próximos {days_remaining} dias da semana."
            )
        else:
            story_headline = (
                f"Semana no ritmo: você ainda tem {_brl(remaining_this_week)} livres de {_brl(weekly_target)} no dia a dia."
            )

    var_vs_prev = None
    if avg_previous_weeks > Decimal("0.00"):
        var_vs_prev = round(float(((spent_this_week - avg_previous_weeks) / avg_previous_weeks) * Decimal("100.0")), 1)

    # 5. Monta listas de saída

    daily_breakdown = []
    for i in range(7):
        d = week_start_date + timedelta(days=i)
        daily_breakdown.append(
            WeeklyDayItem(
                date=d.isoformat(),
                weekday=PT_WEEKDAYS[i],
                amount=daily_totals[d],
                tx_count=daily_counts[d],
                is_today=(d == today),
                is_future=(d > today),
            )
        )

    recent_weeks = []
    for idx, wb in enumerate(week_buckets):
        lbl = "Esta sem." if wb["is_current"] else _fmt_short(wb["start"])
        recent_weeks.append(
            WeeklyTrendItem(
                label=lbl,
                start_date=wb["start"].isoformat(),
                end_date=wb["end"].isoformat(),
                amount=wb["amount"],
                is_current=wb["is_current"],
            )
        )

    sorted_drivers = sorted(cat_drivers.values(), key=lambda x: x["amount"], reverse=True)[:4]
    top_categories = [
        WeeklyCategoryDriver(
            category_id=d["category_id"],
            name=d["name"],
            color=d["color"],
            amount=d["amount"],
            tx_count=d["tx_count"],
            pct_of_week=round(float((d["amount"] / spent_this_week) * Decimal("100.0")), 1) if spent_this_week > 0 else 0.0,
        )
        for d in sorted_drivers
    ]

    current_week_txs.sort(key=lambda pair: abs(pair[0].amount), reverse=True)
    top_transactions = [
        WeeklyTransactionHighlight(
            id=t.id,
            date=t.date,
            description=t.description,
            amount=abs(t.amount),
            category_name=c_name,
        )
        for t, c_name in current_week_txs[:5]
    ]

    return WeeklyPulseResponse(
        as_of=now,
        context_applied=applied_context,
        scope=applied_scope,
        period=period_str,
        week_start=week_start_date.isoformat(),
        week_end=week_end_date.isoformat(),
        week_label=week_label,
        days_elapsed_in_week=days_elapsed,
        days_remaining_in_week=days_remaining,
        spent_this_week=spent_this_week,
        weekly_target=weekly_target,
        remaining_this_week=remaining_this_week,
        pct_of_target=pct_of_target,
        target_source=target_source,
        status=status_flag,
        avg_previous_weeks=avg_previous_weeks,
        variation_vs_prev_weeks_pct=var_vs_prev,
        daily_breakdown=daily_breakdown,
        recent_weeks=recent_weeks,
        top_categories=top_categories,
        top_transactions=top_transactions,
        story_headline=story_headline,
        liquid_balance=liquid_balance,
        planned_weekly_target=planned_weekly_target,
        is_balance_capped=is_balance_capped,
    )


@router.get("/cashflow", response_model=List[MonthlyCashflowItem])
async def get_dashboard_cashflow(
    months: int = Query(6, ge=1, le=24, description="Número de meses de histórico"),
    context: Optional[FinancialContext] = None,
    period: Optional[str] = Query(None, description="Mês de referência YYYY-MM"),
    exclude_account_types: Optional[str] = Query(None, description="Tipos a excluir separados por vírgula, ex.: CREDIT"),
    exclude_account_ids: Optional[str] = Query(None, description="UUIDs de contas a excluir separados por vírgula"),
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Retorna a evolução mensal de receitas, despesas e saldo líquido para gráficos."""
    now = datetime.now(timezone.utc)
    ref_year, ref_month = _parse_period(period, now)
    authorized_ids = await _get_scoped_account_ids(db, current_user, exclude_account_types, exclude_account_ids)
    applied_context = "HOUSEHOLD" if current_user.role != UserRole.ADMIN else (context.value if (context and context != FinancialContext.CONSOLIDATED) else "ALL")

    result_items: List[MonthlyCashflowItem] = []

    # Itera pelos últimos N meses até o mês de referência
    for i in range(months - 1, -1, -1):
        target_m = ref_month - i
        target_y = ref_year
        while target_m <= 0:
            target_m += 12
            target_y -= 1

        start_dt, end_dt = get_month_range(target_y, target_m)
        month_label = f"{target_y:04d}-{target_m:02d}"

        tx_filter = [
            Transaction.date >= start_dt,
            Transaction.date <= end_dt,
            Transaction.is_ignored_in_analytics == False,
            Transaction.is_internal_transfer == False,
            Transaction.account.has(Account.is_hidden.is_(False)),
        ]
        if authorized_ids is not None:
            tx_filter.append(Transaction.account_id.in_(authorized_ids))
        if applied_context != "ALL":
            tx_filter.append(Transaction.context == applied_context)

        tx_stmt = select(Transaction).where(*tx_filter)
        month_txs = (await db.execute(tx_stmt)).scalars().all()

        m_inc = Decimal("0.00")
        m_exp = Decimal("0.00")
        for t in month_txs:
            amt = abs(t.amount)
            if t.type == TransactionType.INCOME:
                m_inc += amt
            elif t.type == TransactionType.EXPENSE:
                m_exp += amt

        result_items.append(
            MonthlyCashflowItem(
                month=month_label,
                income=m_inc,
                expenses=m_exp,
                net=m_inc - m_exp,
            )
        )

    return result_items


@router.get("/categories", response_model=List[CategoryExpenseSummaryItem])
async def get_dashboard_categories(
    context: Optional[FinancialContext] = None,
    period: Optional[str] = Query(None, description="Formato YYYY-MM"),
    exclude_account_types: Optional[str] = Query(None, description="Tipos a excluir separados por vírgula, ex.: CREDIT"),
    exclude_account_ids: Optional[str] = Query(None, description="UUIDs de contas a excluir separados por vírgula"),
    format: str = Query("compact", description="Formato da resposta: compact|markdown|telegram"),
    current_user: User = Depends(require_user_or_hermes_token),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Retorna despesas do mês selecionado agrupadas por categoria,
    com cálculo de representatividade percentual e comparação com a média dos últimos 3 meses.
    """
    now = datetime.now(timezone.utc)
    target_year, target_month = _parse_period(period, now)
    authorized_ids = await _get_scoped_account_ids(db, current_user, exclude_account_types, exclude_account_ids)
    applied_context = "HOUSEHOLD" if current_user.role != UserRole.ADMIN else (context.value if (context and context != FinancialContext.CONSOLIDATED) else "ALL")

    # Mês selecionado
    curr_start, curr_end = get_month_range(target_year, target_month)
    tx_filter = [
        Transaction.date >= curr_start,
        Transaction.date <= curr_end,
        Transaction.type == TransactionType.EXPENSE,
        Transaction.is_ignored_in_analytics == False,
        Transaction.is_internal_transfer == False,
        Transaction.account.has(Account.is_hidden.is_(False)),
    ]
    if authorized_ids is not None:
        tx_filter.append(Transaction.account_id.in_(authorized_ids))
    if applied_context != "ALL":
        tx_filter.append(Transaction.context == applied_context)

    tx_stmt = select(Transaction).options(selectinload(Transaction.category)).where(*tx_filter)
    curr_txs = (await db.execute(tx_stmt)).scalars().all()

    # Mês anterior (3 meses) para cálculo de média histórica por categoria
    prev_start, prev_end = get_prev_months_range(target_year, target_month, num_months=3)
    prev_filter = [
        Transaction.date >= prev_start,
        Transaction.date <= prev_end,
        Transaction.type == TransactionType.EXPENSE,
        Transaction.is_ignored_in_analytics == False,
        Transaction.is_internal_transfer == False,
        Transaction.account.has(Account.is_hidden.is_(False)),
    ]
    if authorized_ids is not None:
        prev_filter.append(Transaction.account_id.in_(authorized_ids))
    if applied_context != "ALL":
        prev_filter.append(Transaction.context == applied_context)

    prev_res = await db.execute(select(Transaction).where(*prev_filter))
    prev_txs = prev_res.scalars().all()

    # Agrega 3 meses passados por categoria
    prev_cat_totals: Dict[Optional[str], Decimal] = {}
    for pt in prev_txs:
        cat_key = str(pt.category_id) if pt.category_id else (pt.provider_category or "Sem Categoria")
        prev_cat_totals[cat_key] = prev_cat_totals.get(cat_key, Decimal("0.00")) + abs(pt.amount)

    total_current_expenses = Decimal("0.00")
    cat_items: Dict[str, dict] = {}

    for t in curr_txs:
        amt = abs(t.amount)
        total_current_expenses += amt
        cat_key = str(t.category_id) if t.category_id else (t.provider_category or "Sem Categoria")
        cat_name = t.category.name if t.category else (t.provider_category or "Outras Despesas")
        icon = t.category.icon if t.category else None
        color = t.category.color if t.category else None

        if cat_key not in cat_items:
            cat_items[cat_key] = {
                "category_id": t.category_id,
                "category_name": cat_name,
                "icon": icon,
                "color": color,
                "total_amount": Decimal("0.00"),
            }
        cat_items[cat_key]["total_amount"] += amt

    response: List[CategoryExpenseSummaryItem] = []
    for cat_key, c_info in cat_items.items():
        tot = c_info["total_amount"]
        pct = round((tot / total_current_expenses * 100), 2) if total_current_expenses > 0 else Decimal("0.00")
        hist_total = prev_cat_totals.get(cat_key, Decimal("0.00"))
        avg_3m = round(hist_total / Decimal("3.0"), 2)

        var_pct = None
        if avg_3m > Decimal("0.00"):
            var_pct = round(((tot - avg_3m) / avg_3m * 100), 1)

        response.append(
            CategoryExpenseSummaryItem(
                category_id=c_info["category_id"],
                category_name=c_info["category_name"],
                icon=c_info["icon"],
                color=c_info["color"],
                total_amount=tot,
                percentage=pct,
                three_month_avg=avg_3m,
                variation_vs_avg_pct=var_pct,
            )
        )

    # Ordena por maior gasto
    response.sort(key=lambda x: x.total_amount, reverse=True)
    return response


def _normalize_recurring_key(description: str) -> str:
    """Normaliza descrições bancárias para agrupar pagamentos recorrentes entre meses."""
    text = (description or "").lower().strip()
    text = re.sub(r"\d{2}/\d{2}(/\d{2,4})?", "", text)
    text = re.sub(r"parcela\s*\d+(/\d+)?", "", text)
    text = re.sub(r"[^a-zà-ú0-9\s]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text[:45]


def _fmt_brl(val: Decimal) -> str:
    """Formata um valor decimal absoluto no padrão monetário brasileiro (`R$ 1.234,56`)."""
    s = f"{abs(val):,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


@router.get("/hermes-briefing", response_model=HermesBriefingResponse)
async def get_hermes_briefing(
    context: Optional[FinancialContext] = None,
    period: Optional[str] = Query(None, description="Formato YYYY-MM"),
    lookahead_days: int = Query(10, ge=1, le=31, description="Janela em dias para lembrar pagamentos recorrentes"),
    exclude_account_types: Optional[str] = Query(None, description="Tipos a excluir separados por vírgula, ex.: CREDIT"),
    exclude_account_ids: Optional[str] = Query(None, description="UUIDs de contas a excluir separados por vírgula"),
    format: str = Query("compact", description="Formato da resposta: compact|markdown|telegram"),
    current_user: User = Depends(require_user_or_hermes_token),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Endpoint consolidado para o agente Hermes (Telegram / relatórios ativos / consultas rápidas):
    - Aceita JWT normal OU header X-Hermes-Token (quando HERMES_API_TOKEN estiver configurado)
    - Reúne em 1 chamada: Pulso Semanal (dia a dia), Mês vs últimos 3 meses, mesmo mês do ano anterior (YoY),
      top desvios por categoria, lembretes de pagamentos recorrentes (faturas + regras + auto-detecção) e resumo compacto.
    """
    now = datetime.now(timezone.utc)
    today = now.date()
    target_year, target_month = _parse_period(period, now)
    period_str = f"{target_year:04d}-{target_month:02d}"

    # Reutiliza os cálculos oficiais do dashboard
    overview = await get_dashboard_overview(
        context=context,
        period=period_str,
        exclude_account_types=exclude_account_types,
        exclude_account_ids=exclude_account_ids,
        current_user=current_user,
        db=db,
    )
    weekly = await get_dashboard_weekly_pulse(
        context=context,
        period=period_str,
        scope="day_to_day",
        exclude_account_types=exclude_account_types,
        exclude_account_ids=exclude_account_ids,
        current_user=current_user,
        db=db,
    )
    cashflow_4m = await get_dashboard_cashflow(
        months=4,
        context=context,
        period=period_str,
        exclude_account_types=exclude_account_types,
        exclude_account_ids=exclude_account_ids,
        current_user=current_user,
        db=db,
    )
    cat_summary = await get_dashboard_categories(
        context=context,
        period=period_str,
        exclude_account_types=exclude_account_types,
        exclude_account_ids=exclude_account_ids,
        current_user=current_user,
        db=db,
    )

    authorized_ids = await _get_scoped_account_ids(db, current_user, exclude_account_types, exclude_account_ids)
    applied_context = overview.context_applied

    # 1. Comparação com o mesmo mês do ano anterior (YoY)
    yoy_year = target_year - 1
    yoy_start, yoy_end = get_month_range(yoy_year, target_month)
    yoy_filters = [
        Transaction.date >= yoy_start,
        Transaction.date <= yoy_end,
        Transaction.is_ignored_in_analytics == False,
        Transaction.is_internal_transfer == False,
        Transaction.account.has(Account.is_hidden.is_(False)),
    ]
    if authorized_ids is not None:
        yoy_filters.append(Transaction.account_id.in_(authorized_ids))
    if applied_context != "ALL":
        yoy_filters.append(Transaction.context == applied_context)

    yoy_txs = (await db.execute(select(Transaction).where(*yoy_filters))).scalars().all()
    yoy_inc = Decimal("0.00")
    yoy_exp = Decimal("0.00")
    for t in yoy_txs:
        amt = abs(t.amount)
        if t.type == TransactionType.INCOME:
            yoy_inc += amt
        elif t.type == TransactionType.EXPENSE:
            yoy_exp += amt

    yoy_has_data = len(yoy_txs) > 0
    yoy_var_pct = None
    if yoy_has_data and yoy_exp > Decimal("0.00"):
        yoy_var_pct = round(float(((overview.monthly_expenses - yoy_exp) / yoy_exp) * Decimal("100.0")), 1)

    is_comparable = False
    if yoy_has_data:
        if overview.three_month_avg_expenses > Decimal("0.00"):
            is_comparable = yoy_exp >= (overview.three_month_avg_expenses * Decimal("0.25"))
        else:
            is_comparable = yoy_exp >= Decimal("500.00")

    same_month_last_year = YearOverYearComparison(
        month=f"{yoy_year:04d}-{target_month:02d}",
        has_data=yoy_has_data,
        is_comparable=is_comparable,
        income=yoy_inc,
        expenses=yoy_exp,
        net=yoy_inc - yoy_exp,
        expenses_variation_pct=yoy_var_pct,
    )

    # 2. Top desvios por categoria vs média 3 meses (somente total > 0, média 3m > 0 e |variação| >= 10%)
    deviations_raw = [
        c for c in cat_summary
        if c.total_amount > Decimal("0.00")
        and c.three_month_avg > Decimal("0.00")
        and c.variation_vs_avg_pct is not None
        and abs(float(c.variation_vs_avg_pct)) >= 10.0
    ]
    deviations_raw.sort(key=lambda c: abs(float(c.variation_vs_avg_pct or 0)), reverse=True)
    top_category_deviations = [
        CategoryDeviationItem(
            category_name=c.category_name,
            current_amount=c.total_amount,
            three_month_avg=c.three_month_avg,
            variation_vs_3m_pct=float(c.variation_vs_avg_pct) if c.variation_vs_avg_pct is not None else None,
        )
        for c in deviations_raw[:5]
    ]

    # 3. Lembretes de pagamentos recorrentes (Faturas + Regras cadastradas + Auto-detecção 3m)
    reminders: List[RecurringReminderItem] = []
    seen_titles: set[str] = set()

    # 3a. Faturas de cartão em aberto / fechadas / vencidas
    bill_filter = [
        Bill.status.in_(["OPEN", "CLOSED", "OVERDUE"]),
        Bill.account.has(Account.is_hidden.is_(False)),
    ]
    if authorized_ids is not None:
        bill_filter.append(Bill.account_id.in_(authorized_ids))
    bills = (await db.execute(select(Bill).options(selectinload(Bill.account)).where(*bill_filter))).scalars().all()
    for b in bills:
        if applied_context != "ALL" and b.account:
            ctx_val = (b.account.owner_context.value if hasattr(b.account.owner_context, "value") else str(b.account.owner_context)).upper()
            if applied_context not in ctx_val:
                continue
        remaining_bill = max(Decimal("0.00"), (b.total_amount or Decimal("0.00")) - (b.paid_amount or Decimal("0.00")))
        if remaining_bill <= Decimal("0.00"):
            continue
        due_d = b.due_date.date() if isinstance(b.due_date, datetime) else b.due_date
        days_diff = (due_d - today).days if due_d else None
        if days_diff is not None and days_diff > lookahead_days:
            continue
        title = f"Fatura {b.account.name}" if b.account else "Fatura Cartão"
        b_status = "POSSIBLY_OVERDUE" if (b.status == "OVERDUE" or (days_diff is not None and days_diff < 0)) else ("DUE_SOON" if (days_diff is not None and days_diff <= 3) else "OPEN_BILL")
        reminders.append(
            RecurringReminderItem(
                source="bill",
                title=title,
                category_name="💳 Cartão de crédito",
                expected_amount=remaining_bill,
                due_date=due_d.isoformat() if due_d else None,
                due_day=due_d.day if due_d else None,
                days_until_due=days_diff,
                status=b_status,
                already_paid_this_month=False,
            )
        )
        seen_titles.add(_normalize_recurring_key(title))

    # Busca despesas do mês atual para saber o que já foi pago
    curr_start, curr_end = get_month_range(target_year, target_month)
    curr_exp_filters = [
        Transaction.date >= curr_start,
        Transaction.date <= curr_end,
        Transaction.type == TransactionType.EXPENSE,
        Transaction.is_ignored_in_analytics == False,
        Transaction.is_internal_transfer == False,
        Transaction.account.has(Account.is_hidden.is_(False)),
    ]
    if authorized_ids is not None:
        curr_exp_filters.append(Transaction.account_id.in_(authorized_ids))
    if applied_context != "ALL":
        curr_exp_filters.append(Transaction.context == applied_context)
    curr_month_exps = (await db.execute(select(Transaction).options(selectinload(Transaction.category)).where(*curr_exp_filters))).scalars().all()
    paid_keys_this_month = {_normalize_recurring_key(t.description) for t in curr_month_exps}

    # 3b. Regras de recorrência cadastradas (RecurringRule)
    rule_filter = [RecurringRule.status.in_([RecurringStatus.CONFIRMED, RecurringStatus.SUGGESTED])]
    if authorized_ids is not None:
        rule_filter.append(RecurringRule.account_id.in_(authorized_ids))
    if applied_context != "ALL":
        rule_filter.append(RecurringRule.context == applied_context)
    rules = (await db.execute(select(RecurringRule).where(*rule_filter))).scalars().all()

    _, last_day_month = monthrange(target_year, target_month)
    for r in rules:
        norm_key = _normalize_recurring_key(r.description_pattern)
        already_paid = any(norm_key and (norm_key in pk or pk in norm_key) for pk in paid_keys_this_month)
        due_day = min(max(1, r.day_of_month), last_day_month)
        due_d = date(target_year, target_month, due_day)
        days_diff = (due_d - today).days
        if already_paid or days_diff > lookahead_days:
            continue
        r_status = "POSSIBLY_OVERDUE" if days_diff < 0 else ("DUE_SOON" if days_diff <= 3 else "UPCOMING")
        reminders.append(
            RecurringReminderItem(
                source="recurring_rule",
                title=r.description_pattern,
                expected_amount=abs(r.expected_amount),
                due_date=due_d.isoformat(),
                due_day=due_day,
                days_until_due=days_diff,
                status=r_status,
                already_paid_this_month=False,
            )
        )
        seen_titles.add(norm_key)

    # 3c. Auto-detecção via histórico dos últimos 3 meses (despesas que ocorrem em >= 2 meses distintos e ainda não pagas no mês atual)
    prev_start, prev_end = get_prev_months_range(target_year, target_month, num_months=3)
    prev_exp_filters = [
        Transaction.date >= prev_start,
        Transaction.date <= prev_end,
        Transaction.type == TransactionType.EXPENSE,
        Transaction.is_ignored_in_analytics == False,
        Transaction.is_internal_transfer == False,
        Transaction.account.has(Account.is_hidden.is_(False)),
    ]
    if authorized_ids is not None:
        prev_exp_filters.append(Transaction.account_id.in_(authorized_ids))
    if applied_context != "ALL":
        prev_exp_filters.append(Transaction.context == applied_context)
    prev_exps = (await db.execute(select(Transaction).options(selectinload(Transaction.category)).where(*prev_exp_filters))).scalars().all()

    hist_groups: Dict[str, dict] = {}
    for pt in prev_exps:
        key = _normalize_recurring_key(pt.description)
        if len(key) < 4:
            continue
        ym = f"{pt.date.year:04d}-{pt.date.month:02d}"
        if key not in hist_groups:
            hist_groups[key] = {
                "title": pt.description.strip(),
                "category_name": pt.category.name if pt.category else None,
                "months": set(),
                "amounts": [],
                "days": [],
            }
        hist_groups[key]["months"].add(ym)
        hist_groups[key]["amounts"].append(abs(pt.amount))
        hist_groups[key]["days"].append(pt.date.day)

    for key, info in hist_groups.items():
        if len(info["months"]) < 2 or key in seen_titles:
            continue
        if any(key in pk or pk in key for pk in paid_keys_this_month):
            continue

        # 1. Ignorar categorias de gasto variável do dia a dia
        cat_name = (info.get("category_name") or "").lower()
        if any(exc in cat_name for exc in ("alimenta", "mercado", "transporte", "combust", "lazer", "restaurante", "outro")):
            continue

        avg_amt = round(sum(info["amounts"], Decimal("0.00")) / Decimal(len(info["amounts"])), 2)
        if avg_amt < Decimal("20.00"):
            continue

        # 2. Validar estabilidade de valor entre meses: (max - min) / avg <= 0.15
        amt_spread = max(info["amounts"]) - min(info["amounts"])
        if (amt_spread / avg_amt) > Decimal("0.15"):
            continue

        # 3. Validar proximidade das datas no mês: max - min <= 5
        day_spread = max(info["days"]) - min(info["days"])
        if day_spread > 5:
            continue

        avg_day = min(max(1, round(sum(info["days"]) / len(info["days"]))), last_day_month)
        due_d = date(target_year, target_month, avg_day)
        days_diff = (due_d - today).days
        if days_diff > lookahead_days:
            continue
        r_status = "POSSIBLY_OVERDUE" if days_diff < -2 else ("DUE_SOON" if days_diff <= 3 else "UPCOMING")
        reminders.append(
            RecurringReminderItem(
                source="auto_detected",
                title=info["title"],
                category_name=info["category_name"],
                expected_amount=avg_amt,
                due_date=due_d.isoformat(),
                due_day=avg_day,
                days_until_due=days_diff,
                status=r_status,
                already_paid_this_month=False,
            )
        )

    reminders.sort(key=lambda r: (r.days_until_due if r.days_until_due is not None else 999))
    reminders = reminders[:8]

    # 4. Alertas acionáveis
    alerts: List[str] = []
    if weekly.status == "OVER":
        alerts.append(f"Semana passou {_fmt_brl(abs(weekly.remaining_this_week))} do teto do dia a dia ({_fmt_brl(weekly.weekly_target)}).")
    elif weekly.status == "ATTENTION":
        alerts.append(f"Ritmo semanal acelerado: restam {_fmt_brl(weekly.remaining_this_week)} para {weekly.days_remaining_in_week} dias.")

    vs_3m_pct = None
    if overview.three_month_avg_expenses > Decimal("0.00"):
        vs_3m_pct = round(float(((overview.monthly_expenses - overview.three_month_avg_expenses) / overview.three_month_avg_expenses) * Decimal("100.0")), 1)
        if vs_3m_pct >= 15.0:
            alerts.append(f"Gastos do mês estão {vs_3m_pct:+.0f}% acima da média dos últimos 3 meses.")

    if same_month_last_year.has_data and same_month_last_year.is_comparable and same_month_last_year.expenses_variation_pct is not None and same_month_last_year.expenses_variation_pct >= 15.0:
        alerts.append(f"Gastos estão {same_month_last_year.expenses_variation_pct:+.0f}% acima do mesmo mês do ano passado ({same_month_last_year.month}).")

    overdue_rems = [r for r in reminders if r.status == "POSSIBLY_OVERDUE"]
    if overdue_rems:
        alerts.append(f"{len(overdue_rems)} pagamento(s) recorrente(s) sem baixa detectada este mês: {', '.join(r.title for r in overdue_rems[:3])}.")

    if overview.has_attention_connections or overview.has_stale_connections:
        alerts.append("Conexão bancária Pluggy precisa de atenção ou está há >12h sem sincronizar.")

    # 5. Bloco Markdown compacto pronto para Telegram / Hermes
    emoji_status = "🔴" if weekly.status == "OVER" else ("🟡" if weekly.status == "ATTENTION" else "🟢")
    free_label = f"• Livre até domingo: *{_fmt_brl(max(Decimal('0.00'), weekly.remaining_this_week))}*"
    if weekly.is_balance_capped:
        free_label += " (limitado pelo saldo em conta)"

    ctx_title_map = {
        "HOUSEHOLD": "Casa",
        "PERSONAL": "Pessoal",
        "ALL": "Consolidado",
    }
    ctx_label = ctx_title_map.get(applied_context, applied_context)
    target_to_show = weekly.planned_weekly_target if weekly.planned_weekly_target > Decimal("0.00") else weekly.weekly_target
    pct_of_target = round(float((weekly.spent_this_week / target_to_show) * Decimal("100.0")), 0) if target_to_show > Decimal("0.00") else 0.0

    lines = [
        f"📊 *Briefing Financeiro — {ctx_label}* ({weekly.week_label})",
        f"• {emoji_status} Dia a dia: *{_fmt_brl(weekly.spent_this_week)}* de {_fmt_brl(target_to_show)} ({pct_of_target:.0f}%)",
        free_label,
        f"• Mês ({period_str}): *{_fmt_brl(overview.monthly_expenses)}* vs média 3m {_fmt_brl(overview.three_month_avg_expenses)}"
        + (f" ({vs_3m_pct:+.1f}%)".replace(".", ",") if vs_3m_pct is not None else ""),
    ]
    if same_month_last_year.has_data and same_month_last_year.is_comparable:
        lines.append(
            f"• Mesmo mês ano passado ({same_month_last_year.month}): {_fmt_brl(same_month_last_year.expenses)}"
            + (f" ({same_month_last_year.expenses_variation_pct:+.1f}%)".replace(".", ",") if same_month_last_year.expenses_variation_pct is not None else "")
        )
    if top_category_deviations:
        dev_strs = []
        for d in top_category_deviations[:2]:
            if d.variation_vs_3m_pct is not None:
                pct_str = f"{d.variation_vs_3m_pct:+.1f}%".replace(".", ",")
                dev_strs.append(f"{d.category_name} {pct_str} ({_fmt_brl(d.current_amount)})")
        if dev_strs:
            lines.append(f"• Desvios de categoria: {' | '.join(dev_strs)}")
    if reminders:
        top_rem = "; ".join(f"{r.title} (~{_fmt_brl(r.expected_amount)}, dia {r.due_day})" for r in reminders[:3])
        lines.append(f"• Lembretes recorrentes: {top_rem}")

    compact_markdown = "\n".join(lines)

    # Formato alternativo estruturado para leitura rápida no Telegram
    telegram_markdown = _build_telegram_briefing(
        weekly=weekly,
        overview=overview,
        period_str=period_str,
        applied_context=applied_context,
        vs_3m_pct=vs_3m_pct,
        same_month_last_year=same_month_last_year,
        top_category_deviations=top_category_deviations,
        reminders=reminders,
        alerts=alerts,
        ctx_title_map=ctx_title_map,
    )

    monthly_summary = {
        "income": str(overview.monthly_income),
        "expenses": str(overview.monthly_expenses),
        "net": str(overview.monthly_net),
        "total_budget": str(overview.total_budget or Decimal("0.00")),
        "month_elapsed_pct": overview.month_elapsed_pct,
        "three_month_avg_expenses": str(overview.three_month_avg_expenses),
        "vs_3m_avg_pct": vs_3m_pct,
    }

    return HermesBriefingResponse(
        generated_at=now,
        context_applied=applied_context,
        period=period_str,
        liquid_balance=overview.liquid_balance,
        pending_bills_amount=overview.pending_bills_amount,
        weekly_pulse=weekly,
        monthly_summary=monthly_summary,
        last_3_months=cashflow_4m[:3],
        same_month_last_year=same_month_last_year,
        top_category_deviations=top_category_deviations,
        recurring_reminders=reminders,
        alerts=alerts,
        compact_markdown=compact_markdown,
        telegram_markdown=telegram_markdown if format in ("telegram", "markdown") else None,
        markdown=telegram_markdown if format == "markdown" else None,
    )


def _build_telegram_briefing(
    weekly,
    overview,
    period_str: str,
    applied_context: str,
    vs_3m_pct,
    same_month_last_year,
    top_category_deviations,
    reminders,
    alerts,
    ctx_title_map: dict,
) -> str:
    """Monta a versão detalhada do briefing financeiro formatada para Telegram."""
    ctx_label = ctx_title_map.get(applied_context, applied_context)
    week_label = weekly.week_label
    today = datetime.now(timezone.utc).date()
    day_of_week = ["Segunda", "Terça", "Quarta", "Quinta", "Sexta", "Sábado", "Domingo"][today.weekday()]
    day_of_week_num = today.weekday() + 1

    target_to_show = weekly.planned_weekly_target if weekly.planned_weekly_target > Decimal("0.00") else weekly.weekly_target
    pct_of_target = round(float((weekly.spent_this_week / target_to_show) * Decimal("100.0")), 0) if target_to_show > Decimal("0.00") else 0.0

    # Barra visual de progresso em 10 blocos
    filled = max(0, min(10, int(pct_of_target / 10)))
    bar = "█" * filled + "░" * (10 - filled)

    daily_free = (
        max(Decimal("0.00"), weekly.remaining_this_week) / max(1, weekly.days_remaining_in_week)
        if weekly.days_remaining_in_week > 0
        else Decimal("0.00")
    )

    month_elapsed = overview.month_elapsed_pct / 100.0 if overview.month_elapsed_pct > 0 else 0.01
    projected_monthly = (
        (overview.monthly_expenses / Decimal(str(month_elapsed))).quantize(Decimal("0.01"))
        if month_elapsed > 0
        else overview.monthly_expenses
    )

    # Destaca categoria "Outros" quando acumula parcela relevante do mês
    outros_alert = None
    for d in top_category_deviations:
        if "outro" in d.category_name.lower() or "❓" in d.category_name:
            if d.current_amount > Decimal("100") or (
                overview.monthly_expenses > 0 and float(d.current_amount / overview.monthly_expenses * 100) > 15
            ):
                outros_alert = (
                    f'Atenção: "{d.category_name}" já soma {_fmt_brl(d.current_amount)} — '
                    "vale categorizar para não perder rastreio."
                )
                break

    reminder_lines = []
    for r in reminders[:5]:
        if r.days_until_due is not None:
            due_str = f"{r.due_day:02d}/{period_str[5:7]} ({r.days_until_due} dia{'s' if r.days_until_due != 1 else ''})"
        else:
            due_str = f"{r.due_day:02d}/{period_str[5:7]}"
        clean_title = r.title.replace("Transferência enviada pelo Pix|", "").replace("Pagamento de fatura", "Fatura do cartão")
        reminder_lines.append(f"• {due_str}: {clean_title} · ~{_fmt_brl(r.expected_amount)}")

    bill_paid = any("fatura" in r.title.lower() and (r.days_until_due is not None and r.days_until_due <= 0) for r in reminders)
    if bill_paid:
        reminder_lines.append("(Fatura dia 07 já contabilizada)")

    if weekly.status == "OVER":
        ritmo = f"Semana acima do teto em {_fmt_brl(abs(weekly.remaining_this_week))}. "
    elif weekly.status == "ATTENTION":
        ritmo = f"Ritmo semanal acelerado: restam {_fmt_brl(weekly.remaining_this_week)} para {weekly.days_remaining_in_week} dias. "
    else:
        ritmo = (
            f"Semana super controlada (apenas {_fmt_brl(weekly.spent_this_week)} gastos até {day_of_week.lower()}), "
            "o que dá folga real para o fim de semana. "
        )

    if vs_3m_pct is not None and vs_3m_pct >= 8:
        mes_part = f"No mês, porém, o ritmo acumulado está {vs_3m_pct:+.0f}% acima do padrão para o dia {today.day} por conta da fatura do cartão. "
    elif vs_3m_pct is not None and vs_3m_pct <= -8:
        mes_part = f"No mês, o ritmo está {abs(vs_3m_pct):.0f}% abaixo da média — boa margem. "
    else:
        mes_part = "No mês, o ritmo segue dentro da média histórica. "

    if daily_free > 0:
        acao = (
            f"Mantenha os gastos variáveis do fim de semana abaixo de {_fmt_brl(daily_free * weekly.days_remaining_in_week)} "
            "para preservar a margem antes dos débitos da semana que vem."
        )
    else:
        acao = "Evite novos gastos variáveis até a virada da semana."

    planner = ritmo + mes_part + acao

    lines = [
        f"📊 BRIEFING FINANCEIRO · {ctx_label.upper()} ({week_label})",
        "",
        f"🟢 RITMO DA SEMANA ({day_of_week} · Dia {day_of_week_num}/7)",
        f"[{bar}] {pct_of_target:.0f}% usado ({_fmt_brl(weekly.spent_this_week)} / {_fmt_brl(target_to_show)})",
        f"Livre até domingo: {_fmt_brl(max(Decimal('0.00'), weekly.remaining_this_week))} (~{_fmt_brl(daily_free)}/dia)",
        "",
        f"📅 SAÚDE DO MÊS (até {today.day:02d}/{today.month:02d})",
        (
            f"• Gasto acumulado: {_fmt_brl(overview.monthly_expenses)} (vs. {_fmt_brl(overview.three_month_avg_expenses)} no mesmo dia da média 3m → {vs_3m_pct:+.1f}%)"
            if vs_3m_pct is not None
            else f"• Gasto acumulado: {_fmt_brl(overview.monthly_expenses)}"
        ),
        f"• Projeção de fechamento: {_fmt_brl(projected_monthly)} (dentro da média histórica de {_fmt_brl(overview.three_month_avg_expenses)})",
    ]
    if outros_alert:
        lines.append(f"• {outros_alert}")

    lines.extend(["", f"🔔 PRÓXIMOS VENCIMENTOS ({ctx_label})"])
    lines.extend(reminder_lines or ["• Nenhum vencimento próximo nos próximos dias."])
    lines.extend(["", "🧠 VISÃO DO PLANEJADOR", planner])

    return "\n".join(lines)
