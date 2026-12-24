"""
Rotas do planejador financeiro — Fase 1 (`/api/v1/analysis`).

Fornece análises estratégicas e diagnósticos acionáveis para o usuário e para o
agente Hermes: reserva de emergência, patrimônio líquido com série mensal,
taxa de poupança, alertas de anomalias/vencimentos e fechamento mensal pronto
para envio no Telegram (somente leitura, sem disparar mensagens).
"""

from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import List, Optional, Tuple

from fastapi import APIRouter, Depends, HTTPException, Query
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
ELIGIBLE_INVESTMENT_CLASSES = ("RENDA_FIXA", "RESERVA_EMERGENCIA")
BILL_OPEN_STATUSES = ("OPEN", "CLOSED", "OVERDUE")


def _month_start(d: date) -> date:
    """Retorna o primeiro dia do mês da data informada."""
    return d.replace(day=1)


def _add_months(d: date, months: int) -> date:
    """Desloca uma data em `months` meses (positivo ou negativo), sempre no dia 1."""
    total = (d.year * 12 + (d.month - 1)) + months
    year, month = divmod(total, 12)
    return date(year, month + 1, 1)


def _as_utc_start(d: date) -> datetime:
    """Converte uma `date` para `datetime` UTC às 00:00:00."""
    return datetime.combine(d, time.min, tzinfo=timezone.utc)


def _context_scope(current_user: User) -> Optional[FinancialContext]:
    """Admin vê tudo; membro vê apenas o contexto Casa (HOUSEHOLD)."""
    if current_user.role == UserRole.ADMIN:
        return None
    return FinancialContext.HOUSEHOLD


def _scope_account(query, ctx: Optional[FinancialContext]):
    """Aplica filtro de `owner_context` na query de contas quando o escopo está restrito."""
    if ctx is not None:
        query = query.where(Account.owner_context == ctx)
    return query


def _to_decimal(value) -> Decimal:
    """Converte valores numéricos ou nulos para `Decimal` seguro."""
    if value is None:
        return Decimal("0.00")
    if isinstance(value, Decimal):
        return value
    return Decimal(str(value))


async def _cash_balance(db: AsyncSession, ctx: Optional[FinancialContext]) -> Decimal:
    """Soma o saldo líquido atual das contas bancárias ativas e visíveis no escopo."""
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
    """Soma o saldo de investimentos em contas visíveis, opcionalmente filtrado por classes."""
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
    """Calcula a dívida em aberto de faturas de cartão não ocultas no escopo informado."""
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
        net_spend = abs(_to_decimal(amount))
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
            "Renda Fixa e Reserva de Emergência foram incluídas como elegíveis por hipótese; o Hub ainda não registra liquidez diária por ativo."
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


# ---------------------------------------------------------------------------
# Lote 2: taxa de poupança, alertas e fechamento mensal
# ---------------------------------------------------------------------------

import re
from collections import defaultdict
from decimal import ROUND_HALF_UP

from app.schemas.analysis import (
    AlertsResponse,
    AnalysisAlert,
    MonthlyClosingResponse,
    SavingsMonth,
    SavingsRateResponse,
)


def _month_bounds(month_start: date):
    """Retorna os limites `[início, início_do_próximo_mês)` para um mês."""
    return month_start, _add_months(month_start, 1)


def _month_key(d: date) -> str:
    """Formata uma data como chave mensal `YYYY-MM`."""
    return d.strftime("%Y-%m")


async def _fetch_tx_rows(db: AsyncSession, ctx, start: date, end: date):
    """Busca receitas e despesas efetivadas, não deletadas e não ignoradas no intervalo `[start, end)`."""
    stmt = (
        select(Transaction, Category.id, Category.name)
        .select_from(Transaction)
        .join(Account, Transaction.account_id == Account.id)
        .outerjoin(Category, Transaction.category_id == Category.id)
        .where(
            Transaction.status == TransactionStatus.POSTED,
            Transaction.deleted_at.is_(None),
            Transaction.is_internal_transfer.is_(False),
            Transaction.is_ignored_in_analytics.is_(False),
            Transaction.type.in_((TransactionType.INCOME, TransactionType.EXPENSE)),
            Transaction.date >= _as_utc_start(start),
            Transaction.date < _as_utc_start(end),
            Account.is_hidden.is_(False),
        )
    )
    if ctx is not None:
        stmt = stmt.where(Account.owner_context == ctx)
    return (await db.execute(stmt)).all()


