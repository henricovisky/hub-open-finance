"""
Rotas de Agenda & Projeção de vencimentos (`/api/v1/agenda`).

Combina faturas de cartão (`Bill`) em aberto/fechadas/vencidas com regras de
recorrência (`RecurringRule`) confirmadas ou sugeridas dentro de uma janela
configurável de dias, permitindo cadastrar, confirmar ou dispensar recorrências.
"""

import calendar
import uuid
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.deps import require_user
from app.api.v1.accounts import get_authorized_account_ids
from app.core.database import get_db_session
from app.models.base import FinancialContext, UserRole
from app.models.finance import Account
from app.models.investment import Bill
from app.models.planning import RecurringRule, RecurringStatus
from app.models.user import User

router = APIRouter(prefix="/agenda", tags=["agenda"])


class AgendaEventResponse(BaseModel):
    """Evento unificado exibido tanto no calendário mensal quanto na timeline dos próximos dias."""

    id: str
    rule_id: Optional[str] = None
    type: str  # "BILL" | "RECURRING"
    date: str  # YYYY-MM-DD
    title: str
    description: str
    amount: float
    certainty: str  # "CONFIRMED" | "ESTIMATED"
    status: str
    context: str


class RecurringCreateRequest(BaseModel):
    """Payload para cadastrar manualmente uma regra de compromisso recorrente."""

    account_id: Optional[uuid.UUID] = None
    description_pattern: str = Field(min_length=1, max_length=255)
    expected_amount: Decimal = Field(gt=0)
    day_of_month: int = Field(ge=1, le=31)
    frequency: str = "MONTHLY"
    context: FinancialContext = FinancialContext.HOUSEHOLD


class RecurringStatusUpdateRequest(BaseModel):
    """Payload para confirmar ou dispensar uma recorrência sugerida."""

    status: RecurringStatus


def _next_occurrence(day_of_month: int, reference: date) -> date:
    """Calcula a próxima data de ocorrência mensal ajustando dias acima do fim do mês."""
    last_day_cur = calendar.monthrange(reference.year, reference.month)[1]
    candidate = date(reference.year, reference.month, min(day_of_month, last_day_cur))
    if candidate < reference:
        year = reference.year + (1 if reference.month == 12 else 0)
        month = 1 if reference.month == 12 else reference.month + 1
        last_day_next = calendar.monthrange(year, month)[1]
        candidate = date(year, month, min(day_of_month, last_day_next))
    return candidate


