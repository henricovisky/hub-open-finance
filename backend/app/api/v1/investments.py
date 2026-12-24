"""
Rotas de consulta, gestão de classes, alvos, simulação e posições de investimentos (`/api/v1/investments`).

Expõe posições individuais e agrupadas, alocação atual vs. alvo por classe de ativos,
CRUD de classes e metas de alocação, reclassificação manual travada contra o sync,
resumo consolidado e simulador de aporte de rebalanceamento (apenas compras).
"""

import re
import uuid
from decimal import Decimal
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.deps import get_current_user, require_admin
from app.api.v1.accounts import get_authorized_account_ids
from app.core.database import get_db_session
from app.models.base import UserRole
from app.models.finance import Account
from app.models.investment import AssetAllocationTarget, AssetClass, Investment
from app.models.user import User
from app.schemas.investment import (
    AssetAllocationTargetRead,
    AssetAllocationTargetUpsert,
    AssetClassCreate,
    AssetClassRead,
    AssetClassUpdate,
    GroupedInvestmentPosition,
    InvestmentAssetClassUpdate,
    InvestmentPositionItem,
    InvestmentRead,
    PortfolioAllocationItem,
    SimulateContributionRequest,
    SimulateContributionResponse,
    SimulateContributionResponseItem,
)

router = APIRouter(prefix="/investments", tags=["investments"])


def _effective_class(inv: Investment) -> Optional[AssetClass]:
    """Retorna a classe efetiva do ativo (reclassificação manual tem prioridade sobre a do sync)."""
    return inv.manual_asset_class or inv.asset_class


def _serialize_investment(inv: Investment) -> InvestmentRead:
    """Converte um modelo ORM `Investment` para o schema `InvestmentRead` com classe efetiva."""
    ec = _effective_class(inv)
    return InvestmentRead(
        id=inv.id,
        account_id=inv.account_id,
        pluggy_investment_id=inv.pluggy_investment_id,
        code=inv.code,
        name=inv.name,
        type=inv.type,
        subtype=inv.subtype,
        asset_class_id=ec.id if ec else None,
        asset_class_code=ec.code if ec else None,
        asset_class_name=ec.name if ec else None,
        manual_asset_class_id=inv.manual_asset_class_id,
        is_manual_override=inv.manual_asset_class_id is not None,
        balance=inv.balance,
        invested_amount=inv.invested_amount,
        quantity=inv.quantity,
        value=inv.value,
        currency=inv.currency,
        due_date=inv.due_date,
        rate=inv.rate,
        rate_type=inv.rate_type,
        status=inv.status,
        account_name=inv.account.name if inv.account else None,
        owner_context=inv.account.owner_context if inv.account else None,
    )


