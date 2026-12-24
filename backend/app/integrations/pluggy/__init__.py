"""
Pacote de integração HTTP assíncrona com a API Open Finance da Pluggy.

Exporta o cliente principal (`PluggyClient`), o gerenciador de autenticação
(`PluggyAuthManager`) e a hierarquia tipada de exceções do conector.
"""

from app.integrations.pluggy.auth import PluggyAuthManager
from app.integrations.pluggy.client import PluggyClient
from app.integrations.pluggy.exceptions import (
    PluggyAuthError,
    PluggyError,
    PluggyNotFoundError,
    PluggyPermissionError,
    PluggyRateLimitError,
    PluggyServerError,
    PluggyTimeoutError,
)

__all__ = [
    "PluggyClient",
    "PluggyAuthManager",
    "PluggyError",
    "PluggyAuthError",
    "PluggyPermissionError",
    "PluggyNotFoundError",
    "PluggyRateLimitError",
    "PluggyServerError",
    "PluggyTimeoutError",
]
