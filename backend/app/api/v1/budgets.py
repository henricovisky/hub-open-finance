"""
Rotas de gestão de Orçamentos mensais por categoria (`/api/v1/budgets`).

Reaproveita o modelo `Category` (`budget_amount`) e agrega as despesas efetivas
do período selecionado nas contas autorizadas não ocultas, projetando o fechamento
linear até o último dia do mês.
"""

import calendar
import uuid
from datetime import datetime, timezone
from decimal import Decimal
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import require_user
from app.api.v1.accounts import get_authorized_account_ids
from app.api.v1.dashboard import get_month_range
from app.core.database import get_db_session
from app.models.base import FinancialContext, UserRole
from app.models.finance import Account, Category, Transaction, TransactionType
from app.models.user import User

router = APIRouter(prefix="/budgets", tags=["budgets"])


class BudgetItemResponse(BaseModel):
    """Representação serializada de um orçamento mensal com consumo real e projeção."""

    id: str
    category_id: str
    category: str
    context: str
    limit: float
    spent: float
    projected: float
    is_essential: bool
    percent: float


class BudgetUpsertRequest(BaseModel):
    """Payload para criar ou definir o limite mensal de uma categoria existente ou nova."""

    category_id: Optional[uuid.UUID] = None
    name: Optional[str] = Field(default=None, max_length=100)
    context: FinancialContext = FinancialContext.HOUSEHOLD
    limit: Decimal = Field(gt=0)
    is_essential: bool = True


class BudgetUpdateRequest(BaseModel):
    """Payload de atualização do limite mensal de orçamento."""

    limit: Decimal = Field(ge=0)


def _parse_period(period: Optional[str]) -> tuple[int, int]:
    """Interpreta `YYYY-MM` ou utiliza o mês/ano UTC corrente como padrão."""
    now = datetime.now(timezone.utc)
    if period and isinstance(period, str) and "-" in period:
        try:
            y, m = map(int, period.split("-")[:2])
            if 1 <= m <= 12:
                return y, m
        except ValueError:
            pass
    return now.year, now.month


