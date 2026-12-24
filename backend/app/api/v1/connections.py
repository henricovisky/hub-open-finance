"""
Rotas de gerenciamento de conexões Open Finance via Pluggy (`/api/v1/connections`).

Restritas ao perfil ADMIN: geração de Connect Tokens (criação/reconexão),
conclusão validada de vínculo por `item_id`, disparo manual de sincronização
(inclusive atalho dedicado para Nubank), consulta de detalhes e desconexão.
"""

import uuid
from typing import List
from fastapi import APIRouter, Depends, Query, status, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.api.deps import require_admin
from app.core.database import get_db_session
from app.core.pluggy import get_pluggy_client
from app.integrations.pluggy import PluggyClient
from app.integrations.pluggy.exceptions import PluggyError
from app.models.connection import FinancialConnection, SyncTrigger
from app.models.user import User
from app.schemas.connection import (
    ConnectCompleteRequest,
    ConnectionDetailResponse,
    ConnectionResponse,
    ConnectionSyncRunResponse,
    ConnectTokenResponse,
    ConnectionUpdate,
)
from app.services.connection_service import ConnectionService
from app.services.sync_service import SyncService

router = APIRouter(prefix="/connections", tags=["connections"])


@router.get("", response_model=List[ConnectionResponse])
async def list_connections(
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db_session),
):
    """Lista todas as conexões financeiras ativas (Acesso restrito ao Administrador)."""
    connections = await ConnectionService.list_connections(db)
    return connections


@router.post("/connect-token", response_model=ConnectTokenResponse)
async def create_connect_token(
    admin: User = Depends(require_admin),
    client: PluggyClient = Depends(get_pluggy_client),
):
    """
    Gera um Connect Token temporário (30 min) para abrir o Pluggy Connect Widget.
    Apenas o Administrador pode conectar novas contas.
    """
    token = await ConnectionService.create_connect_token(
        user=admin,
        client=client,
    )
    return ConnectTokenResponse(connect_token=token)


@router.post("/complete", response_model=ConnectionResponse, status_code=status.HTTP_201_CREATED)
async def complete_connection(
    payload: ConnectCompleteRequest,
    admin: User = Depends(require_admin),
    client: PluggyClient = Depends(get_pluggy_client),
    db: AsyncSession = Depends(get_db_session),
):
    """
    Recebe o itemId retornado pelo callback do widget e valida diretamente na Pluggy
    antes de persistir a conexão no banco local e disparar a sincronização imediata.
    """
    item_id = payload.resolved_item_id
    connection = await ConnectionService.complete_connection(
        db=db,
        user=admin,
        client=client,
        item_id=item_id,
    )

    return connection


@router.post("/sync-nubank", response_model=ConnectionSyncRunResponse)
async def sync_nubank(
    admin: User = Depends(require_admin),
    client: PluggyClient = Depends(get_pluggy_client),
    db: AsyncSession = Depends(get_db_session),
):
    """Sincroniza imediatamente o Item Nubank configurado.
    
    Prioriza o pluggy_item_id da conexão existente no banco.
    Se o item não existir mais na Pluggy (404), retorna erro claro pedindo reconexão.
    """
    from app.core.config import settings
    from app.models.connection import ConnectionStatus, FinancialConnection
    from app.integrations.pluggy.exceptions import PluggyError

    # 1. Tenta encontrar conexão Nubank existente no banco
    default_item_id = "9bbc4ce2-443c-4c34-bb87-bcc5826d6b20"
    configured_item_id = settings.PLUGGY_ITEM_NUBANK or default_item_id

    conn_stmt = select(FinancialConnection).where(
        FinancialConnection.pluggy_item_id.in_([configured_item_id, default_item_id]),
        FinancialConnection.deleted_at.is_(None),
    )
    conn = (await db.execute(conn_stmt)).scalar_one_or_none()

    # 2. Se não existe conexão no banco, tenta criar a partir do item configurado
    if not conn:
        item_id_to_use = configured_item_id
        try:
            pluggy_item = await client.items.get(item_id_to_use)
        except PluggyError as e:
            if getattr(e, 'status_code', None) == 404:
                # Item não existe mais na Pluggy - pede reconexão
                raise HTTPException(
                    status_code=status.HTTP_404_NOT_FOUND,
                    detail=f"Item Nubank ({item_id_to_use}) não encontrado na Pluggy. "
                           f"Verifique se a conexão ainda existe ou reconecte via /connections/connect-token."
                )
            raise
        
        inst_name = pluggy_item.connector.name if pluggy_item.connector else "Nu Pagamentos S.A."
        connector_id = pluggy_item.connector.id if pluggy_item.connector else None
        conn = FinancialConnection(
            owner_user_id=admin.id,
            pluggy_item_id=pluggy_item.id,
            connector_id=connector_id,
            institution_name=inst_name,
            status=ConnectionStatus.CONNECTED,
            raw_status=pluggy_item.status,
        )
        db.add(conn)
        await db.commit()
        await db.refresh(conn)

    # 3. Sincroniza a conexão encontrada/criada
    sync_run = await SyncService.sync_connection(
        db=db,
        connection_id=conn.id,
        client=client,
        trigger=SyncTrigger.MANUAL,
    )
    return sync_run


