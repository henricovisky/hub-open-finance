"""
Schemas Pydantic para leitura e criação administrativa de usuários.
"""

import uuid
from datetime import datetime
from typing import Optional
from pydantic import BaseModel, ConfigDict, EmailStr
from app.models.base import UserRole


class UserResponse(BaseModel):
    """Dados públicos do usuário autenticado ou listado no painel administrativo (sem `password_hash`)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    email: EmailStr
    role: UserRole
    is_active: bool
    last_login_at: Optional[datetime] = None


class UserCreate(BaseModel):
    """Payload para criação de usuário com `extra="forbid"` prevenindo campos não autorizados."""

    model_config = ConfigDict(extra="forbid")

    name: str
    email: EmailStr
    password: str
    role: UserRole = UserRole.MEMBER