@router.get("", response_model=List[InvestmentRead])
async def list_investments(
    account_id: Optional[uuid.UUID] = Query(None, description="Filtrar por conta de custódia"),
    asset_class_code: Optional[str] = Query(None, alias="asset_class", description="Filtrar por código da classe de ativos"),
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """
    Lista posições de investimentos em custódia respeitando isolamento RBAC.
    - Administrador visualiza todas as posições.
    - Membro visualiza apenas posições de contas autorizadas.
    """
    stmt = (
        select(Investment)
        .join(Account)
        .options(
            selectinload(Investment.account),
            selectinload(Investment.asset_class),
            selectinload(Investment.manual_asset_class),
        )
        .order_by(Investment.balance.desc())
    )

    authorized_ids = await get_authorized_account_ids(db, current_user)
    if authorized_ids is not None:
        if not authorized_ids:
            return []
        stmt = stmt.where(Investment.account_id.in_(authorized_ids))

    if account_id:
        stmt = stmt.where(Investment.account_id == account_id)

    investments = (await db.execute(stmt)).scalars().all()

    response = []
    for inv in investments:
        ec = _effective_class(inv)
        if asset_class_code and (not ec or ec.code != asset_class_code.upper()):
            continue
        response.append(_serialize_investment(inv))
    return response


@router.get("/portfolio", response_model=List[PortfolioAllocationItem])
async def get_portfolio_allocation(
    context: Optional[str] = Query(None, description="Filtrar por contexto de custódia"),
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """Retorna a alocação atual vs. alvo consolidada por classe de ativos."""
    stmt = (
        select(Investment)
        .join(Account)
        .options(
            selectinload(Investment.account),
            selectinload(Investment.asset_class),
            selectinload(Investment.manual_asset_class),
        )
    )

    authorized_ids = await get_authorized_account_ids(db, current_user)
    if authorized_ids is not None:
        if not authorized_ids:
            return []
        stmt = stmt.where(Investment.account_id.in_(authorized_ids))

    if context and context.upper() not in ("CONSOLIDATED", "ALL"):
        stmt = stmt.where(Account.owner_context == context.upper())

    investments = (await db.execute(stmt)).scalars().all()

    class_totals: dict[str, float] = {}
    total_val = 0.0

    for inv in investments:
        ec = _effective_class(inv)
        class_name = ec.name if ec else (inv.type or "Outros")
        bal = float(inv.balance or 0.0)
        class_totals[class_name] = class_totals.get(class_name, 0.0) + bal
        total_val += bal

    targets = await _load_targets(db, context)
    allocation: List[PortfolioAllocationItem] = []
    for name, val in sorted(class_totals.items(), key=lambda x: x[1], reverse=True):
        pct = (val / total_val * 100.0) if total_val > 0 else 0.0
        allocation.append(
            PortfolioAllocationItem(
                name=name,
                currentVal=round(val, 2),
                current=round(pct, 1),
                target=round(targets.get(name, pct), 1),
            )
        )
    # Inclui classes que possuem meta configurada mesmo ainda sem posição aberta
    for name, target in targets.items():
        if name not in class_totals:
            allocation.append(PortfolioAllocationItem(name=name, currentVal=0.0, current=0.0, target=round(target, 1)))

    return allocation


async def _load_targets(db: AsyncSession, context: Optional[str]) -> dict[str, float]:
    """Carrega alvos percentuais por nome de classe para o contexto, com fallback para `ALL`."""
    ctx_key = context or "ALL"
    stmt = (
        select(AssetAllocationTarget, AssetClass)
        .join(AssetClass, AssetAllocationTarget.asset_class_id == AssetClass.id)
        .where(AssetAllocationTarget.context.in_([ctx_key, "ALL"]))
    )
    rows = (await db.execute(stmt)).all()
    result: dict[str, float] = {}
    for target, asset_class in rows:
        if target.context == ctx_key or asset_class.name not in result:
            result[asset_class.name] = float(target.target_pct)
    return result


@router.get("/asset-classes")
async def list_asset_classes(
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """Lista as classes de ativos disponíveis com a contagem de posições vinculadas."""
    rows = (await db.execute(select(AssetClass).order_by(AssetClass.name))).scalars().all()
    class_counts = (
        await db.execute(
            select(AssetClass.id, func.count(Investment.id).label("count"))
            .outerjoin(
                Investment,
                (Investment.asset_class_id == AssetClass.id) | (Investment.manual_asset_class_id == AssetClass.id),
            )
            .group_by(AssetClass.id)
        )
    ).all()
    count_map = {str(row[0]): row[1] for row in class_counts}
    return [
        {"id": str(c.id), "code": c.code, "name": c.name, "investment_count": count_map.get(str(c.id), 0)}
        for c in rows
    ]


@router.post("/asset-classes", response_model=AssetClassRead, status_code=status.HTTP_201_CREATED)
async def create_asset_class(
    payload: AssetClassCreate,
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_admin),
):
    """Cria uma nova classe de ativos (restrito ao ADMIN)."""
    code = payload.code.strip().upper()
    name = payload.name.strip()

    if not name or not code:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="name e code são obrigatórios e não podem estar vazios.",
        )

    if (await db.execute(select(AssetClass).where(AssetClass.name == name))).scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Já existe uma classe de ativos com name '{name}'.")

    if (await db.execute(select(AssetClass).where(AssetClass.code == code))).scalar_one_or_none():
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Já existe uma classe de ativos com code '{code}'.")

    asset_class = AssetClass(name=name, code=code)
    db.add(asset_class)
    await db.commit()
    await db.refresh(asset_class)

    return AssetClassRead(
        id=asset_class.id,
        name=asset_class.name,
        code=asset_class.code,
        created_at=asset_class.created_at,
        investment_count=0,
    )


@router.patch("/asset-classes/{class_id}", response_model=AssetClassRead)
async def update_asset_class(
    class_id: uuid.UUID,
    payload: AssetClassUpdate,
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_admin),
):
    """Atualiza nome e/ou código de uma classe de ativos (restrito ao ADMIN)."""
    asset_class = await db.get(AssetClass, class_id)
    if not asset_class:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Classe de ativo não encontrada.")

    updates = {}
    if payload.name is not None:
        name = payload.name.strip()
        if not name:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="name não pode estar vazio.")
        if (await db.execute(select(AssetClass).where(AssetClass.name == name, AssetClass.id != class_id))).scalar_one_or_none():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Já existe uma classe de ativos com name '{name}'.")
        updates["name"] = name

    if payload.code is not None:
        code = payload.code.strip().upper()
        if not code:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="code não pode estar vazio.")
        if (await db.execute(select(AssetClass).where(AssetClass.code == code, AssetClass.id != class_id))).scalar_one_or_none():
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=f"Já existe uma classe de ativos com code '{code}'.")
        updates["code"] = code

    if not updates:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Nenhum campo fornecido para atualização.")

    for field, value in updates.items():
        setattr(asset_class, field, value)

    await db.commit()
    await db.refresh(asset_class)

    return AssetClassRead(
        id=asset_class.id,
        name=asset_class.name,
        code=asset_class.code,
        created_at=asset_class.created_at,
    )


