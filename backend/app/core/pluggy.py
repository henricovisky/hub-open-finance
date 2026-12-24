"""
Provedor centralizado e injeção de dependência para o cliente da API Pluggy.

Mantém um cache em memória do `PluggyAuthManager` para reutilizar `apiKey` válida entre
requisições e jobs agendados, invalidando automaticamente caso `PLUGGY_CLIENT_ID` mude.
"""

from typing import AsyncGenerator
from app.core.config import settings
from app.integrations.pluggy import PluggyAuthManager, PluggyClient

# Cache em módulo para reaproveitar o token de autenticação da Pluggy enquanto não expira
_cached_auth_manager = None


def get_pluggy_auth_manager() -> PluggyAuthManager:
    """
    Retorna a instância compartilhada de `PluggyAuthManager`.

    Retorno:
        Instância reutilizada (ou recriada caso `PLUGGY_CLIENT_ID` tenha sido alterado)
        do gerenciador de autenticação da Pluggy.

    Invariante:
        Usa credenciais fallback dummy quando variáveis não estão configuradas, evitando
        falha no boot em ambientes locais ou de teste sem acesso à Pluggy.
    """
    global _cached_auth_manager
    client_id = settings.PLUGGY_CLIENT_ID or "dummy_client_id"
    client_secret = settings.PLUGGY_CLIENT_SECRET or "dummy_client_secret"

    if _cached_auth_manager is None or _cached_auth_manager.client_id != client_id:
        _cached_auth_manager = PluggyAuthManager(
            client_id=client_id,
            client_secret=client_secret,
            base_url=settings.PLUGGY_BASE_URL,
        )
    return _cached_auth_manager


async def get_pluggy_client() -> AsyncGenerator[PluggyClient, None]:
    """
    Injeção de dependência do cliente Pluggy assíncrono para rotas FastAPI.

    Retorno:
        Gerador assíncrono que abre um `PluggyClient` compartilhando o gerenciador
        de autenticação em cache e fecha a sessão HTTP ao término da requisição.
    """
    auth = get_pluggy_auth_manager()
    async with PluggyClient(
        client_id=auth.client_id,
        client_secret=auth.client_secret,
        base_url=settings.PLUGGY_BASE_URL,
        auth_manager=auth,
    ) as client:
        yield client
