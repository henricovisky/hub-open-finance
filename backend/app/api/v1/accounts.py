"""
Rotas de consulta e configuração de contas financeiras (`/api/v1/accounts`).

Gerencia listagem com isolamento RBAC (ADMIN vs MEMBER), consulta individual
sem vazamento de existência de contas não autorizadas e atualização de contexto
ou visibilidade (`is_hidden`, `is_active`).
"""

import uuid
from typing import List, Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from app.api.deps import require_admin, require_user, require_user_or_hermes_token
from app.core.database import get_db_session
from app.models.base import FinancialContext, UserRole
from app.models.connection import FinancialConnection
from app.models.finance import Account, AccountType
from app.models.user import AccountPermission, User
from app.schemas.finance import AccountResponse, AccountUpdate

router = APIRouter(prefix="/accounts", tags=["accounts"])


async def get_authorized_account_ids(db: AsyncSession, user: User) -> Optional[List[uuid.UUID]]:
    """
    Retorna os IDs de contas visíveis para o usuário (ou `None` para ADMIN com acesso total).

    Regra para MEMBER:
        - Contas ativas e não ocultas do contexto `HOUSEHOLD` são visíveis por padrão,
          salvo quando houver revogação explícita (`AccountPermission.can_view == False`).
        - Contas de outros contextos ficam visíveis apenas quando concedidas explicitamente
          (`AccountPermission.can_view == True`).
    """
    if user.role == UserRole.ADMIN:
        return None  # Acesso total

    # Busca permissões explícitas (concessões e revogações) do membro
    perm_stmt = select(AccountPermission.account_id, AccountPermission.can_view).where(
        AccountPermission.user_id == user.id
    )
    perms = (await db.execute(perm_stmt)).all()
    explicit_allow = {acc_id for acc_id, can_view in perms if can_view}
    explicit_deny = {acc_id for acc_id, can_view in perms if not can_view}

    # Contas HOUSEHOLD ativas e visíveis entram por padrão para membros da família
    hh_stmt = select(Account.id).where(
        Account.owner_context == FinancialContext.HOUSEHOLD,
        Account.is_active.is_(True),
        Account.is_hidden.is_(False),
    )
    household_ids = set((await db.execute(hh_stmt)).scalars().all())

    return list((household_ids - explicit_deny) | explicit_allow)


async def get_categorizable_account_ids(db: AsyncSession, user: User) -> Optional[List[uuid.UUID]]:
    """
    Retorna os IDs de contas nas quais o usuário pode categorizar transações
    (ou `None` para ADMIN com acesso total).

    Regra para MEMBER:
        - Contas `HOUSEHOLD` permitem categorização por padrão, salvo quando houver
          registro explícito com `AccountPermission.can_categorize == False`.
        - Contas de outros contextos exigem concessão explícita (`can_categorize == True`).
    """
    if user.role == UserRole.ADMIN:
        return None

    perm_stmt = select(AccountPermission.account_id, AccountPermission.can_categorize).where(
        AccountPermission.user_id == user.id
    )
    perms = (await db.execute(perm_stmt)).all()
    explicit_allow = {acc_id for acc_id, can_cat in perms if can_cat}
    explicit_deny = {acc_id for acc_id, can_cat in perms if not can_cat}

    hh_stmt = select(Account.id).where(
        Account.owner_context == FinancialContext.HOUSEHOLD,
        Account.is_active.is_(True),
        Account.is_hidden.is_(False),
    )
    household_ids = set((await db.execute(hh_stmt)).scalars().all())

    return list((household_ids - explicit_deny) | explicit_allow)


