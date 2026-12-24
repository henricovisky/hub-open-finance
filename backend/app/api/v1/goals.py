"""
Rotas de gestão de Metas Financeiras e Aportes (`/api/v1/goals`).

Expõe listagem com cálculo automático de valor acumulado, percentual concluído
e ritmo mensal necessário, além de criação, edição, exclusão e registro de aportes
sobre os modelos existentes `Goal` e `GoalContribution`.
"""

import uuid
from datetime import date
from decimal import Decimal
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.deps import require_user
from app.core.database import get_db_session
from app.models.base import FinancialContext, UserRole
from app.models.planning import Goal, GoalContribution, GoalContributionSource, GoalStatus
from app.models.user import User

router = APIRouter(prefix="/goals", tags=["goals"])


class GoalCreateRequest(BaseModel):
    """Payload de criação de uma nova meta financeira."""

    name: str = Field(min_length=1, max_length=255)
    target_amount: Decimal = Field(gt=0)
    target_date: Optional[date] = None
    context: FinancialContext = FinancialContext.HOUSEHOLD
    linked_account_id: Optional[uuid.UUID] = None


class GoalUpdateRequest(BaseModel):
    """Payload de atualização parcial de uma meta existente."""

    name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    target_amount: Optional[Decimal] = Field(default=None, gt=0)
    target_date: Optional[date] = None
    status: Optional[GoalStatus] = None


class GoalContributionRequest(BaseModel):
    """Payload para registrar um novo aporte manual em uma meta."""

    amount: Decimal = Field(gt=0)
    date: Optional[date] = None
    notes: Optional[str] = Field(default=None, max_length=500)


class GoalResponse(BaseModel):
    """Resumo serializado de meta financeira com progresso e ritmo mensal necessário."""

    id: str
    name: str
    context: str
    target_amount: float
    current_amount: float
    percent: float
    target_date: Optional[str] = None
    monthly_contribution_needed: float
    status: str
    contributions_count: int


def _serialize_goal(goal: Goal) -> GoalResponse:
    """Calcula progresso acumulado e aporte mensal sugerido a partir das contribuições."""
    current = sum((Decimal(str(c.amount or 0)) for c in (goal.contributions or [])), Decimal("0.00"))
    target = Decimal(str(goal.target_amount or 0))
    remaining = max(Decimal("0.00"), target - current)
    pct = round(float(current / target * 100), 1) if target > 0 else 0.0

    # Calcula meses restantes até a data alvo (mínimo de 1 mês para evitar divisão por zero)
    if goal.target_date:
        today = date.today()
        months_left = (goal.target_date.year - today.year) * 12 + (goal.target_date.month - today.month)
        months_left = max(1, months_left)
    else:
        months_left = 12
    monthly_needed = float((remaining / Decimal(months_left)).quantize(Decimal("0.01"))) if remaining > 0 else 0.0

    ctx_val = goal.context.value if hasattr(goal.context, "value") else str(goal.context)
    status_val = goal.status.value if hasattr(goal.status, "value") else str(goal.status)
    return GoalResponse(
        id=str(goal.id),
        name=goal.name,
        context=ctx_val,
        target_amount=float(target),
        current_amount=float(current),
        percent=pct,
        target_date=goal.target_date.isoformat() if goal.target_date else None,
        monthly_contribution_needed=monthly_needed,
        status=status_val,
        contributions_count=len(goal.contributions or []),
    )


def _check_goal_access(goal: Goal, user: User) -> None:
    """Impede que usuários MEMBER visualizem ou alterem metas fora do contexto HOUSEHOLD."""
    ctx_val = goal.context.value if hasattr(goal.context, "value") else str(goal.context)
    if user.role != UserRole.ADMIN and ctx_val.upper() != FinancialContext.HOUSEHOLD.value:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Acesso não autorizado a esta meta.")


