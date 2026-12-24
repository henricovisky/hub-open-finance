"""
Testes de regressão da Fase 0 e Fase 1:
- POST /api/v1/auth/verify-password (200 válida, 403 incorreta)
- Matriz real GET/PUT /api/v1/admin/permissions (ADMIN apenas)
- GET /api/v1/investments/summary (sem colisão 422 com /{id})
- GET /api/v1/investments/portfolio?context=CONSOLIDATED
- Despesas positivas em /api/v1/analysis/* (consistência de sinal com dashboard/cashflow)
"""

from datetime import date, datetime, time, timezone
from decimal import Decimal
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.base import FinancialContext
from app.models.connection import ConnectionStatus, FinancialConnection
from app.models.finance import (
    Account,
    AccountType,
    Category,
    Transaction,
    TransactionStatus,
    TransactionType,
)
from app.models.investment import AssetClass, Investment


async def _login(async_client: AsyncClient, email: str, password: str) -> dict:
    """Realiza login e devolve header Authorization Bearer."""
    async_client.cookies.clear()
    resp = await async_client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert resp.status_code == 200
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


@pytest.mark.asyncio
async def test_verify_password_endpoint(async_client: AsyncClient, create_test_users):
    """Tela de bloqueio deve rejeitar senha incorreta (403) e aceitar a senha correta (200)."""
    headers = await _login(async_client, "admin@test.com", "AdminPass123!")

    wrong = await async_client.post("/api/v1/auth/verify-password", json={"password": "errada"}, headers=headers)
    assert wrong.status_code == 403

    ok = await async_client.post("/api/v1/auth/verify-password", json={"password": "AdminPass123!"}, headers=headers)
    assert ok.status_code == 200
    assert ok.json() == {"verified": True}


@pytest.mark.asyncio
async def test_admin_permissions_matrix_and_member_override(
    async_client: AsyncClient, test_db_session: AsyncSession, create_test_users
):
    """Valida GET/PUT /admin/permissions e efeito imediato sobre visibilidade do MEMBER."""
    admin = create_test_users["admin"]
    member = create_test_users["member"]
    conn = FinancialConnection(
        owner_user_id=admin.id,
        pluggy_item_id="item-perm-1",
        connector_id=1,
        institution_name="Banco Perm",
        status=ConnectionStatus.CONNECTED,
    )
    test_db_session.add(conn)
    await test_db_session.flush()
    acc_hh = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-perm-hh",
        name="Conta Casa",
        type=AccountType.BANK,
        current_balance=Decimal("1000.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
    )
    test_db_session.add(acc_hh)
    await test_db_session.commit()

    admin_headers = await _login(async_client, "admin@test.com", "AdminPass123!")
    matrix = await async_client.get("/api/v1/admin/permissions", headers=admin_headers)
    assert matrix.status_code == 200
    assert len(matrix.json()["accounts"]) == 1

    # Revoga acesso do MEMBER à conta HOUSEHOLD pela matriz
    upd = await async_client.put(
        "/api/v1/admin/permissions",
        json={"user_id": str(member.id), "account_id": str(acc_hh.id), "can_view": False, "can_categorize": False},
        headers=admin_headers,
    )
    assert upd.status_code == 200

    member_headers = await _login(async_client, "member@test.com", "MemberPass123!")
    # MEMBER não pode consultar matriz admin
    assert (await async_client.get("/api/v1/admin/permissions", headers=member_headers)).status_code == 403
    # E não vê mais a conta revogada
    assert (await async_client.get("/api/v1/accounts", headers=member_headers)).json() == []


