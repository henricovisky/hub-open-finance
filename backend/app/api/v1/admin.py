"""
Rotas administrativas e operacionais (`/api/v1/admin`).

Concentra operações restritas ao perfil ADMIN: limpeza integral de dados
financeiros com trilha de auditoria, diagnóstico de saúde/defasagem das
conexões e listagem paginada do histórico de execuções de sincronização.
"""

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select, delete
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import require_admin
from app.core.database import get_db_session
from app.jobs.scheduler import get_scheduler_info
from app.models.connection import ConnectionSyncRun, FinancialConnection, SyncStatus
from app.models.finance import Account, Card, Category, Transaction
from app.models.investment import Bill, Investment, InvestmentTransaction, WealthSnapshot, WealthSnapshotItem
from app.models.planning import (
    CategoryColor,
    Goal,
    GoalContribution,
    InsightState,
    RecurringRule,
    UserPreference,
)
from app.models.user import AccountPermission, AuditLog, FeaturePermission, User
from app.models.webhook import WebhookEvent
from app.schemas.connection import ConnectionSyncRunResponse

router = APIRouter(prefix="/admin", tags=["admin"])


@router.post("/reset-data")
async def reset_financial_data(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Limpa e zera todos os dados financeiros (transações, contas, conexões, faturas, investimentos),
    preservando os usuários e credenciais de acesso do sistema (ADMIN).
    """
    # Ordem de remoção respeita dependências de chave estrangeira (filhos antes dos pais)
    models_to_clear = [
        WealthSnapshotItem,
        WealthSnapshot,
        InvestmentTransaction,
        Investment,
        Bill,
        Transaction,
        Card,
        AccountPermission,
        FeaturePermission,
        Account,
        ConnectionSyncRun,
        FinancialConnection,
        GoalContribution,
        Goal,
        RecurringRule,
        UserPreference,
        CategoryColor,
        InsightState,
        WebhookEvent,
        Category,
    ]
    for model in models_to_clear:
        await db.execute(delete(model))

    # Registra ação destrutiva na trilha de auditoria (usuários permanecem intactos)
    audit = AuditLog(
        actor_user_id=admin.id,
        action="RESET_FINANCIAL_DATA",
        entity_type="SYSTEM",
        metadata_safe={"requested_by": admin.email},
    )
    db.add(audit)
    await db.commit()

    return {
        "status": "ok",
        "message": "Todos os dados financeiros foram limpos com sucesso. O sistema está completamente zerado.",
    }


@router.get("/system-status")
async def get_system_status(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Retorna o diagnóstico de saúde do sistema, agendador de tarefas e conexões (ADMIN).
    Calcula o indicador 'is_stale' (defasagem > 12h) para cada instituição (DDI §18 / DTI §9.9).
    """
    now = datetime.now(timezone.utc)
    stale_threshold = now - timedelta(hours=12)

    # 1. Consulta conexões ativas
    conn_stmt = (
        select(FinancialConnection)
        .where(FinancialConnection.deleted_at.is_(None))
        .order_by(FinancialConnection.created_at.desc())
    )
    conn_res = await db.execute(conn_stmt)
    connections = list(conn_res.scalars().all())

    connections_status = []
    for c in connections:
        last_success = c.last_successful_sync_at
        # Normaliza datetimes naive (ex.: SQLite) para UTC antes da comparação
        if last_success is not None and last_success.tzinfo is None:
            last_success = last_success.replace(tzinfo=timezone.utc)
        is_stale = last_success is None or last_success < stale_threshold
        connections_status.append({
            "id": c.id,
            "institution_name": c.institution_name,
            "status": c.status,
            "status_detail": c.status_detail,
            "last_sync_at": c.last_sync_at,
            "last_successful_sync_at": c.last_successful_sync_at,
            "is_stale": is_stale,
        })

    # 2. Contagem de falhas nas últimas 24h
    failed_24h_stmt = select(func.count(ConnectionSyncRun.id)).where(
        ConnectionSyncRun.status == SyncStatus.FAILED,
        ConnectionSyncRun.started_at >= (now - timedelta(hours=24)),
    )
    failed_res = await db.execute(failed_24h_stmt)
    failed_runs_24h = failed_res.scalar() or 0

    return {
        "status": "operational",
        "admin_user": admin.email,
        "scheduler": get_scheduler_info(),
        "total_connections": len(connections),
        "failed_runs_last_24h": failed_runs_24h,
        "connections": connections_status,
    }


@router.get("/sync-runs")
async def list_sync_runs(
    connection_id: Optional[uuid.UUID] = None,
    run_status: Optional[SyncStatus] = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db_session),
):
    """Lista o histórico de sincronizações das instituições financeiras com filtros e paginação."""
    # Monta filtros opcionais dinamicamente para contagem total e consulta paginada
    base_filter = []
    if connection_id:
        base_filter.append(ConnectionSyncRun.connection_id == connection_id)
    if run_status:
        base_filter.append(ConnectionSyncRun.status == run_status)

    count_stmt = select(func.count(ConnectionSyncRun.id)).where(*base_filter)
    count_res = await db.execute(count_stmt)
    total = count_res.scalar() or 0

    offset = (page - 1) * page_size
    stmt = (
        select(ConnectionSyncRun)
        .where(*base_filter)
        .order_by(ConnectionSyncRun.started_at.desc())
        .offset(offset)
        .limit(page_size)
    )
    result = await db.execute(stmt)
    runs = list(result.scalars().all())

    return {
        "results": [ConnectionSyncRunResponse.model_validate(r) for r in runs],
        "total": total,
        "page": page,
        "page_size": page_size,
    }


