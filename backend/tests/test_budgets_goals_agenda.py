"""
Testes dos novos endpoints `/api/v1/budgets`, `/api/v1/goals`, `/api/v1/agenda`
e validação do retorno HTTP 404 JSON para rotas `/api/*` inexistentes (sem fallback SPA).
"""

from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import FinancialContext
from app.models.connection import ConnectionStatus, FinancialConnection
from app.models.finance import Account, AccountType, Category, Transaction, TransactionType
from app.models.investment import Bill
from app.models.planning import RecurringRule, RecurringStatus


async def _admin_headers(async_client: AsyncClient) -> dict:
    """Autentica como ADMIN de teste e retorna o cabeçalho Bearer."""
    resp = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "admin@test.com", "password": "AdminPass123!"},
    )
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.mark.asyncio
async def test_unknown_api_route_returns_404_json(async_client: AsyncClient):
    """Rotas `/api/v1/*` inexistentes devem retornar 404 JSON e nunca HTML do SPA."""
    resp = await async_client.get("/api/v1/rota-que-nao-existe")
    assert resp.status_code == 404
    assert "application/json" in resp.headers.get("content-type", "")


@pytest.mark.asyncio
async def test_budgets_crud_and_spending(
    async_client: AsyncClient, test_db_session: AsyncSession, create_test_users
):
    """Valida criação, listagem com gasto real, atualização e remoção de orçamento."""
    admin = create_test_users["admin"]
    conn = FinancialConnection(
        owner_user_id=admin.id,
        pluggy_item_id="item-bga-1",
        connector_id=1,
        institution_name="Banco BGA",
        status=ConnectionStatus.CONNECTED,
    )
    test_db_session.add(conn)
    await test_db_session.flush()
    acc = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-bga-1",
        name="Conta Casa",
        type=AccountType.BANK,
        current_balance=Decimal("5000.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
    )
    cat = Category(name="Mercado", context=FinancialContext.HOUSEHOLD, is_essential=True, budget_amount=Decimal("0.00"))
    test_db_session.add_all([acc, cat])
    await test_db_session.flush()
    test_db_session.add(
        Transaction(
            account_id=acc.id,
            pluggy_transaction_id="tx-bga-1",
            date=datetime.now(timezone.utc),
            description="Supermercado",
            amount=Decimal("250.00"),
            type=TransactionType.EXPENSE,
            category_id=cat.id,
            context=FinancialContext.HOUSEHOLD,
        )
    )
    await test_db_session.commit()

    headers = await _admin_headers(async_client)
    create = await async_client.post(
        "/api/v1/budgets",
        json={"category_id": str(cat.id), "limit": 1000, "context": "HOUSEHOLD"},
        headers=headers,
    )
    assert create.status_code == 201

    listing = await async_client.get("/api/v1/budgets?context=HOUSEHOLD", headers=headers)
    assert listing.status_code == 200
    items = listing.json()
    assert len(items) == 1
    assert items[0]["category"] == "Mercado"
    assert items[0]["spent"] == 250.0
    assert items[0]["limit"] == 1000.0

    patch = await async_client.patch(f"/api/v1/budgets/{cat.id}", json={"limit": 1500}, headers=headers)
    assert patch.status_code == 200
    assert patch.json()["limit"] == 1500.0

    delete = await async_client.delete(f"/api/v1/budgets/{cat.id}", headers=headers)
    assert delete.status_code == 204
    assert (await async_client.get("/api/v1/budgets?context=HOUSEHOLD", headers=headers)).json() == []


@pytest.mark.asyncio
async def test_goals_crud_and_contribution_completes_goal(
    async_client: AsyncClient, create_test_users
):
    """Valida ciclo completo de metas financeiras e conclusão automática após aporte."""
    headers = await _admin_headers(async_client)
    target_date = (date.today() + timedelta(days=90)).isoformat()

    created = await async_client.post(
        "/api/v1/goals",
        json={"name": "Viagem", "target_amount": 1000, "target_date": target_date, "context": "HOUSEHOLD"},
        headers=headers,
    )
    assert created.status_code == 201
    goal_id = created.json()["id"]

    contrib1 = await async_client.post(
        f"/api/v1/goals/{goal_id}/contributions",
        json={"amount": 400, "notes": "Primeiro aporte"},
        headers=headers,
    )
    assert contrib1.status_code == 201
    assert contrib1.json()["current_amount"] == 400.0
    assert contrib1.json()["status"] == "IN_PROGRESS"

    contrib2 = await async_client.post(
        f"/api/v1/goals/{goal_id}/contributions",
        json={"amount": 600, "notes": "Aporte final"},
        headers=headers,
    )
    assert contrib2.status_code == 201
    assert contrib2.json()["current_amount"] == 1000.0
    assert contrib2.json()["status"] == "COMPLETED"

    deleted = await async_client.delete(f"/api/v1/goals/{goal_id}", headers=headers)
    assert deleted.status_code == 204


@pytest.mark.asyncio
async def test_agenda_combines_bills_and_recurring_rules(
    async_client: AsyncClient, test_db_session: AsyncSession, create_test_users
):
    """Valida combinação de faturas e recorrências (confirmadas e sugeridas) na agenda."""
    admin = create_test_users["admin"]
    conn = FinancialConnection(
        owner_user_id=admin.id,
        pluggy_item_id="item-ag-1",
        connector_id=1,
        institution_name="Banco Agenda",
        status=ConnectionStatus.CONNECTED,
    )
    test_db_session.add(conn)
    await test_db_session.flush()
    acc = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-ag-1",
        name="Cartão Agenda",
        type=AccountType.CREDIT,
        current_balance=Decimal("-500.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
    )
    test_db_session.add(acc)
    await test_db_session.flush()
    test_db_session.add(
        Bill(
            account_id=acc.id,
            pluggy_bill_id="bill-ag-1",
            due_date=datetime.now(timezone.utc) + timedelta(days=5),
            total_amount=Decimal("500.00"),
            paid_amount=Decimal("0.00"),
            status="OPEN",
        )
    )
    suggested = RecurringRule(
        account_id=acc.id,
        description_pattern="Streaming",
        expected_amount=Decimal("45.00"),
        day_of_month=date.today().day,
        context=FinancialContext.HOUSEHOLD,
        status=RecurringStatus.SUGGESTED,
    )
    test_db_session.add(suggested)
    await test_db_session.commit()

    headers = await _admin_headers(async_client)
    res_all = await async_client.get("/api/v1/agenda?context=HOUSEHOLD&include_estimates=true", headers=headers)
    assert res_all.status_code == 200
    assert len(res_all.json()) == 2

    res_confirmed = await async_client.get("/api/v1/agenda?context=HOUSEHOLD&include_estimates=false", headers=headers)
    assert res_confirmed.status_code == 200
    assert len(res_confirmed.json()) == 1

    # Confirma a recorrência sugerida e verifica que passa a aparecer mesmo sem estimativas
    confirm = await async_client.patch(
        f"/api/v1/agenda/recurring/{suggested.id}",
        json={"status": "CONFIRMED"},
        headers=headers,
    )
    assert confirm.status_code == 200
    res_after = await async_client.get("/api/v1/agenda?context=HOUSEHOLD&include_estimates=false", headers=headers)
    assert len(res_after.json()) == 2
