"""
Testes de regressão para a paginação por cursor do endpoint /v2/transactions da Pluggy,
garantindo suporte tanto a cursores no formato query string (?accountId=...&after=...)
quanto a cursores opacos simples e preservação dos filtros de data (from_date/to_date).
"""

import pytest
import respx
from datetime import date
from app.integrations.pluggy.auth import PluggyAuthManager
from app.integrations.pluggy.client import PluggyClient
from app.integrations.pluggy.schemas import PluggyV2TransactionPage, PluggyTransaction


@pytest.mark.asyncio
async def test_transactions_v2_cursor_query_string():
    """Valida se o cursor v2 que vem como query string completa 
    (?accountId=...&after=...) é parseado e mesclado corretamente."""
    auth = PluggyAuthManager(client_id="test_id", client_secret="test_secret")

    with respx.mock(base_url="https://api.pluggy.ai") as respx_mock:
        respx_mock.post("/auth").respond(200, json={"apiKey": "key-123"})

        # Chamada 2: cursor vem como query string completa
        # A API v2 retorna next como "?accountId=acc-1&after=abc123"
        respx_mock.get("/v2/transactions", params={
            "accountId": "acc-1",
            "after": "abc123"
        }).respond(
            200,
            json={
                "results": [
                    {"id": "tx-3", "description": "Cinema", "amount": 40.0, "currencyCode": "BRL", "date": "2026-10-22T19:00:00Z"},
                ],
                "next": None,
            },
        )
        # Chamada 1: sem cursor -> retorna next com query string completa
        respx_mock.get("/v2/transactions", params={"accountId": "acc-1"}).respond(
            200,
            json={
                "results": [
                    {"id": "tx-1", "description": "Lanche", "amount": 20.0, "currencyCode": "BRL", "date": "2026-10-20T10:00:00Z"},
                    {"id": "tx-2", "description": "Mercado", "amount": 150.0, "currencyCode": "BRL", "date": "2026-10-21T12:00:00Z"},
                ],
                "next": "?accountId=acc-1&after=abc123",
            },
        )

        collected = []
        async with PluggyClient(client_id="test_id", client_secret="test_secret", auth_manager=auth) as client:
            async for tx in client.transactions.iterate(account_id="acc-1"):
                collected.append(tx)

        assert len(collected) == 3
        assert [t.id for t in collected] == ["tx-1", "tx-2", "tx-3"]


@pytest.mark.asyncio
async def test_transactions_v2_cursor_simple():
    """Valida fallback para cursor simples (não query string)."""
    auth = PluggyAuthManager(client_id="test_id", client_secret="test_secret")

    with respx.mock(base_url="https://api.pluggy.ai") as respx_mock:
        respx_mock.post("/auth").respond(200, json={"apiKey": "key-123"})

        # Chamada 2: cursor simples "abc123" -> params["cursor"] = "abc123"
        respx_mock.get("/v2/transactions", params={
            "accountId": "acc-1",
            "cursor": "abc123"
        }).respond(
            200,
            json={
                "results": [
                    {"id": "tx-3", "description": "Cinema", "amount": 40.0, "currencyCode": "BRL", "date": "2026-10-22T19:00:00Z"},
                ],
                "next": None,
            },
        )
        # Chamada 1: página inicial retorna próximo cursor como string simples
        respx_mock.get("/v2/transactions", params={"accountId": "acc-1"}).respond(
            200,
            json={
                "results": [
                    {"id": "tx-1", "description": "Lanche", "amount": 20.0, "currencyCode": "BRL", "date": "2026-10-20T10:00:00Z"},
                ],
                "next": "abc123",
            },
        )

        collected = []
        async with PluggyClient(client_id="test_id", client_secret="test_secret", auth_manager=auth) as client:
            async for tx in client.transactions.iterate(account_id="acc-1"):
                collected.append(tx)

        assert len(collected) == 2
        assert [t.id for t in collected] == ["tx-1", "tx-3"]


@pytest.mark.asyncio
async def test_transactions_v2_cursor_with_from_to_dates():
    """Valida que from_date e to_date ainda funcionam junto com cursor query string."""
    auth = PluggyAuthManager(client_id="test_id", client_secret="test_secret")

    with respx.mock(base_url="https://api.pluggy.ai") as respx_mock:
        respx_mock.post("/auth").respond(200, json={"apiKey": "key-123"})

        # Chamada 2: query string tem accountId, after, from, to
        respx_mock.get("/v2/transactions", params={
            "accountId": "acc-1",
            "after": "abc123",
            "from": "2026-10-01",
            "to": "2026-10-31"
        }).respond(
            200,
            json={
                "results": [
                    {"id": "tx-3", "description": "Cinema", "amount": 40.0, "currencyCode": "BRL", "date": "2026-10-22T19:00:00Z"},
                ],
                "next": None,
            },
        )
        # Chamada 1
        respx_mock.get("/v2/transactions", params={
            "accountId": "acc-1",
            "from": "2026-10-01",
            "to": "2026-10-31"
        }).respond(
            200,
            json={
                "results": [
                    {"id": "tx-1", "description": "Lanche", "amount": 20.0, "currencyCode": "BRL", "date": "2026-10-20T10:00:00Z"},
                ],
                "next": "?accountId=acc-1&after=abc123&from=2026-10-01&to=2026-10-31",
            },
        )

        collected = []
        async with PluggyClient(client_id="test_id", client_secret="test_secret", auth_manager=auth) as client:
            async for tx in client.transactions.iterate(
                account_id="acc-1",
                from_date=date(2026, 10, 1),
                to_date=date(2026, 10, 31),
            ):
                collected.append(tx)

        assert len(collected) == 2
        assert [t.id for t in collected] == ["tx-1", "tx-3"]


@pytest.mark.asyncio
async def test_list_directly_with_cursor_query_string():
    """Testa o método list() diretamente com cursor query string."""
    auth = PluggyAuthManager(client_id="test_id", client_secret="test_secret")

    with respx.mock(base_url="https://api.pluggy.ai") as respx_mock:
        respx_mock.post("/auth").respond(200, json={"apiKey": "key-123"})

        # Chamada com cursor query string
        respx_mock.get("/v2/transactions", params={
            "accountId": "acc-1",
            "after": "cursor123"
        }).respond(
            200,
            json={
                "results": [
                    {"id": "tx-2", "description": "Mercado", "amount": 150.0, "currencyCode": "BRL", "date": "2026-10-21T12:00:00Z"},
                ],
                "next": None,
            },
        )

        async with PluggyClient(client_id="test_id", client_secret="test_secret", auth_manager=auth) as client:
            page = await client.transactions.list(
                account_id="acc-1",
                cursor="?accountId=acc-1&after=cursor123"
            )

        assert len(page.results) == 1
        assert page.results[0].id == "tx-2"