@router.delete("/asset-classes/{class_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_asset_class(
    class_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(require_admin),
):
    """Remove uma classe de ativos (ativos ficam sem classe e alvos ligados são removidos)."""
    asset_class = await db.get(AssetClass, class_id)
    if not asset_class:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Classe de ativo não encontrada.")
    await db.delete(asset_class)
    await db.commit()
    return None


@router.get("/allocation-targets", response_model=List[AssetAllocationTargetRead])
async def list_allocation_targets(
    context: Optional[str] = Query(None, description="Filtrar por contexto"),
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """Lista as alocações-alvo configuradas por classe de ativo."""
    stmt = select(AssetAllocationTarget, AssetClass).join(
        AssetClass, AssetAllocationTarget.asset_class_id == AssetClass.id
    )
    if context:
        stmt = stmt.where(AssetAllocationTarget.context == context)
    rows = (await db.execute(stmt)).all()
    return [
        AssetAllocationTargetRead(
            id=target.id,
            asset_class_id=target.asset_class_id,
            asset_class_code=asset_class.code,
            asset_class_name=asset_class.name,
            context=target.context,
            target_pct=target.target_pct,
            updated_by=target.updated_by,
            updated_at=target.updated_at,
        )
        for target, asset_class in rows
    ]


@router.put("/allocation-targets", response_model=List[AssetAllocationTargetRead])
async def upsert_allocation_targets(
    payload: List[AssetAllocationTargetUpsert],
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """Cria ou atualiza (upsert) alocações-alvo percentuais garantindo soma máxima de 100% por contexto."""
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Apenas administradores podem configurar alvos.")
    for item in payload:
        if item.target_pct < 0 or item.target_pct > 100:
            raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="target_pct deve estar entre 0 e 100.")
        stmt = select(AssetAllocationTarget).where(
            AssetAllocationTarget.asset_class_id == item.asset_class_id,
            AssetAllocationTarget.context == item.context,
        )
        existing = (await db.execute(stmt)).scalar_one_or_none()
        if existing:
            existing.target_pct = item.target_pct
            existing.updated_by = current_user.id
        else:
            db.add(
                AssetAllocationTarget(
                    asset_class_id=item.asset_class_id,
                    context=item.context,
                    target_pct=item.target_pct,
                    updated_by=current_user.id,
                )
            )
    await db.flush()
    for ctx in {item.context for item in payload}:
        total = (
            await db.execute(
                select(func.coalesce(func.sum(AssetAllocationTarget.target_pct), 0)).where(
                    AssetAllocationTarget.context == ctx
                )
            )
        ).scalar()
        if float(total or 0) > 100.01:
            await db.rollback()
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"A soma dos alvos do contexto {ctx} passa de 100%.",
            )
    await db.commit()
    return await list_allocation_targets(context=None, db=db, current_user=current_user)


