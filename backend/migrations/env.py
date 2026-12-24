"""
Ambiente de execução de migrações Alembic com suporte a engine assíncrono.

Importa todos os modelos em `app.models` para popular `Base.metadata` (usado por
autogenerate) e injeta dinamicamente `settings.DATABASE_URL` na configuração do Alembic.
"""

import asyncio
from logging.config import fileConfig
from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config
from app.core.config import settings
import app.models  # Garante registro de todos os modelos no Base.metadata
from app.models.base import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata

# Sobrescreve sqlalchemy.url com o DATABASE_URL definido nas variáveis de ambiente/settings
config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)


def run_migrations_offline() -> None:
    """
    Executa migrações em modo offline (emite SQL puro sem abrir conexão ativa).

    Efeitos colaterais:
        Escreve instruções DDL na saída configurada do Alembic dentro de uma transação lógica.
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """
    Executa as migrações de forma síncrona sobre uma conexão adaptada via `run_sync`.

    Entradas:
        connection: Conexão SQLAlchemy síncrona adaptada pelo driver assíncrono.
    """
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """
    Cria o engine assíncrono com `NullPool` (sem pool persistente em CLI) e aplica migrações.
    """
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Ponto de entrada do modo online: dispara o loop asyncio para rodar as migrações."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
