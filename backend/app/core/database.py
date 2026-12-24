"""
Infraestrutura de conexão assíncrona com o banco de dados via SQLAlchemy 2.0.

Configura o engine assíncrono com dimensionamento conservador de pool (adequado a VPS
com pouca RAM), cria a fábrica de sessões (`async_session_factory`) e expõe a
dependência `get_db_session` para injeção nas rotas FastAPI.
"""

from typing import AsyncGenerator
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from app.core.config import settings

# Engine assíncrono com pool conservador para VPS de 1 GB RAM;
# `pool_pre_ping=True` evita reutilização de conexões encerradas pelo servidor.
engine = create_async_engine(
    settings.DATABASE_URL,
    echo=settings.DEBUG,
    pool_size=10,
    max_overflow=5,
    pool_pre_ping=True,
)

# `expire_on_commit=False` mantém os atributos carregados após commit em contexto async
async_session_factory = async_sessionmaker(
    bind=engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autocommit=False,
    autoflush=False,
)


async def get_db_session() -> AsyncGenerator[AsyncSession, None]:
    """
    Injeção de dependência para sessões assíncronas do banco.

    Retorno:
        Gerador assíncrono que fornece uma `AsyncSession` por requisição e garante
        seu fechamento no bloco `finally`, mesmo em caso de exceção.
    """
    async with async_session_factory() as session:
        try:
            yield session
        finally:
            await session.close()