@router.delete("/allocation-targets/{target_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_allocation_target(
    target_id: uuid.UUID,
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """Remove uma alocação-alvo (restrito ao ADMIN)."""
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Apenas administradores podem remover alvos.")
    target = (
        await db.execute(select(AssetAllocationTarget).where(AssetAllocationTarget.id == target_id))
    ).scalar_one_or_none()
    if not target:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Alvo não encontrado.")
    await db.delete(target)
    await db.commit()


@router.patch("/{id}/asset-class", response_model=InvestmentRead)
async def reclassify_investment(
    id: uuid.UUID,
    payload: InvestmentAssetClassUpdate,
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """
    Reclassifica manualmente um ativo travando a escolha contra futuras sincronizações.
    Envie `asset_class_id=null` para retornar à classificação automática do sync.
    """
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Apenas administradores podem reclassificar ativos.")

    stmt = (
        select(Investment)
        .options(
            selectinload(Investment.account),
            selectinload(Investment.asset_class),
            selectinload(Investment.manual_asset_class),
        )
        .where(Investment.id == id)
    )
    inv = (await db.execute(stmt)).scalar_one_or_none()
    if not inv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Investimento não encontrado.")

    nova_classe = None
    if payload.asset_class_id is not None:
        nova_classe = await db.get(AssetClass, payload.asset_class_id)
        if not nova_classe:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Classe de ativo não encontrada.")

    inv.manual_asset_class_id = payload.asset_class_id
    inv.manual_asset_class = nova_classe
    await db.commit()
    return _serialize_investment(inv)


@router.post("/simulate-contribution", response_model=SimulateContributionResponse)
async def simulate_contribution(
    payload: SimulateContributionRequest,
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """Simula a distribuição de um aporte seguindo os alvos (apenas compras, sem resgates)."""
    if payload.amount <= 0:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="O aporte deve ser maior que zero.")

    stmt = (
        select(Investment)
        .join(Account)
        .options(
            selectinload(Investment.account),
            selectinload(Investment.asset_class),
            selectinload(Investment.manual_asset_class),
        )
    )
    authorized_ids = await get_authorized_account_ids(db, current_user)
    if authorized_ids is not None:
        if not authorized_ids:
            return []
        stmt = stmt.where(Investment.account_id.in_(authorized_ids))
    if payload.context and payload.context.upper() not in ("CONSOLIDATED", "ALL"):
        stmt = stmt.where(Account.owner_context == payload.context.upper())

    investments = (await db.execute(stmt)).scalars().all()
    balances: dict[str, float] = {}
    codes: dict[str, str] = {}
    for inv in investments:
        ec = _effective_class(inv)
        name, code = (ec.name, ec.code) if ec else (inv.type or "Outros", inv.type or "OTHER")
        balances[name] = balances.get(name, 0.0) + float(inv.balance or 0.0)
        codes[name] = code

    targets = await _load_targets(db, payload.context)
    configured = {name: pct for name, pct in targets.items() if pct > 0}
    if not configured:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Nenhum alvo configurado. Configure as alocações-alvo antes de simular.",
        )
    total_target = sum(configured.values())
    if total_target > 100.01:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="A soma dos alvos não pode passar de 100%.")

    total_current = sum(balances.values())
    new_total = total_current + float(payload.amount)
    deficits: dict[str, float] = {}
    for name, pct in configured.items():
        target_value = new_total * pct / 100.0
        deficits[name] = max(target_value - balances.get(name, 0.0), 0.0)

    deficit_sum = sum(deficits.values())
    if deficit_sum <= 0:
        # Carteira já acima dos alvos configurados: distribui proporcionalmente aos alvos
        deficit_sum = total_target
        deficits = dict(configured)

    items: list[SimulateContributionResponseItem] = []
    for name, pct in configured.items():
        current = balances.get(name, 0.0)
        current_pct = (current / total_current * 100.0) if total_current > 0 else 0.0
        suggested = float(payload.amount) * deficits[name] / deficit_sum
        new_balance = current + suggested
        items.append(
            SimulateContributionResponseItem(
                asset_class_code=codes.get(name, name.upper()[:20]),
                asset_class_name=name,
                current_balance=Decimal(str(round(current, 2))),
                current_pct=round(current_pct, 2),
                target_pct=pct,
                suggested_amount=Decimal(str(round(suggested, 2))),
                suggested_pct=round((suggested / float(payload.amount) * 100.0) if float(payload.amount) > 0 else 0.0, 2),
                new_balance=Decimal(str(round(new_balance, 2))),
                new_pct=round((new_balance / new_total * 100.0) if new_total > 0 else 0.0, 2),
            )
        )

    items.sort(key=lambda i: float(i.suggested_amount), reverse=True)
    return SimulateContributionResponse(total_amount=payload.amount, items=items)