def _summarize_month(rows) -> Tuple[Decimal, Decimal]:
    """Totaliza receitas e despesas positivas a partir das linhas de transações do mês."""
    income = Decimal("0.00")
    expenses = Decimal("0.00")
    for tx, _cid, _cname in rows:
        amount = _to_decimal(tx.amount)
        if tx.type == TransactionType.INCOME:
            income += amount
        elif tx.type == TransactionType.EXPENSE:
            expenses += abs(amount)
    if expenses < 0:
        expenses = Decimal("0.00")
    return income, expenses


def _rate_pct(savings: Decimal, income: Decimal) -> Optional[float]:
    """Calcula a taxa percentual de poupança ou retorna None se não houver renda positiva."""
    if income <= 0:
        return None
    return float((savings / income * 100).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def _pct_text(value: Optional[float]) -> str:
    """Formata percentual em pt-BR (vírgula decimal) ou indica ausência de renda."""
    return "sem renda registrada" if value is None else f"{value:.1f}%".replace(".", ",")


@router.get("/savings-rate", response_model=SavingsRateResponse)
async def get_savings_rate(
    months: int = Query(6, ge=1, le=24, description="Quantidade de meses na série (inclui o mês corrente parcial)."),
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_user_or_hermes_token),
):
    """Taxa de poupança mês a mês: (receitas - despesas) / receitas."""
    ctx = _context_scope(current_user)
    today = date.today()
    current_start = _month_start(today)
    first_start = _add_months(current_start, -(months - 1))
    _end = _month_bounds(current_start)[1]
    rows = await _fetch_tx_rows(db, ctx, first_start, _end)

    by_month = defaultdict(list)
    for row in rows:
        tx = row[0]
        d = tx.date.date() if isinstance(tx.date, datetime) else tx.date
        by_month[_month_key(d)].append(row)

    series: List[SavingsMonth] = []
    rates: List[float] = []
    for i in range(months):
        m_start = _add_months(first_start, i)
        key = _month_key(m_start)
        income, expenses = _summarize_month(by_month.get(key, []))
        net = income - expenses
        rate = _rate_pct(net, income)
        if rate is not None:
            rates.append(rate)
        series.append(
            SavingsMonth(
                month=key,
                is_partial=(m_start == current_start),
                income=income,
                expenses=expenses,
                net=net,
                savings_rate_pct=rate,
            )
        )

    avg_rate = round(sum(rates) / len(rates), 2) if rates else None
    notes = [
        "Considera apenas receitas (INCOME) e despesas (EXPENSE) pagas, sem transferências internas nem lançamentos ignorados; estornos não entram.",
        "O mês corrente é parcial e não deve ser comparado diretamente com meses fechados.",
    ]
    return SavingsRateResponse(
        reference_date=today,
        months=months,
        series=series,
        average_rate_pct=avg_rate,
        notes=notes,
    )


def _normalize_description(text: str) -> str:
    """Padroniza a descrição da transação para comparar assinaturas/recorrências entre meses."""
    cleaned = re.sub(r"\s+", " ", (text or "").strip().upper())
    return cleaned[:80]


