"""
Schema Pydantic para recepção tolerante de webhooks emitidos pela Pluggy.
"""

from datetime import datetime
from typing import Any, Dict, Optional
from pydantic import BaseModel, ConfigDict, Field


class WebhookPayload(BaseModel):
    """
    Representação mínima do payload de webhook da Pluggy.

    Usa `extra="ignore"` para manter compatibilidade caso a Pluggy adicione novos campos
    no corpo do evento sem quebrar a ingestão na fila `webhook_events`.
    """

    model_config = ConfigDict(extra="ignore")

    id: Optional[str] = Field(default=None, alias="id")
    event: str = Field(alias="event")
    item_id: Optional[str] = Field(default=None, alias="itemId")
    data: Optional[Dict[str, Any]] = Field(default_factory=dict)