@router.get("/positions", response_model=List[GroupedInvestmentPosition])
async def list_grouped_positions(
    context: Optional[str] = Query(None, description="Filtrar por contexto de custódia"),
    include_zero: bool = Query(False, description="Inclui posições zeradas (histórico para IR)."),
    asset_class: Optional[str] = Query(None, description="Filtrar por código da classe de ativos"),
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """
    Lista posições agrupadas por instituição + produto (ex.: agrupa vários CDBs do mesmo banco).
    Por padrão oculta posições encerradas (saldo zero); `include_zero=true` preserva histórico para IR.
    """
    stmt = (
        select(Investment)
        .join(Account)
        .outerjoin(
            AssetClass,
            func.coalesce(Investment.manual_asset_class_id, Investment.asset_class_id) == AssetClass.id,
        )
        .options(
            selectinload(Investment.account).selectinload(Account.connection),
            selectinload(Investment.asset_class),
            selectinload(Investment.manual_asset_class),
        )
        .order_by(Investment.balance.desc())
    )

    authorized_ids = await get_authorized_account_ids(db, current_user)
    if authorized_ids is not None:
        if not authorized_ids:
            return []
        stmt = stmt.where(Investment.account_id.in_(authorized_ids))
    if context and context.upper() not in ("CONSOLIDATED", "ALL"):
        stmt = stmt.where(Account.owner_context == context.upper())
    if asset_class:
        stmt = stmt.where(AssetClass.code == asset_class.upper())

    investments = (await db.execute(stmt)).scalars().all()

    groups: dict[tuple[str, str], dict] = {}
    for inv in investments:
        balance = Decimal(str(inv.balance or 0))
        if not include_zero and balance == 0:
            continue
        account = inv.account
        institution = (
            account.connection.institution_name
            if account and account.connection and account.connection.institution_name
            else (account.name if account else "Sem instituição")
        )
        normalized = re.sub(r"\s+", " ", (inv.name or "").strip().upper())
        key = (institution.strip().upper(), normalized)
        group = groups.setdefault(
            key,
            {
                "name": inv.name or "Sem nome",
                "institution": institution,
                "balance": Decimal("0"),
                "invested_amount": Decimal("0"),
                "classes": set(),
                "positions": [],
            },
        )
        group["balance"] += balance
        if inv.invested_amount is not None:
            group["invested_amount"] += Decimal(str(inv.invested_amount))
        eff = _effective_class(inv)
        if eff:
            group["classes"].add((eff.code, eff.name))
        group["positions"].append(
            InvestmentPositionItem(
                id=inv.id,
                account_name=account.name if account else None,
                balance=balance,
                invested_amount=inv.invested_amount,
                quantity=inv.quantity,
                due_date=inv.due_date,
                rate=inv.rate,
                rate_type=inv.rate_type,
                status=inv.status,
            )
        )

    response = []
    for group in groups.values():
        classes = sorted(group["classes"])
        code = classes[0][0] if len(classes) == 1 else ("MISTA" if classes else None)
        name = classes[0][1] if len(classes) == 1 else ("Classes mistas" if classes else None)
        response.append(
            GroupedInvestmentPosition(
                name=group["name"],
                institution=group["institution"],
                asset_class_code=code,
                asset_class_name=name,
                balance=group["balance"],
                invested_amount=group["invested_amount"],
                positions_count=len(group["positions"]),
                positions=group["positions"],
            )
        )

    response.sort(key=lambda item: item.balance, reverse=True)
    return response


@router.get("/summary")
async def get_investments_summary(
    context: Optional[str] = Query(None, description="Filtrar por contexto de custódia"),
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """
    Retorna resumo consolidado da carteira (total custodiado, total investido, ganho/perda e alocação).
    Registrado antes de `/{id}` para evitar colisão de rota (HTTP 422).
    """
    stmt = (
        select(Investment)
        .join(Account)
        .options(
            selectinload(Investment.account),
            selectinload(Investment.asset_class),
            selectinload(Investment.manual_asset_class),
        )
    )
    authorized_ids = await get_authorized_account_ids(db, current_user)
    if authorized_ids is not None:
        if not authorized_ids:
            return {
                "total_balance": "0.00",
                "total_invested": "0.00",
                "total_gain": "0.00",
                "gain_pct": 0.0,
                "positions_count": 0,
                "allocation": [],
            }
        stmt = stmt.where(Investment.account_id.in_(authorized_ids))
    if context and context.upper() not in ("CONSOLIDATED", "ALL"):
        stmt = stmt.where(Account.owner_context == context.upper())

    investments = (await db.execute(stmt)).scalars().all()
    total_balance = sum((Decimal(str(i.balance or 0)) for i in investments), Decimal("0.00"))
    total_invested = sum((Decimal(str(i.invested_amount or 0)) for i in investments if i.invested_amount is not None), Decimal("0.00"))
    total_gain = total_balance - total_invested if total_invested > 0 else Decimal("0.00")
    gain_pct = round(float(total_gain / total_invested * 100), 2) if total_invested > 0 else 0.0
    allocation = await get_portfolio_allocation(context=context, db=db, current_user=current_user)
    return {
        "total_balance": str(total_balance.quantize(Decimal("0.01"))),
        "total_invested": str(total_invested.quantize(Decimal("0.01"))),
        "total_gain": str(total_gain.quantize(Decimal("0.01"))),
        "gain_pct": gain_pct,
        "positions_count": len(investments),
        "allocation": [item.model_dump() for item in allocation],
    }


@router.get("/{id}", response_model=InvestmentRead)
async def get_investment(
    id: uuid.UUID,
    db: AsyncSession = Depends(get_db_session),
    current_user: User = Depends(get_current_user),
):
    """Obtém detalhes de uma posição de investimento específica."""
    stmt = (
        select(Investment)
        .options(
            selectinload(Investment.account),
            selectinload(Investment.asset_class),
            selectinload(Investment.manual_asset_class),
        )
        .where(Investment.id == id)
    )
    inv = (await db.execute(stmt)).scalar_one_or_none()

    if not inv:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Investimento não encontrado.")

    authorized_ids = await get_authorized_account_ids(db, current_user)
    if authorized_ids is not None and inv.account_id not in authorized_ids:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Acesso não autorizado a este investimento.")

    return _serialize_investment(inv)