@router.get("/alerts", response_model=AlertsResponse)
async def get_alerts(
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_user_or_hermes_token),
):
    """
    Alertas de anomalia do mês corrente:
    - CATEGORY_OVER_BUDGET: categoria acima do orçamento cadastrado.
    - ATYPICAL_SPENDING: categoria com gasto acima de 2x a média dos 3 meses fechados.
    - SUBSCRIPTION_INCREASE: cobrança recorrente que subiu mais de 5% contra a média dos 3 meses fechados.
    - OVERDUE_BILL: fatura vencida e ainda não paga.
    """
    ctx = _context_scope(current_user)
    today = date.today()
    cur_start = _month_start(today)
    next_start = _add_months(cur_start, 1)
    prev_start = _add_months(cur_start, -3)

    rows = await _fetch_tx_rows(db, ctx, prev_start, next_start)
    cur_rows = []
    prev_rows = []
    for row in rows:
        tx = row[0]
        d = tx.date.date() if isinstance(tx.date, datetime) else tx.date
        if d >= cur_start:
            cur_rows.append(row)
        else:
            prev_rows.append(row)

    alerts: List[AnalysisAlert] = []

    # 1. Categoria acima do orçamento (mês corrente)
    budget_res = await db.execute(select(Category).where(Category.budget_amount.is_not(None), Category.budget_amount > 0))
    budgets = {str(c.id): c for c in budget_res.scalars().all()}
    spent_by_cat = defaultdict(Decimal)
    cat_names = {}
    for tx, cid, cname in cur_rows:
        if tx.type != TransactionType.EXPENSE:
            continue
        cat_key = str(cid) if cid else "SEM_CATEGORIA"
        spent_by_cat[cat_key] += abs(_to_decimal(tx.amount))
        cat_names[cat_key] = cname or "Sem categoria"
    for cat_id_str, spent in spent_by_cat.items():
        if spent <= 0:
            continue
        cat = budgets.get(cat_id_str) if cat_id_str != "SEM_CATEGORIA" else None
        if cat is None:
            continue
        budget = _to_decimal(cat.budget_amount)
        if spent > budget:
            excess = (spent - budget).quantize(Decimal("0.01"))
            alerts.append(
                AnalysisAlert(
                    type="CATEGORY_OVER_BUDGET",
                    severity="alta",
                    title=f"{cat.name} acima do orçamento",
                    detail=f"Gasto de R$ {spent:.2f} contra orçamento de R$ {budget:.2f} (excesso de R$ {excess:.2f}).",
                    reference=cat.name,
                    amount=excess,
                )
            )

    # 2. Gasto atípico por categoria vs. média dos 3 meses fechados
    prev_by_cat_month = defaultdict(lambda: defaultdict(Decimal))
    prev_cat_names = {}
    for tx, cid, cname in prev_rows:
        if tx.type != TransactionType.EXPENSE:
            continue
        cat_key = str(cid) if cid else "SEM_CATEGORIA"
        d = tx.date.date() if isinstance(tx.date, datetime) else tx.date
        prev_by_cat_month[cat_key][_month_key(d)] += abs(_to_decimal(tx.amount))
        prev_cat_names[cat_key] = cname or "Sem categoria"
    for cat_key, spent in spent_by_cat.items():
        if spent <= 0 or cat_key not in prev_by_cat_month:
            continue
        # Usa os 3 meses fechados anteriores; meses sem gasto contam como zero.
        total_prev = sum((v for v in prev_by_cat_month[cat_key].values()), Decimal("0.00"))
        avg_prev = total_prev / Decimal(3)
        if avg_prev <= 0:
            continue
        threshold = max(avg_prev * Decimal(2), avg_prev + Decimal("100.00"))
        if spent > threshold and spent >= Decimal("100.00"):
            name = cat_names.get(cat_key) or prev_cat_names.get(cat_key) or "Sem categoria"
            alerts.append(
                AnalysisAlert(
                    type="ATYPICAL_SPENDING",
                    severity="media",
                    title=f"Gasto atípico em {name}",
                    detail=f"R$ {spent:.2f} no mês corrente contra média de R$ {avg_prev:.2f} dos 3 meses anteriores.",
                    reference=name,
                    amount=(spent - avg_prev).quantize(Decimal("0.01")),
                )
            )

    # 3. Recorrência (assinatura) que subiu: descrição presente em ao menos 2 dos 3 meses anteriores
    prev_by_desc_month = defaultdict(lambda: defaultdict(Decimal))
    for tx, _cid, _cname in prev_rows:
        if tx.type != TransactionType.EXPENSE:
            continue
        d = tx.date.date() if isinstance(tx.date, datetime) else tx.date
        prev_by_desc_month[_normalize_description(tx.description)][_month_key(d)] += abs(_to_decimal(tx.amount))
    cur_by_desc = defaultdict(Decimal)
    cur_desc_label = {}
    for tx, _cid, _cname in cur_rows:
        if tx.type != TransactionType.EXPENSE:
            continue
        key = _normalize_description(tx.description)
        cur_by_desc[key] += abs(_to_decimal(tx.amount))
        cur_desc_label[key] = tx.description.strip()
    for key, cur_total in cur_by_desc.items():
        months_present = [v for v in prev_by_desc_month.get(key, {}).values() if v > 0]
        if len(months_present) < 2 or cur_total <= 0:
            continue
        avg_prev = sum(months_present, Decimal("0.00")) / Decimal(len(months_present))
        if avg_prev <= 0:
            continue
        increase = cur_total - avg_prev
        if cur_total > avg_prev * Decimal("1.05") and increase >= Decimal("1.00"):
            alerts.append(
                AnalysisAlert(
                    type="SUBSCRIPTION_INCREASE",
                    severity="media",
                    title=f"Cobrança recorrente subiu: {cur_desc_label.get(key, key)}",
                    detail=f"R$ {cur_total:.2f} neste mês contra média de R$ {avg_prev:.2f} nos meses anteriores (aumento de R$ {increase:.2f}).",
                    reference=cur_desc_label.get(key, key),
                    amount=increase.quantize(Decimal("0.01")),
                )
            )

    # 4. Faturas vencidas e não pagas
    bill_stmt = select(Bill).options(selectinload(Bill.account)).where(Bill.status.in_(BILL_OPEN_STATUSES))
    bills = (await db.execute(bill_stmt)).scalars().all()
    for bill in bills:
        account = bill.account
        if account is None or account.is_hidden:
            continue
        if ctx is not None:
            owner = account.owner_context.value if hasattr(account.owner_context, "value") else str(account.owner_context)
            if owner.upper() != ctx.value:
                continue
        remaining = max(Decimal("0.00"), _to_decimal(bill.total_amount) - _to_decimal(bill.paid_amount))
        if remaining <= 0:
            continue
        due_d = bill.due_date.date() if isinstance(bill.due_date, datetime) else bill.due_date
        if due_d < today:
            days_late = (today - due_d).days
            alerts.append(
                AnalysisAlert(
                    type="OVERDUE_BILL",
                    severity="alta",
                    title=f"Fatura vencida há {days_late} dia(s): {account.name}",
                    detail=f"Vencimento em {due_d.isoformat()} e R$ {remaining:.2f} ainda em aberto.",
                    reference=due_d.isoformat(),
                    amount=remaining,
                )
            )

    order = {"alta": 0, "media": 1, "baixa": 2}
    alerts.sort(key=lambda a: (order.get(a.severity, 9), -(a.amount or Decimal("0"))))

    counts = defaultdict(int)
    for a in alerts:
        counts[a.type] += 1
    return AlertsResponse(reference_date=today, alerts=alerts, counts_by_type=dict(counts))