from pydantic import BaseModel
from app.models.base import FinancialContext, UserRole


class AccountPermissionUpsert(BaseModel):
    """Payload de atualização explícita da permissão de um usuário sobre uma conta."""

    user_id: uuid.UUID
    account_id: uuid.UUID
    can_view: bool
    can_categorize: bool


@router.get("/permissions")
async def get_permissions_matrix(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Retorna a matriz real de permissões (usuários ativos × contas ativas não ocultas),
    exibindo tanto overrides gravados em `account_permissions` quanto o acesso efetivo.
    """
    users = (await db.execute(select(User).where(User.is_active.is_(True)).order_by(User.role.asc(), User.name.asc()))).scalars().all()
    accounts = (
        await db.execute(
            select(Account)
            .where(Account.is_active.is_(True), Account.is_hidden.is_(False))
            .order_by(Account.owner_context.asc(), Account.name.asc())
        )
    ).scalars().all()
    perms = (await db.execute(select(AccountPermission))).scalars().all()
    perm_map = {(p.user_id, p.account_id): p for p in perms}

    matrix_users = []
    for u in users:
        role_val = u.role.value if hasattr(u.role, "value") else str(u.role)
        user_accounts = []
        for acc in accounts:
            acc_ctx = acc.owner_context.value if hasattr(acc.owner_context, "value") else str(acc.owner_context)
            p = perm_map.get((u.id, acc.id))
            if u.role == UserRole.ADMIN:
                can_view, can_cat, is_override = True, True, False
            elif p is not None:
                can_view, can_cat, is_override = bool(p.can_view), bool(p.can_categorize), True
            else:
                # Regra padrão para MEMBER: HOUSEHOLD é visível/categorizável; demais contextos são bloqueados
                is_hh = acc_ctx.upper() == FinancialContext.HOUSEHOLD.value
                can_view, can_cat, is_override = is_hh, is_hh, False
            user_accounts.append({
                "account_id": str(acc.id),
                "account_name": acc.name,
                "owner_context": acc_ctx,
                "can_view": can_view,
                "can_categorize": can_cat,
                "is_override": is_override,
            })
        matrix_users.append({
            "user_id": str(u.id),
            "name": u.name,
            "email": u.email,
            "role": role_val,
            "accounts": user_accounts,
        })

    return {
        "users": matrix_users,
        "accounts": [
            {
                "id": str(a.id),
                "name": a.name,
                "owner_context": a.owner_context.value if hasattr(a.owner_context, "value") else str(a.owner_context),
            }
            for a in accounts
        ],
    }


@router.put("/permissions", status_code=status.HTTP_200_OK)
async def upsert_account_permission(
    payload: AccountPermissionUpsert,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db_session),
):
    """Cria ou atualiza permissão explícita `account_permissions` e registra em `audit_logs`."""
    stmt = select(AccountPermission).where(
        AccountPermission.user_id == payload.user_id,
        AccountPermission.account_id == payload.account_id,
    )
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing:
        existing.can_view = payload.can_view
        existing.can_categorize = payload.can_categorize
    else:
        db.add(
            AccountPermission(
                id=uuid.uuid4(),
                user_id=payload.user_id,
                account_id=payload.account_id,
                can_view=payload.can_view,
                can_categorize=payload.can_categorize,
            )
        )

    db.add(
        AuditLog(
            actor_user_id=admin.id,
            action="PERMISSION_UPDATED",
            entity_type="ACCOUNT_PERMISSION",
            entity_id=f"{payload.user_id}:{payload.account_id}",
            metadata_safe={
                "user_id": str(payload.user_id),
                "account_id": str(payload.account_id),
                "can_view": payload.can_view,
                "can_categorize": payload.can_categorize,
            },
        )
    )
    await db.commit()
    return {
        "user_id": str(payload.user_id),
        "account_id": str(payload.account_id),
        "can_view": payload.can_view,
        "can_categorize": payload.can_categorize,
    }