@pytest.mark.asyncio
async def test_investments_summary_and_consolidated_portfolio(
    async_client: AsyncClient, test_db_session: AsyncSession, create_test_users
):
    """Garante que `/investments/summary` não colide com `/{id}` e `CONSOLIDATED` agrega tudo."""
    admin = create_test_users["admin"]
    conn = FinancialConnection(
        owner_user_id=admin.id,
        pluggy_item_id="item-inv-sum",
        connector_id=1,
        institution_name="Corretora",
        status=ConnectionStatus.CONNECTED,
    )
    test_db_session.add(conn)
    await test_db_session.flush()
    acc = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-inv-sum",
        name="Carteira",
        type=AccountType.INVESTMENT,
        owner_context=FinancialContext.INVESTMENT,
        is_active=True,
    )
    ac = AssetClass(code="RENDA_FIXA", name="Renda Fixa")
    test_db_session.add_all([acc, ac])
    await test_db_session.flush()
    test_db_session.add(
        Investment(
            account_id=acc.id,
            pluggy_investment_id="inv-sum-1",
            name="Tesouro Selic",
            type="FIXED_INCOME",
            balance=Decimal("12000.00"),
            invested_amount=Decimal("10000.00"),
            asset_class_id=ac.id,
        )
    )
    await test_db_session.commit()

    headers = await _login(async_client, "admin@test.com", "AdminPass123!")
    summary = await async_client.get("/api/v1/investments/summary?context=CONSOLIDATED", headers=headers)
    assert summary.status_code == 200
    assert Decimal(summary.json()["total_balance"]) == Decimal("12000.00")
    assert Decimal(summary.json()["total_gain"]) == Decimal("2000.00")

    portfolio = await async_client.get("/api/v1/investments/portfolio?context=CONSOLIDATED", headers=headers)
    assert portfolio.status_code == 200
    assert len(portfolio.json()) == 1
    assert portfolio.json()[0]["currentVal"] == 12000.0


@pytest.mark.asyncio
async def test_analysis_accepts_positive_expense_amounts(
    async_client: AsyncClient, test_db_session: AsyncSession, create_test_users
):
    """Despesas EXPENSE com valor positivo devem ser contabilizadas em `/analysis/*`."""
    admin = create_test_users["admin"]
    conn = FinancialConnection(
        owner_user_id=admin.id,
        pluggy_item_id="item-pos-exp",
        connector_id=1,
        institution_name="Banco Pos",
        status=ConnectionStatus.CONNECTED,
    )
    test_db_session.add(conn)
    await test_db_session.flush()
    bank = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-pos-exp",
        name="Conta Corrente",
        type=AccountType.BANK,
        current_balance=Decimal("5000.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
    )
    cat = Category(name="Moradia", context=FinancialContext.HOUSEHOLD, is_essential=True)
    test_db_session.add_all([bank, cat])
    await test_db_session.flush()
    today = date.today()
    cur = today.replace(day=1)
    test_db_session.add_all([
        Transaction(
            account_id=bank.id,
            pluggy_transaction_id="tx-pos-inc",
            date=datetime.combine(cur, time(12, 0), tzinfo=timezone.utc),
            description="Salário",
            amount=Decimal("4000.00"),
            type=TransactionType.INCOME,
            status=TransactionStatus.POSTED,
            context=FinancialContext.HOUSEHOLD,
        ),
        Transaction(
            account_id=bank.id,
            pluggy_transaction_id="tx-pos-exp",
            date=datetime.combine(cur, time(12, 0), tzinfo=timezone.utc),
            description="Aluguel",
            amount=Decimal("1000.00"),
            type=TransactionType.EXPENSE,
            status=TransactionStatus.POSTED,
            category_id=cat.id,
            context=FinancialContext.HOUSEHOLD,
        ),
    ])
    await test_db_session.commit()

    headers = await _login(async_client, "admin@test.com", "AdminPass123!")
    sr = await async_client.get("/api/v1/analysis/savings-rate?months=1", headers=headers)
    assert sr.status_code == 200
    assert Decimal(sr.json()["series"][0]["expenses"]) == Decimal("1000.00")
    assert sr.json()["series"][0]["savings_rate_pct"] == 75.0