def _parse_month(value: Optional[str], today: date) -> date:
    """Valida e converte parâmetro `YYYY-MM`, bloqueando meses futuros e adotando o último fechado por padrão."""
    if not value:
        return _add_months(_month_start(today), -1)  # último mês fechado por padrão
    try:
        year_s, month_s = value.split("-")
        parsed = date(int(year_s), int(month_s), 1)
    except Exception:
        raise HTTPException(status_code=422, detail="Parâmetro month deve estar no formato YYYY-MM.")
    if parsed > _month_start(today):
        raise HTTPException(status_code=422, detail="Não é possível gerar fechamento de mês futuro.")
    return parsed


@router.get("/monthly-closing", response_model=MonthlyClosingResponse)
async def get_monthly_closing(
    month: Optional[str] = Query(None, description="Mês no formato YYYY-MM; padrão é o último mês fechado."),
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_user_or_hermes_token),
):
    """
    Monta o fechamento mensal pronto para envio no Telegram (não envia nada):
    balanço do mês, taxa de poupança, patrimônio líquido, até 3 destaques e 1 ação para o mês seguinte.
    """
    ctx = _context_scope(current_user)
    today = date.today()
    m_start = _parse_month(month, today)
    _m_end, next_start = _month_bounds(m_start)
    is_partial = m_start == _month_start(today)
    key = _month_key(m_start)

    rows = await _fetch_tx_rows(db, ctx, m_start, next_start)
    income, expenses = _summarize_month(rows)
    savings = income - expenses
    rate = _rate_pct(savings, income)

    # Maior categoria de despesa do mês
    cat_totals = defaultdict(Decimal)
    for tx, cid, cname in rows:
        if tx.type != TransactionType.EXPENSE:
            continue
        cat_totals[cname or "Sem categoria"] += abs(_to_decimal(tx.amount))
    top_cat = max(cat_totals.items(), key=lambda kv: kv[1]) if cat_totals else None

    # Patrimônio líquido: último snapshot até o fim do mês e o anterior ao início
    async def _last_snapshot(before_or_on: date):
        stmt = (
            select(WealthSnapshot)
            .where(WealthSnapshot.snapshot_date <= before_or_on)
            .order_by(WealthSnapshot.snapshot_date.desc())
            .limit(1)
        )
        return (await db.execute(stmt)).scalars().first()

    end_snap = await _last_snapshot(next_start - timedelta(days=1))
    prev_snap = await _last_snapshot(m_start - timedelta(days=1))

    def _snap_value(snap, field: str) -> Optional[Decimal]:
        if snap is None:
            return None
        if current_user.role == UserRole.ADMIN:
            return _to_decimal(getattr(snap, field))
        return _to_decimal(snap.household_net_worth) if field == "net_worth" else Decimal("0.00")

    nw_end = _snap_value(end_snap, "net_worth")
    nw_prev = _snap_value(prev_snap, "net_worth")
    nw_change = (nw_end - nw_prev).quantize(Decimal("0.01")) if nw_end is not None and nw_prev is not None else None

    # Faturas vencidas contam como alerta/ação
    bill_stmt = select(Bill).options(selectinload(Bill.account)).where(Bill.status.in_(BILL_OPEN_STATUSES))
    bills = (await db.execute(bill_stmt)).scalars().all()
    overdue_total = Decimal("0.00")
    for bill in bills:
        account = bill.account
        if account is None or account.is_hidden:
            continue
        if ctx is not None:
            owner = account.owner_context.value if hasattr(account.owner_context, "value") else str(account.owner_context)
            if owner.upper() != ctx.value:
                continue
        remaining = max(Decimal("0.00"), _to_decimal(bill.total_amount) - _to_decimal(bill.paid_amount))
        if remaining <= 0:
            continue
        due_d = bill.due_date.date() if isinstance(bill.due_date, datetime) else bill.due_date
        if due_d < today:
            overdue_total += remaining

    highlights: List[str] = []
    if top_cat is not None and expenses > 0:
        share = (top_cat[1] / expenses * 100).quantize(Decimal("1"))
        highlights.append(f"Maior gasto: {top_cat[0]} com R$ {top_cat[1]:.2f} ({share}% das despesas).")
    else:
        highlights.append("Sem despesas registradas no mês.")
    if rate is None:
        highlights.append(f"Taxa de poupança: {_pct_text(rate)} (receitas de R$ {income:.2f}).")
    else:
        highlights.append(f"Taxa de poupança: {_pct_text(rate)} (sobrou R$ {savings:.2f} de R$ {income:.2f}).")
    if nw_end is None:
        highlights.append("Patrimônio líquido: sem snapshot patrimonial até o fim do mês.")
    elif nw_change is None:
        highlights.append(f"Patrimônio líquido: R$ {nw_end:.2f}.")
    else:
        sign = "+" if nw_change >= 0 else ""
        highlights.append(f"Patrimônio líquido: R$ {nw_end:.2f} ({sign}R$ {nw_change:.2f} no mês).")

    if overdue_total > 0:
        action = f"Regularize R$ {overdue_total:.2f} em faturas vencidas antes de assumir novos gastos."
    elif rate is not None and rate < 20:
        action = "Reduza a maior categoria de gasto para elevar a taxa de poupança acima de 20%."
    elif rate is not None:
        action = "Mantenha o ritmo e direcione a sobra do mês para a reserva de emergência."
    else:
        action = "Registre as receitas do mês para medir a taxa de poupança."

    month_label = f"{m_start.month:02d}/{m_start.year}"
    lines = [
        f"📊 FECHAMENTO MENSAL · {month_label}",
        f"• Receitas: R$ {income:.2f}",
        f"• Despesas: R$ {expenses:.2f}",
        f"• Sobra: R$ {savings:.2f} | Poupança: {_pct_text(rate)}",
    ]
    if nw_end is not None:
        lines.append(f"• Patrimônio líquido: R$ {nw_end:.2f}")
    lines.append("")
    lines.append("Destaques:")
    lines.extend(f"• {h}" for h in highlights[:3])
    lines.append("")
    lines.append(f"Ação para o próximo mês: {action}")
    if is_partial:
        lines.append("")
        lines.append("Mês em andamento: números parciais.")

    return MonthlyClosingResponse(
        month=key,
        is_partial=is_partial,
        income=income,
        expenses=expenses,
        savings=savings,
        savings_rate_pct=rate,
        net_worth_end=nw_end,
        net_worth_change=nw_change,
        highlights=highlights[:3],
        action=action,
        telegram_text="\n".join(lines),
        send_enabled=False,
    )