@router.post("/{connection_id}/sync", response_model=ConnectionSyncRunResponse)
async def sync_connection_manually(
    connection_id: uuid.UUID,
    admin: User = Depends(require_admin),
    client: PluggyClient = Depends(get_pluggy_client),
    db: AsyncSession = Depends(get_db_session),
):
    """Dispara a sincronização completa de contas e transações de uma conexão (ADMIN)."""
    sync_run = await SyncService.sync_connection(
        db=db,
        connection_id=connection_id,
        client=client,
        trigger=SyncTrigger.MANUAL,
    )
    return sync_run


@router.post("/{connection_id}/reconnect-token", response_model=ConnectTokenResponse)
async def create_reconnect_token(
    connection_id: uuid.UUID,
    admin: User = Depends(require_admin),
    client: PluggyClient = Depends(get_pluggy_client),
    db: AsyncSession = Depends(get_db_session),
):
    """Gera um Connect Token específico para atualizar ou reconectar uma conexão existente."""
    token = await ConnectionService.create_reconnect_token(
        db=db,
        user=admin,
        client=client,
        connection_id=connection_id,
    )
    return ConnectTokenResponse(connect_token=token)


@router.get("/{connection_id}", response_model=ConnectionDetailResponse)
async def get_connection_detail(
    connection_id: uuid.UUID,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db_session),
):
    """Consulta detalhes e histórico de sincronização de uma conexão."""
    connection = await ConnectionService.get_connection_detail(db, connection_id)
    return connection


@router.patch("/{connection_id}", response_model=ConnectionResponse)
async def update_connection(
    connection_id: uuid.UUID,
    payload: ConnectionUpdate,
    admin: User = Depends(require_admin),
    db: AsyncSession = Depends(get_db_session),
):
    """Atualiza metadados da conexão (contexto padrão e nome de exibição). Restrito ao ADMIN."""
    stmt = select(FinancialConnection).where(
        FinancialConnection.id == connection_id,
        FinancialConnection.deleted_at.is_(None),
    )
    result = await db.execute(stmt)
    connection = result.scalar_one_or_none()

    if not connection:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conexão não encontrada.",
        )

    if payload.institution_context is not None:
        connection.institution_context = payload.institution_context

    if payload.display_name is not None:
        connection.display_name = payload.display_name

    await db.commit()
    await db.refresh(connection)
    return connection


@router.delete("/{connection_id}", status_code=status.HTTP_200_OK)
async def delete_connection(
    connection_id: uuid.UUID,
    confirm: bool = Query(default=False, description="Confirma a remoção da instituição e dos dados vinculados"),
    admin: User = Depends(require_admin),
    client: PluggyClient = Depends(get_pluggy_client),
    db: AsyncSession = Depends(get_db_session),
):
    """Desconecta a instituição na Pluggy e marca como removida no banco."""
    # Exige confirmação explícita na query string para evitar exclusões acidentais
    if not confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Confirmação obrigatória: a remoção desvincula a instituição e pode afetar contas e lançamentos vinculados.",
        )
    await ConnectionService.delete_connection(
        db=db,
        user=admin,
        client=client,
        connection_id=connection_id,
    )
    return {"message": "Conexão removida com sucesso."}
