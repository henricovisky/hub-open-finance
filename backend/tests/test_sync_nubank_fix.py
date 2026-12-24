"""
Testes de regressão para o endpoint POST /api/v1/connections/sync-nubank:
- Prioriza conexão já existente no banco sem consultar GET /items desnecessariamente
- Retorna HTTP 404 explicativo quando o item não existe na Pluggy
- Cria nova conexão automaticamente quando o item existe na Pluggy e ainda não foi salvo localmente
"""

import pytest
import respx
from httpx import Response
from fastapi import status
from app.integrations.pluggy.auth import PluggyAuthManager
from app.integrations.pluggy.client import PluggyClient
from app.integrations.pluggy.exceptions import PluggyError
from app.integrations.pluggy.schemas import PluggyItem, PluggyConnector
from app.api.v1.connections import router
from app.services.sync_service import SyncService
from app.models.connection import FinancialConnection, ConnectionStatus, SyncTrigger
from app.core.database import get_db_session
from app.core.pluggy import get_pluggy_client
from app.main import app
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession
import uuid


@pytest.mark.asyncio
async def test_sync_nubank_uses_existing_connection():
    """Valida que sync_nubank prioriza a conexão existente no banco."""
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
    from app.models.base import Base
    from app.models.user import User, UserRole
    from app.core.security import hash_password
    from app.api.deps import get_db_session, require_admin
    
    # Setup banco de teste
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    
    async with session_factory() as session:
        # Cria admin
        admin = User(
            id=uuid.uuid4(),
            name="Admin Teste",
            email="admin@test.com",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN,
            is_active=True,
        )
        session.add(admin)
        
        # Cria conexão Nubank existente
        existing_conn = FinancialConnection(
            id=uuid.uuid4(),
            owner_user_id=admin.id,
            pluggy_item_id="9bbc4ce2-443c-4c34-bb87-bcc5826d6b20",
            connector_id=123,
            institution_name="Nu Pagamentos S.A.",
            status=ConnectionStatus.CONNECTED,
            raw_status="UPDATED",
        )
        session.add(existing_conn)
        await session.commit()
        await session.refresh(existing_conn)
        
        # Mock do PluggyClient
        auth = PluggyAuthManager(client_id="test_id", client_secret="test_secret")
        async with PluggyClient(client_id="test_id", client_secret="test_secret", auth_manager=auth) as mock_client:
            # Mock items.get para não falhar (mas não deve ser chamado pois a conexão já existe)
            with respx.mock(base_url="https://api.pluggy.ai", assert_all_called=False) as respx_mock:
                respx_mock.post("/auth").respond(200, json={"apiKey": "key-123"})
                # Rota items.get não deve ser chamada quando conexão já existe no banco
                
                # Mock sync_service.sync_connection
                original_sync = SyncService.sync_connection
                sync_called = {"connection_id": None}
                
                async def mock_sync_connection(db, connection_id, client, trigger):
                    sync_called["connection_id"] = connection_id
                    # Retorna um sync_run fake que passa na validação do response model
                    from app.models.connection import ConnectionSyncRun, SyncStatus
                    from datetime import datetime, timezone
                    sync_run = ConnectionSyncRun(
                        id=uuid.uuid4(),
                        connection_id=connection_id,
                        trigger=trigger,
                        status=SyncStatus.SUCCESS,
                        started_at=datetime.now(timezone.utc),
                        finished_at=datetime.now(timezone.utc),
                        records_read=0,
                        records_inserted=0,
                        records_updated=0,
                    )
                    return sync_run
                
                SyncService.sync_connection = staticmethod(mock_sync_connection)
                
                try:
                    # Sobrescreve dependências FastAPI para usar sessão, cliente Pluggy e admin simulados
                    async def override_get_db():
                        yield session
                    
                    async def override_get_pluggy_client():
                        yield mock_client
                    
                    async def override_require_admin():
                        return admin
                    
                    app.dependency_overrides[get_db_session] = override_get_db
                    app.dependency_overrides[get_pluggy_client] = override_get_pluggy_client
                    app.dependency_overrides[require_admin] = override_require_admin
                    
                    # Chama endpoint via AsyncClient
                    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                        resp = await client.post("/api/v1/connections/sync-nubank")
                        
                    assert resp.status_code == 200
                    # Deve ter usado a conexão existente
                    assert sync_called["connection_id"] == existing_conn.id
                finally:
                    SyncService.sync_connection = original_sync
                    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_sync_nubank_404_returns_clear_error(monkeypatch):
    """Valida que sync_nubank retorna erro 404 claro quando item não existe na Pluggy."""
    from app.core.config import settings
    # Isola o teste do valor local definido em backend/.env
    monkeypatch.setattr(settings, "PLUGGY_ITEM_NUBANK", "9bbc4ce2-443c-4c34-bb87-bcc5826d6b20")
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
    from app.models.base import Base
    from app.models.user import User, UserRole
    from app.core.security import hash_password
    from app.api.deps import get_db_session, require_admin
    
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    
    async with session_factory() as session:
        admin = User(
            id=uuid.uuid4(),
            name="Admin Teste",
            email="admin@test.com",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN,
            is_active=True,
        )
        session.add(admin)
        await session.commit()
        
        # Mock do PluggyClient que retorna 404
        auth = PluggyAuthManager(client_id="test_id", client_secret="test_secret")
        async with PluggyClient(client_id="test_id", client_secret="test_secret", auth_manager=auth) as mock_client:
            with respx.mock(base_url="https://api.pluggy.ai") as respx_mock:
                respx_mock.post("/auth").respond(200, json={"apiKey": "key-123"})
                respx_mock.get("/items/9bbc4ce2-443c-4c34-bb87-bcc5826d6b20").respond(
                    404, json={"message": "Item not found"}
                )
                
                # Sobrescreve dependências FastAPI para usar sessão, cliente Pluggy e admin simulados
                async def override_get_db():
                    yield session
                
                async def override_get_pluggy_client():
                    yield mock_client
                
                async def override_require_admin():
                    return admin
                
                app.dependency_overrides[get_db_session] = override_get_db
                app.dependency_overrides[get_pluggy_client] = override_get_pluggy_client
                app.dependency_overrides[require_admin] = override_require_admin
                
                try:
                    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                        resp = await client.post("/api/v1/connections/sync-nubank")
                    
                    assert resp.status_code == 404
                    assert "não encontrado na Pluggy" in resp.json()["detail"]
                    assert "reconecte" in resp.json()["detail"]
                finally:
                    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_sync_nubank_creates_connection_if_not_exists(monkeypatch):
    """Valida que sync_nubank cria conexão se não existe e item está disponível."""
    from app.core.config import settings
    # Isola o teste do valor local definido em backend/.env
    monkeypatch.setattr(settings, "PLUGGY_ITEM_NUBANK", "9bbc4ce2-443c-4c34-bb87-bcc5826d6b20")
    from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession, async_sessionmaker
    from app.models.base import Base
    from app.models.user import User, UserRole
    from app.core.security import hash_password
    from app.api.deps import get_db_session, require_admin
    
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    
    session_factory = async_sessionmaker(bind=engine, class_=AsyncSession, expire_on_commit=False)
    
    async with session_factory() as session:
        admin = User(
            id=uuid.uuid4(),
            name="Admin Teste",
            email="admin@test.com",
            password_hash=hash_password("AdminPass123!"),
            role=UserRole.ADMIN,
            is_active=True,
        )
        session.add(admin)
        await session.commit()
        
        auth = PluggyAuthManager(client_id="test_id", client_secret="test_secret")
        async with PluggyClient(client_id="test_id", client_secret="test_secret", auth_manager=auth) as mock_client:
            with respx.mock(base_url="https://api.pluggy.ai") as respx_mock:
                respx_mock.post("/auth").respond(200, json={"apiKey": "key-123"})
                respx_mock.get("/items/9bbc4ce2-443c-4c34-bb87-bcc5826d6b20").respond(
                    200, json={
                        "id": "9bbc4ce2-443c-4c34-bb87-bcc5826d6b20",
                        "status": "UPDATED",
                        "connector": {"id": 123, "name": "Nu Pagamentos S.A."},
                        "connector_id": 123
                    }
                )
                
                original_sync = SyncService.sync_connection
                sync_called = {"connection_id": None}
                
                async def mock_sync_connection(db, connection_id, client, trigger):
                    sync_called["connection_id"] = connection_id
                    from app.models.connection import ConnectionSyncRun, SyncStatus
                    from datetime import datetime, timezone
                    sync_run = ConnectionSyncRun(
                        id=uuid.uuid4(),
                        connection_id=connection_id,
                        trigger=trigger,
                        status=SyncStatus.SUCCESS,
                        started_at=datetime.now(timezone.utc),
                        finished_at=datetime.now(timezone.utc),
                        records_read=0,
                        records_inserted=0,
                        records_updated=0,
                    )
                    return sync_run
                
                SyncService.sync_connection = staticmethod(mock_sync_connection)
                
                try:
                    # Sobrescreve dependências FastAPI para usar sessão, cliente Pluggy e admin simulados
                    async def override_get_db():
                        yield session
                    
                    async def override_get_pluggy_client():
                        yield mock_client
                    
                    async def override_require_admin():
                        return admin
                    
                    app.dependency_overrides[get_db_session] = override_get_db
                    app.dependency_overrides[get_pluggy_client] = override_get_pluggy_client
                    app.dependency_overrides[require_admin] = override_require_admin
                    
                    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
                        resp = await client.post("/api/v1/connections/sync-nubank")
                    
                    assert resp.status_code == 200
                    # Deve ter criado nova conexão
                    assert sync_called["connection_id"] is not None
                    assert sync_called["connection_id"] != admin.id
                finally:
                    SyncService.sync_connection = original_sync
                    app.dependency_overrides.clear()