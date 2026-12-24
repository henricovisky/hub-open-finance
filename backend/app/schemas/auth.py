"""
Schemas Pydantic para autenticação, renovação de sessão e resposta de tokens JWT.
"""

from typing import Optional
from pydantic import BaseModel, ConfigDict, EmailStr, Field
from app.schemas.user import UserResponse


class LoginRequest(BaseModel):
    """
    Payload de login por e-mail e senha.

    Validações:
        - `extra="forbid"` rejeita campos inesperados.
        - `password` exige no mínimo 8 caracteres antes da verificação Argon2id.
    """

    model_config = ConfigDict(extra="forbid")
    email: EmailStr
    password: str = Field(min_length=8)
    device_label: Optional[str] = Field(default=None, max_length=255)


class RefreshRequest(BaseModel):
    """Payload para rotação de refresh token opaco."""

    model_config = ConfigDict(extra="forbid")
    refresh_token: str


class TokenResponse(BaseModel):
    """Par de tokens emitido no login ou refresh, acompanhado dos dados básicos do usuário."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in_seconds: int
    user: Optional[UserResponse] = None
