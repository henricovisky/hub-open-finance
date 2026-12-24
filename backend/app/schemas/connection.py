"""
Schemas Pydantic para o fluxo Pluggy Connect e visualização de conexões Open Finance.
"""

import uuid
from datetime import datetime
from typing import List, Optional
from pydantic import BaseModel, ConfigDict, Field
from app.models.base import FinancialContext
from app.models.connection import ConnectionStatus, SyncStatus, SyncTrigger


class ConnectTokenResponse(BaseModel):
    """Token temporário retornado pela Pluggy para abertura do widget Pluggy Connect."""

    connect_token: str
    expires_in_seconds: int = 1800


class ConnectCompleteRequest(BaseModel):
    """
    Payload recebido após conclusão do widget Pluggy Connect ou importação manual.

    Aceita múltiplas grafias (`item_id`, `pluggy_item_id`, `itemId`) porque diferentes
    versões do widget/clientes enviam nomes distintos; `extra="ignore"` descarta metadados extras.
    """

    model_config = ConfigDict(extra="ignore")
    item_id: Optional[str] = None
    pluggy_item_id: Optional[str] = None
    itemId: Optional[str] = None

    @property
    def resolved_item_id(self) -> str:
        """
        Resolve o identificador do item Pluggy a partir de qualquer um dos aliases aceitos.

        Retorno:
            String normalizada (sem espaços nas extremidades) do `item_id`.

        Exceções:
            `ValueError` caso nenhum dos três campos esteja preenchido.
        """
        val = self.item_id or self.pluggy_item_id or self.itemId
        if not val:
            raise ValueError("item_id é obrigatório.")
        return val.strip()


class ConnectionSyncRunResponse(BaseModel):
    """Representação serializada de uma execução individual de sincronização."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    trigger: SyncTrigger
    status: SyncStatus
    started_at: datetime
    finished_at: Optional[datetime] = None
    records_read: int
    records_inserted: int
    records_updated: int
    error_code: Optional[str] = None
    error_message_safe: Optional[str] = None


class ConnectionResponse(BaseModel):
    """Resumo público de uma instituição financeira conectada (sem credenciais)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    provider: str
    pluggy_item_id: str
    institution_name: str
    connector_id: int
    status: ConnectionStatus
    status_detail: Optional[str] = None
    raw_status: Optional[str] = None
    last_sync_at: Optional[datetime] = None
    last_successful_sync_at: Optional[datetime] = None
    consent_expires_at: Optional[datetime] = None
    created_at: datetime
    institution_context: Optional[FinancialContext] = None
    display_name: Optional[str] = None


class ConnectionUpdate(BaseModel):
    """Payload de atualização parcial de metadados de uma conexão financeira."""

    institution_context: Optional[FinancialContext] = None
    display_name: Optional[str] = None


class ConnectionDetailResponse(ConnectionResponse):
    """Detalhamento de uma conexão incluindo o histórico de execuções de sync."""

    sync_runs: List[ConnectionSyncRunResponse] = Field(default_factory=list)
