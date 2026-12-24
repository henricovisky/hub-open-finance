"""
Configurações centrais da aplicação carregadas via variáveis de ambiente e `.env`.

Define parâmetros de execução, conexão com banco de dados, credenciais de integração
com a Pluggy, token opcional de leitura do agente Hermes e políticas de JWT/CORS.
"""

from typing import List, Union
from pydantic import AnyHttpUrl, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """
    Modelo Pydantic de configuração global lido a partir do `.env` e do ambiente.

    Invariantes:
        - `case_sensitive=True` exige nomes exatos de variáveis de ambiente.
        - `extra="ignore"` descarta variáveis não declaradas sem falhar o boot.
    """

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=True,
        extra="ignore",
    )

    # Aplicação
    APP_ENV: str = "development"
    APP_NAME: str = "Hub Financeiro"
    APP_SECRET_KEY: str = "insecure_dev_secret_key_change_in_production"
    DEBUG: bool = False
    API_V1_PREFIX: str = "/api/v1"
    FRONTEND_ORIGIN: Union[str, List[str]] = "http://localhost:3000"
    TIMEZONE: str = "America/Sao_Paulo"

    # Banco de Dados (aceita PostgreSQL asyncpg ou SQLite aiosqlite em dev/testes)
    DATABASE_URL: str = "postgresql+asyncpg://postgres:postgres@localhost:5432/hub_financeiro"

    # Pluggy (Open Finance)
    PLUGGY_BASE_URL: str = "https://api.pluggy.ai"
    PLUGGY_CLIENT_ID: str = ""
    PLUGGY_CLIENT_SECRET: str = ""
    PLUGGY_WEBHOOK_SECRET: str = ""
    PLUGGY_ITEM_NUBANK: str = "9bbc4ce2-443c-4c34-bb87-bcc5826d6b20"

    # Token de serviço somente-leitura para integração direta do agente Hermes (opcional)
    HERMES_API_TOKEN: str = ""

    # JWT e Segurança
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 15
    REFRESH_TOKEN_EXPIRE_DAYS: int = 14
    ALGORITHM: str = "HS256"

    @property
    def cors_origins(self) -> List[str]:
        """
        Normaliza `FRONTEND_ORIGIN` em uma lista de origens CORS válidas.

        Retorno:
            Lista de URLs limpas, suportando tanto lista nativa quanto string separada por vírgula.
        """
        if isinstance(self.FRONTEND_ORIGIN, list):
            return self.FRONTEND_ORIGIN
        return [origin.strip() for origin in self.FRONTEND_ORIGIN.split(",") if origin.strip()]


# Instância singleton reutilizada por toda a aplicação
settings = Settings()