@router.get("", response_model=List[AccountResponse])
async def list_accounts(
    context: Optional[FinancialContext] = None,
    account_type: Optional[AccountType] = None,
    include_inactive: bool = False,
    include_hidden: bool = False,
    current_user: User = Depends(require_user_or_hermes_token),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Lista contas bancárias e cartões com isolamento rigoroso por perfil:
    - ADMIN: Acesso a todas as contas.
    - MEMBER: Acesso restrito exclusivamente às contas autorizadas na matriz de visibilidade.
    Por padrão exclui contas ocultas (is_hidden == False), a menos que include_hidden=True.
    """
    # Contas de conexões removidas não aparecem, mesmo que ainda estejam ativas no banco
    stmt = (
        select(Account)
        .options(selectinload(Account.card))
        .outerjoin(FinancialConnection, Account.connection_id == FinancialConnection.id)
        .where(or_(FinancialConnection.id.is_(None), FinancialConnection.deleted_at.is_(None)))
    )

    # Filtra contas inativas e ocultas por padrão para preservar a limpeza da UI
    if not include_inactive:
        stmt = stmt.where(Account.is_active.is_(True))

    if not include_hidden:
        stmt = stmt.where(Account.is_hidden.is_(False))

    # Contexto CONSOLIDATED/ALL não restringe owner_context
    if context and context != FinancialContext.CONSOLIDATED:
        stmt = stmt.where(Account.owner_context == context)

    if account_type:
        stmt = stmt.where(Account.type == account_type)

    # Aplica matriz de permissões por conta quando o usuário não é ADMIN
    authorized_ids = await get_authorized_account_ids(db, current_user)
    if authorized_ids is not None:
        if not authorized_ids:
            return []  # Negado por padrão se não tiver nenhuma conta liberada
        stmt = stmt.where(Account.id.in_(authorized_ids))

    stmt = stmt.order_by(Account.name.asc())
    result = await db.execute(stmt)
    return list(result.scalars().all())


@router.get("/{account_id}", response_model=AccountResponse)
async def get_account(
    account_id: uuid.UUID,
    current_user: User = Depends(require_user),
    db: AsyncSession = Depends(get_db_session),
):
    """Consulta detalhes de uma conta específica respeitando o isolamento RBAC."""
    authorized_ids = await get_authorized_account_ids(db, current_user)
    if authorized_ids is not None and account_id not in authorized_ids:
        # Não vaza a existência da conta alheia
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conta não encontrada.",
        )

    stmt = select(Account).where(Account.id == account_id).options(selectinload(Account.card))
    result = await db.execute(stmt)
    account = result.scalar_one_or_none()

    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conta não encontrada.",
        )

    return account


@router.patch("/{account_id}", response_model=AccountResponse)
async def update_account(
    account_id: uuid.UUID,
    payload: AccountUpdate,
    current_user: User = Depends(require_user_or_hermes_token),
    db: AsyncSession = Depends(get_db_session),
):
    """Atualiza metadados e contexto da conta (Casa vs Pessoal). Restrito ao ADMIN."""
    # Validação explícita porque a dependência aceita X-Hermes-Token além de JWT
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso restrito ao perfil Administrador.",
        )
    stmt = select(Account).where(Account.id == account_id).options(selectinload(Account.card))
    result = await db.execute(stmt)
    account = result.scalar_one_or_none()

    if not account:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conta não encontrada.",
        )

    if payload.name is not None:
        account.name = payload.name
    if payload.owner_context is not None:
        account.owner_context = payload.owner_context
        # Propaga a nova tag de contexto para todos os lançamentos existentes da conta
        from sqlalchemy import update
        from app.models.finance import Transaction
        await db.execute(
            update(Transaction)
            .where(Transaction.account_id == account.id)
            .values(context=payload.owner_context)
        )
    if payload.is_active is not None:
        account.is_active = payload.is_active
    if payload.is_hidden is not None:
        account.is_hidden = payload.is_hidden

    # Recarrega com relacionamento `card` populado para serialização completa da resposta
    await db.commit()
    stmt_reload = select(Account).where(Account.id == account.id).options(selectinload(Account.card))
    account = (await db.execute(stmt_reload)).scalar_one()
    return account
