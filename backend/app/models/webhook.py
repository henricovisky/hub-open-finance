"""
Modelo ORM para fila persistente e idempotência de webhooks recebidos da Pluggy.

Garante rastreabilidade, controle de tentativas e deduplicação via `event_id` único.
"""

import enum
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional
from sqlalchemy import DateTime, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column
from sqlalchemy.types import JSON
from app.models.base import Base


class WebhookEventStatus(str, enum.Enum):
    """Estados de processamento de um evento de webhook persistido."""
    PENDING = "PENDING"
    PROCESSED = "PROCESSED"
    FAILED = "FAILED"
    IGNORED = "IGNORED"


class WebhookEvent(Base):
    """
    Fila persistida de eventos recebidos via webhook da Pluggy.

    Índices e colunas:
        - `event_id`: Único e indexado para garantir idempotência no recebimento.
        - `item_id`, `event_type` e `status`: Indexados para reprocessamento e auditoria.
        - `payload_minimal`: Armazena apenas metadados necessários sem dados sensíveis.
    """
    __tablename__ = "webhook_events"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )
    event_id: Mapped[str] = mapped_column(String(100), unique=True, index=True, nullable=False)
    event_type: Mapped[str] = mapped_column(String(100), index=True, nullable=False)
    item_id: Mapped[Optional[str]] = mapped_column(String(100), index=True, nullable=True)
    payload_minimal: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSON().with_variant(JSONB, "postgresql"),
        nullable=True,
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    processed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[WebhookEventStatus] = mapped_column(
        String(50),
        default=WebhookEventStatus.PENDING,
        nullable=False,
        index=True,
    )
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    last_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
