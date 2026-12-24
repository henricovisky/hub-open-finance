"""
Dependências de autenticação, autorização (RBAC) e acesso programático da API.

Fornece os resolvedores do FastAPI para validar tokens JWT (via cabeçalho Bearer
ou cookie HttpOnly), exigir perfis ADMIN/MEMBER e autenticar integrações via
cabeçalho `X-Hermes-Token` em tempo constante.
"""

import secrets
import uuid
from typing import Optional
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
import jwt
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.config import settings
from app.core.database import get_db_session
from app.core.security import decode_access_token
from app.models.base import UserRole
from app.models.user import User

bearer_scheme = HTTPBearer(auto_error=False)


async def get_current_user(
    request: Request,
    auth: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db_session),
) -> User:
    """
    Extrai e valida o token JWT do cabeçalho Authorization ou cookie de sessão.
    Retorna o modelo do usuário autenticado no banco.
    """
    # Aceita autenticação via Bearer header (clientes API) ou cookie HttpOnly (navegador)
    token: Optional[str] = None
    if auth and auth.credentials:
        token = auth.credentials
    elif "access_token" in request.cookies:
        token = request.cookies["access_token"]

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Autenticação necessária.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # Valida assinatura, expiração e presença da claim 'sub' (UUID do usuário)
    try:
        payload = decode_access_token(token)
        user_id_str: str = payload.get("sub")
        if not user_id_str:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Token com formato inválido (sem sub).",
            )
        user_id = uuid.UUID(user_id_str)
    except (jwt.PyJWTError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=f"Token inválido ou expirado: {str(exc)}",
            headers={"WWW-Authenticate": "Bearer"},
        )

    stmt = select(User).where(User.id == user_id)
    result = await db.execute(stmt)
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Usuário associado ao token não encontrado.",
        )

    # Bloqueia contas desativadas mesmo que o JWT ainda esteja dentro da validade
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Conta de usuário inativa.",
        )

    return user


async def require_user(current_user: User = Depends(get_current_user)) -> User:
    """Exige usuário autenticado e ativo."""
    return current_user


async def require_admin(current_user: User = Depends(get_current_user)) -> User:
    """Exige perfil Administrador. Retorna 403 Forbidden se for Membro."""
    if current_user.role != UserRole.ADMIN:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Acesso restrito ao perfil Administrador.",
        )
    return current_user


async def require_user_or_hermes_token(
    request: Request,
    auth: Optional[HTTPAuthorizationCredentials] = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db_session),
) -> User:
    """
    Permite acesso via JWT normal OU via cabeçalho X-Hermes-Token (comparação em tempo constante)
    quando HERMES_API_TOKEN está configurado no ambiente — ideal para crons e skills do Hermes.
    """
    hermes_header = request.headers.get("X-Hermes-Token")
    if hermes_header and settings.HERMES_API_TOKEN:
        # Comparação em tempo constante para mitigar ataques de temporização (timing attacks)
        if secrets.compare_digest(hermes_header.strip(), settings.HERMES_API_TOKEN.strip()):
            # Mapeia o token de serviço para o primeiro administrador ativo do sistema
            stmt = select(User).where(User.role == UserRole.ADMIN, User.is_active == True).limit(1)
            admin_user = (await db.execute(stmt)).scalars().first()
            if admin_user:
                return admin_user
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="X-Hermes-Token inválido.",
        )

    # Fallback para fluxo padrão com JWT/cookie caso X-Hermes-Token não tenha sido enviado
    return await get_current_user(request=request, auth=auth, db=db)