@router.get("", response_model=List[GoalResponse])
async def list_goals(
    context: Optional[str] = Query(None, description="Filtrar por contexto financeiro"),
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Lista metas financeiras respeitando o contexto solicitado e RBAC."""
    stmt = select(Goal).options(selectinload(Goal.contributions)).order_by(Goal.created_at.desc())

    if current_user.role != UserRole.ADMIN:
        stmt = stmt.where(Goal.context == FinancialContext.HOUSEHOLD)
    elif context and context.upper() not in ("ALL", "CONSOLIDATED", ""):
        try:
            stmt = stmt.where(Goal.context == FinancialContext(context.upper()))
        except ValueError:
            pass

    goals = (await db.execute(stmt)).scalars().all()
    return [_serialize_goal(g) for g in goals]


@router.post("", response_model=GoalResponse, status_code=status.HTTP_201_CREATED)
async def create_goal(
    payload: GoalCreateRequest,
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Cria uma nova meta financeira no contexto autorizado."""
    ctx = FinancialContext.HOUSEHOLD if current_user.role != UserRole.ADMIN else payload.context
    if ctx == FinancialContext.CONSOLIDATED:
        ctx = FinancialContext.HOUSEHOLD

    goal = Goal(
        id=uuid.uuid4(),
        name=payload.name.strip(),
        context=ctx,
        target_amount=payload.target_amount,
        target_date=payload.target_date,
        linked_account_id=payload.linked_account_id,
        created_by=current_user.id,
        status=GoalStatus.IN_PROGRESS,
    )
    db.add(goal)
    await db.commit()
    stmt = select(Goal).options(selectinload(Goal.contributions)).where(Goal.id == goal.id)
    goal = (await db.execute(stmt)).scalar_one()
    return _serialize_goal(goal)


@router.patch("/{goal_id}", response_model=GoalResponse)
async def update_goal(
    goal_id: uuid.UUID,
    payload: GoalUpdateRequest,
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Atualiza metadados ou status de uma meta financeira."""
    stmt = select(Goal).options(selectinload(Goal.contributions)).where(Goal.id == goal_id)
    goal = (await db.execute(stmt)).scalar_one_or_none()
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meta não encontrada.")
    _check_goal_access(goal, current_user)

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(goal, field, value.strip() if field == "name" and isinstance(value, str) else value)

    await db.commit()
    await db.refresh(goal)
    return _serialize_goal(goal)


@router.delete("/{goal_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_goal(
    goal_id: uuid.UUID,
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Remove uma meta e seus aportes associados (cascade)."""
    goal = await db.get(Goal, goal_id)
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meta não encontrada.")
    _check_goal_access(goal, current_user)
    await db.delete(goal)
    await db.commit()


@router.post("/{goal_id}/contributions", response_model=GoalResponse, status_code=status.HTTP_201_CREATED)
async def add_goal_contribution(
    goal_id: uuid.UUID,
    payload: GoalContributionRequest,
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Registra um aporte manual em uma meta e marca como COMPLETED ao atingir o alvo."""
    stmt = select(Goal).options(selectinload(Goal.contributions)).where(Goal.id == goal_id)
    goal = (await db.execute(stmt)).scalar_one_or_none()
    if not goal:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Meta não encontrada.")
    _check_goal_access(goal, current_user)

    contribution = GoalContribution(
        id=uuid.uuid4(),
        goal_id=goal.id,
        date=payload.date or date.today(),
        amount=payload.amount,
        source=GoalContributionSource.MANUAL,
        notes=payload.notes.strip() if payload.notes else None,
    )
    db.add(contribution)
    await db.flush()

    # Recalcula o acumulado consultando diretamente o banco (evita cache da coleção ORM carregada antes do flush)
    contrib_rows = (
        await db.execute(select(GoalContribution).where(GoalContribution.goal_id == goal.id))
    ).scalars().all()
    total_after = sum((Decimal(str(c.amount or 0)) for c in contrib_rows), Decimal("0.00"))
    if total_after >= Decimal(str(goal.target_amount or 0)):
        goal.status = GoalStatus.COMPLETED

    # Guarda o UUID antes do expire_all() para evitar lazy-load síncrono no SQLAlchemy async
    target_goal_id = goal.id
    await db.commit()
    db.expire_all()
    stmt_reload = select(Goal).options(selectinload(Goal.contributions)).where(Goal.id == target_goal_id)
    goal = (await db.execute(stmt_reload)).scalar_one()
    return _serialize_goal(goal)