@router.get("", response_model=List[AgendaEventResponse])
async def get_agenda(
    context: Optional[str] = Query(None, description="Filtrar por contexto financeiro"),
    days: int = Query(30, ge=7, le=90, description="Janela de dias futuros"),
    include_estimates: bool = Query(True, description="Incluir recorrências sugeridas/estimadas"),
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Retorna faturas pendentes e compromissos recorrentes ordenados cronologicamente."""
    today = date.today()
    horizon = today + timedelta(days=days)
    authorized_ids = await get_authorized_account_ids(db, current_user)
    if authorized_ids is not None and not authorized_ids:
        return []

    # Define escopo de contexto respeitando RBAC
    parsed_ctx: Optional[FinancialContext] = None
    if current_user.role != UserRole.ADMIN:
        parsed_ctx = FinancialContext.HOUSEHOLD
    elif context and context.upper() not in ("ALL", "CONSOLIDATED", ""):
        try:
            parsed_ctx = FinancialContext(context.upper())
        except ValueError:
            parsed_ctx = None

    events: List[AgendaEventResponse] = []

    # 1. Faturas em aberto, fechadas ou vencidas
    bill_stmt = (
        select(Bill)
        .options(selectinload(Bill.account))
        .where(
            Bill.status.in_(["OPEN", "CLOSED", "OVERDUE"]),
            Bill.account.has(Account.is_hidden.is_(False)),
        )
    )
    if authorized_ids is not None:
        bill_stmt = bill_stmt.where(Bill.account_id.in_(authorized_ids))

    bills = (await db.execute(bill_stmt)).scalars().all()
    for b in bills:
        acc = b.account
        if not acc:
            continue
        acc_ctx = acc.owner_context.value if hasattr(acc.owner_context, "value") else str(acc.owner_context)
        if parsed_ctx is not None and acc_ctx.upper() != parsed_ctx.value:
            continue
        due_d = b.due_date.date() if isinstance(b.due_date, datetime) else b.due_date
        if due_d > horizon:
            continue
        remaining = max(Decimal("0.00"), Decimal(str(b.total_amount or 0)) - Decimal(str(b.paid_amount or 0)))
        if remaining <= 0:
            continue
        events.append(
            AgendaEventResponse(
                id=f"bill-{b.id}",
                type="BILL",
                date=due_d.isoformat(),
                title=f"Fatura {acc.name}",
                description=f"Fatura {b.status} · {acc.name}",
                amount=float(remaining),
                certainty="CONFIRMED",
                status=b.status,
                context=acc_ctx,
            )
        )

    # 2. Regras de recorrência (confirmadas e, opcionalmente, sugeridas)
    allowed_statuses = [RecurringStatus.CONFIRMED]
    if include_estimates:
        allowed_statuses.append(RecurringStatus.SUGGESTED)

    rule_stmt = select(RecurringRule).where(RecurringRule.status.in_(allowed_statuses))
    if authorized_ids is not None:
        rule_stmt = rule_stmt.where(RecurringRule.account_id.in_(authorized_ids))
    if parsed_ctx is not None:
        rule_stmt = rule_stmt.where(RecurringRule.context == parsed_ctx)

    rules = (await db.execute(rule_stmt)).scalars().all()
    for r in rules:
        due_d = _next_occurrence(r.day_of_month, today)
        if due_d > horizon:
            continue
        r_status = r.status.value if hasattr(r.status, "value") else str(r.status)
        r_ctx = r.context.value if hasattr(r.context, "value") else str(r.context)
        events.append(
            AgendaEventResponse(
                id=f"rec-{r.id}",
                rule_id=str(r.id),
                type="RECURRING",
                date=due_d.isoformat(),
                title=r.description_pattern,
                description=f"Recorrência {r.frequency} (dia {r.day_of_month})",
                amount=float(r.expected_amount or 0),
                certainty="CONFIRMED" if r_status == RecurringStatus.CONFIRMED.value else "ESTIMATED",
                status=r_status,
                context=r_ctx,
            )
        )

    events.sort(key=lambda e: e.date)
    return events


@router.post("/recurring", response_model=AgendaEventResponse, status_code=status.HTTP_201_CREATED)
async def create_recurring_rule(
    payload: RecurringCreateRequest,
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Cadastra manualmente uma regra recorrente confirmada na agenda."""
    authorized_ids = await get_authorized_account_ids(db, current_user)
    account_id = payload.account_id

    if not account_id:
        # Seleciona a primeira conta visível autorizada como padrão se não informada
        acc_stmt = select(Account).where(Account.is_active.is_(True), Account.is_hidden.is_(False))
        if authorized_ids is not None:
            acc_stmt = acc_stmt.where(Account.id.in_(authorized_ids))
        first_acc = (await db.execute(acc_stmt.limit(1))).scalar_one_or_none()
        if not first_acc:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Nenhuma conta ativa disponível para vincular a recorrência.",
            )
        account_id = first_acc.id
    elif authorized_ids is not None and account_id not in authorized_ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Conta não autorizada.")

    ctx = FinancialContext.HOUSEHOLD if current_user.role != UserRole.ADMIN else payload.context
    if ctx == FinancialContext.CONSOLIDATED:
        ctx = FinancialContext.HOUSEHOLD

    rule = RecurringRule(
        id=uuid.uuid4(),
        account_id=account_id,
        description_pattern=payload.description_pattern.strip(),
        expected_amount=payload.expected_amount,
        frequency=payload.frequency,
        day_of_month=payload.day_of_month,
        context=ctx,
        status=RecurringStatus.CONFIRMED,
    )
    db.add(rule)
    await db.commit()
    await db.refresh(rule)

    due_d = _next_occurrence(rule.day_of_month, date.today())
    ctx_val = rule.context.value if hasattr(rule.context, "value") else str(rule.context)
    return AgendaEventResponse(
        id=f"rec-{rule.id}",
        rule_id=str(rule.id),
        type="RECURRING",
        date=due_d.isoformat(),
        title=rule.description_pattern,
        description=f"Recorrência {rule.frequency} (dia {rule.day_of_month})",
        amount=float(rule.expected_amount),
        certainty="CONFIRMED",
        status=RecurringStatus.CONFIRMED.value,
        context=ctx_val,
    )


@router.patch("/recurring/{rule_id}", status_code=status.HTTP_200_OK)
async def update_recurring_status(
    rule_id: uuid.UUID,
    payload: RecurringStatusUpdateRequest,
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Confirma ou dispensa uma regra recorrente existente."""
    rule = await db.get(RecurringRule, rule_id)
    if not rule:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Recorrência não encontrada.")
    authorized_ids = await get_authorized_account_ids(db, current_user)
    if authorized_ids is not None and rule.account_id not in authorized_ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Acesso não autorizado a esta recorrência.")
    rule.status = payload.status
    await db.commit()
    status_val = rule.status.value if hasattr(rule.status, "value") else str(rule.status)
    return {"id": str(rule.id), "status": status_val}