@router.get("", response_model=List[BudgetItemResponse])
async def list_budgets(
    context: Optional[str] = Query(None, description="Filtrar por contexto financeiro"),
    period: Optional[str] = Query(None, description="Período no formato YYYY-MM"),
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Lista todas as categorias de despesa com meta mensal (`budget_amount > 0`)."""
    now = datetime.now(timezone.utc)
    year, month = _parse_period(period)
    cur_start, cur_end = get_month_range(year, month)
    days_in_month = calendar.monthrange(year, month)[1]

    # Determina o fator de projeção linear até o fim do mês selecionado
    if (year, month) == (now.year, now.month):
        elapsed_days = max(1, now.day)
        projection_factor = days_in_month / elapsed_days
    else:
        projection_factor = 1.0

    # Resolve filtro de contexto respeitando RBAC (MEMBER restrito a HOUSEHOLD)
    parsed_ctx: Optional[FinancialContext] = None
    if current_user.role != UserRole.ADMIN:
        parsed_ctx = FinancialContext.HOUSEHOLD
    elif context and context.upper() not in ("ALL", "CONSOLIDATED", ""):
        try:
            parsed_ctx = FinancialContext(context.upper())
        except ValueError:
            parsed_ctx = None

    cat_stmt = (
        select(Category)
        .where(
            Category.budget_amount.is_not(None),
            Category.budget_amount > 0,
            Category.name.not_in(["💼 Salário", "💵 Outras Entradas"]),
        )
        .order_by(Category.is_essential.desc(), Category.name.asc())
    )
    if parsed_ctx is not None:
        cat_stmt = cat_stmt.where(Category.context == parsed_ctx)
    categories = (await db.execute(cat_stmt)).scalars().all()
    if not categories:
        return []

    authorized_ids = await get_authorized_account_ids(db, current_user)
    spent_by_cat: dict[uuid.UUID, Decimal] = {}
    if authorized_ids is None or len(authorized_ids) > 0:
        tx_filters = [
            Transaction.date >= cur_start,
            Transaction.date <= cur_end,
            Transaction.type == TransactionType.EXPENSE,
            Transaction.is_internal_transfer.is_(False),
            Transaction.is_ignored_in_analytics.is_(False),
            Transaction.account.has(Account.is_hidden.is_(False)),
            Transaction.category_id.in_([c.id for c in categories]),
        ]
        if authorized_ids is not None:
            tx_filters.append(Transaction.account_id.in_(authorized_ids))
        if parsed_ctx is not None:
            tx_filters.append(Transaction.context == parsed_ctx)

        tx_stmt = (
            select(Transaction.category_id, func.coalesce(func.sum(func.abs(Transaction.amount)), 0))
            .where(*tx_filters)
            .group_by(Transaction.category_id)
        )
        for cat_id, total in (await db.execute(tx_stmt)).all():
            if cat_id is not None:
                spent_by_cat[cat_id] = Decimal(str(total or 0))

    items: List[BudgetItemResponse] = []
    for cat in categories:
        limit_val = float(cat.budget_amount or 0)
        spent_val = float(spent_by_cat.get(cat.id, Decimal("0.00")))
        projected_val = round(spent_val * projection_factor, 2)
        pct = round((spent_val / limit_val) * 100, 1) if limit_val > 0 else 0.0
        ctx_val = cat.context.value if hasattr(cat.context, "value") else str(cat.context)
        items.append(
            BudgetItemResponse(
                id=str(cat.id),
                category_id=str(cat.id),
                category=cat.name,
                context=ctx_val,
                limit=round(limit_val, 2),
                spent=round(spent_val, 2),
                projected=projected_val,
                is_essential=cat.is_essential,
                percent=pct,
            )
        )
    return items


@router.post("", response_model=BudgetItemResponse, status_code=status.HTTP_201_CREATED)
async def upsert_budget(
    payload: BudgetUpsertRequest,
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Define orçamento para uma categoria existente ou cria uma nova categoria com limite."""
    target_cat: Optional[Category] = None
    if payload.category_id:
        target_cat = await db.get(Category, payload.category_id)
        if not target_cat:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Categoria não encontrada.")
        if target_cat.context == FinancialContext.PERSONAL and current_user.role != UserRole.ADMIN:
            raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Apenas ADMIN pode editar orçamento Pessoal.")
        target_cat.budget_amount = payload.limit
    else:
        if not payload.name or not payload.name.strip():
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Informe category_id ou name.")
        ctx = FinancialContext.HOUSEHOLD if current_user.role != UserRole.ADMIN else payload.context
        if ctx == FinancialContext.CONSOLIDATED:
            ctx = FinancialContext.HOUSEHOLD
        target_cat = Category(
            id=uuid.uuid4(),
            name=payload.name.strip(),
            context=ctx,
            budget_amount=payload.limit,
            is_essential=payload.is_essential,
        )
        db.add(target_cat)

    await db.commit()
    await db.refresh(target_cat)
    ctx_val = target_cat.context.value if hasattr(target_cat.context, "value") else str(target_cat.context)
    return BudgetItemResponse(
        id=str(target_cat.id),
        category_id=str(target_cat.id),
        category=target_cat.name,
        context=ctx_val,
        limit=float(target_cat.budget_amount or 0),
        spent=0.0,
        projected=0.0,
        is_essential=target_cat.is_essential,
        percent=0.0,
    )


@router.patch("/{category_id}", response_model=BudgetItemResponse)
async def update_budget(
    category_id: uuid.UUID,
    payload: BudgetUpdateRequest,
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Atualiza o limite mensal de orçamento de uma categoria."""
    cat = await db.get(Category, category_id)
    if not cat:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Categoria não encontrada.")
    if cat.context == FinancialContext.PERSONAL and current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Apenas ADMIN pode editar orçamento Pessoal.")
    cat.budget_amount = payload.limit
    await db.commit()
    await db.refresh(cat)
    ctx_val = cat.context.value if hasattr(cat.context, "value") else str(cat.context)
    return BudgetItemResponse(
        id=str(cat.id),
        category_id=str(cat.id),
        category=cat.name,
        context=ctx_val,
        limit=float(cat.budget_amount or 0),
        spent=0.0,
        projected=0.0,
        is_essential=cat.is_essential,
        percent=0.0,
    )


@router.delete("/{category_id}", status_code=status.HTTP_204_NO_CONTENT)
async def remove_budget(
    category_id: uuid.UUID,
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Remove o orçamento de uma categoria zerando `budget_amount` (preserva a categoria)."""
    cat = await db.get(Category, category_id)
    if not cat:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Categoria não encontrada.")
    if cat.context == FinancialContext.PERSONAL and current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Apenas ADMIN pode remover orçamento Pessoal.")
    cat.budget_amount = Decimal("0.00")
    await db.commit()
