"""
Utilitários criptográficos para senhas, JWTs de acesso e refresh tokens.

Centraliza o hashing Argon2id de senhas de usuários, emissão/validação de tokens JWT
assinados com `APP_SECRET_KEY` e geração/hashing SHA-256 de refresh tokens opacos.
"""

import hashlib
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Optional
import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from app.core.config import settings

# Parâmetros Argon2id equilibrados para resistência contra força bruta mantendo
# consumo de memória previsível (64 MB por verificação) na VPS.
ph = PasswordHasher(
    time_cost=3,
    memory_cost=65536,  # 64 MB
    parallelism=2,
    hash_len=32,
    salt_len=16,
)


def hash_password(password: str) -> str:
    """
    Gera hash seguro com Argon2id para armazenamento de senha em banco.

    Entradas:
        password: Senha em texto plano fornecida pelo usuário.

    Retorno:
        String codificada no formato padrão PHC contendo algoritmo, salt e hash.
    """
    return ph.hash(password)


def verify_password(password: str, hashed_password: str) -> bool:
    """
    Verifica senha em texto plano contra um hash Argon2id persistido.

    Entradas:
        password: Senha informada na tentativa de autenticação.
        hashed_password: Hash Argon2id armazenado no registro do usuário.

    Retorno:
        `True` se a senha corresponder ao hash; `False` caso contrário.
    """
    try:
        return ph.verify(hashed_password, password)
    except VerifyMismatchError:
        return False


def create_access_token(
    subject: str,
    claims: Optional[Dict[str, Any]] = None,
    expires_delta: Optional[timedelta] = None,
) -> str:
    """
    Cria JWT de curta duração (15 min por padrão) para autorização rápida.

    Entradas:
        subject: Identificador principal do sujeito (`sub`, geralmente UUID do usuário).
        claims: Claims adicionais (ex.: `role`) incorporadas ao payload.
        expires_delta: Tempo customizado de expiração; se omitido, usa `ACCESS_TOKEN_EXPIRE_MINUTES`.

    Retorno:
        Token JWT assinado como string.
    """
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))

    to_encode = {
        "sub": str(subject),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
        "type": "access",
    }
    if claims:
        to_encode.update(claims)

    return jwt.encode(to_encode, settings.APP_SECRET_KEY, algorithm=settings.ALGORITHM)


def decode_access_token(token: str) -> Dict[str, Any]:
    """
    Decodifica e valida assinatura e expiração do JWT de acesso.

    Entradas:
        token: Token JWT recebido no cabeçalho `Authorization: Bearer`.

    Retorno:
        Dicionário com as claims decodificadas.

    Efeitos colaterais / Exceções:
        Lança exceções de `PyJWT` (como `ExpiredSignatureError` ou `InvalidTokenError`)
        quando o token for inválido ou expirado.
    """
    return jwt.decode(token, settings.APP_SECRET_KEY, algorithms=[settings.ALGORITHM])


def generate_refresh_token() -> str:
    """
    Gera um refresh token criptograficamente seguro com 256 bits de entropia.

    Retorno:
        String URL-safe opaca para entrega ao cliente no login/refresh.
    """
    return secrets.token_urlsafe(32)


def hash_refresh_token(token: str) -> str:
    """
    Gera hash SHA-256 do refresh token para armazenamento e busca indexada no banco.

    Entradas:
        token: Refresh token opaco em texto plano.

    Retorno:
        Resumo hexadecimal de 64 caracteres armazenado na tabela `user_sessions`,
        garantindo que o token puro nunca fique persistido no banco.
    """
    return hashlib.sha256(token.encode("utf-8")).hexdigest()
