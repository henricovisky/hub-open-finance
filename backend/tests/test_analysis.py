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
from app.models.investment import AssetClass, Bill, Investment, WealthSnapshot


def _month_start(d: date) -> date:
    return d.replace(day=1)


def _add_months(d: date, months: int) -> date:
    total = (d.year * 12 + (d.month - 1)) + months
    year, month = divmod(total, 12)
    return date(year, month + 1, 1)


def _dt(d: date) -> datetime:
    return datetime.combine(d, time(12, 0), tzinfo=timezone.utc)


async def _admin_headers(async_client: AsyncClient) -> dict:
    resp = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "admin@test.com", "password": "AdminPass123!"},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def _seed_base(db: AsyncSession, create_test_users):
    admin = create_test_users["admin"]
    conn = FinancialConnection(
        owner_user_id=admin.id,
        pluggy_item_id="item-analysis-01",
        connector_id=1,
        institution_name="Banco Teste",
        status=ConnectionStatus.CONNECTED,
    )
    db.add(conn)
    await db.flush()

    bank = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-analysis-bank",
        name="Conta Corrente",
        type=AccountType.BANK,
        current_balance=Decimal("6000.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
        is_hidden=False,
    )
    hidden = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-analysis-hidden",
        name="Conta Oculta",
        type=AccountType.BANK,
        current_balance=Decimal("9999.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
        is_hidden=True,
    )
    credit = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-analysis-credit",
        name="Cartão",
        type=AccountType.CREDIT,
        current_balance=Decimal("-800.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
        is_hidden=False,
    )
    inv_acc = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-analysis-inv",
        name="Corretora",
        type=AccountType.INVESTMENT,
        current_balance=Decimal("0.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
        is_hidden=False,
    )
    db.add_all([bank, hidden, credit, inv_acc])
    await db.flush()
    return admin, conn, bank, hidden, credit, inv_acc


@pytest.mark.asyncio
async def test_emergency_reserve_uses_essential_closed_months(
    async_client: AsyncClient, test_db_session: AsyncSession, create_test_users
):
    admin, conn, bank, hidden, credit, inv_acc = await _seed_base(test_db_session, create_test_users)

    ess = Category(name="Moradia", context=FinancialContext.HOUSEHOLD, is_essential=True)
    non_ess = Category(name="Lazer", context=FinancialContext.HOUSEHOLD, is_essential=False)
    test_db_session.add_all([ess, non_ess])
    await test_db_session.flush()

    today = date.today()
    end = _month_start(today)
    start = _add_months(end, -3)

    txs = []
    # 3 meses fechados: 1000/mês essencial => média 3000? Não: 1000 por mês => média 1000.
    for i in range(3):
        d = _add_months(start, i)
        txs.append(
            Transaction(
                account_id=bank.id,
                pluggy_transaction_id=f"tx-ess-{i}",
                date=_dt(d.replace(day=10)),
                description="Aluguel",
                amount=Decimal("-1000.00"),
                type=TransactionType.EXPENSE,
                status=TransactionStatus.POSTED,
                category_id=ess.id,
                context=FinancialContext.HOUSEHOLD,
            )
        )
        txs.append(
            Transaction(
                account_id=bank.id,
                pluggy_transaction_id=f"tx-lazer-{i}",
                date=_dt(d.replace(day=11)),
                description="Cinema",
                amount=Decimal("-400.00"),
                type=TransactionType.EXPENSE,
                status=TransactionStatus.POSTED,
                category_id=non_ess.id,
                context=FinancialContext.HOUSEHOLD,
            )
        )
        txs.append(
            Transaction(
                account_id=hidden.id,
                pluggy_transaction_id=f"tx-hidden-{i}",
                date=_dt(d.replace(day=12)),
                description="Gasto oculto",
                amount=Decimal("-5000.00"),
                type=TransactionType.EXPENSE,
                status=TransactionStatus.POSTED,
                category_id=ess.id,
                context=FinancialContext.HOUSEHOLD,
            )
        )
    # Mês corrente: não deve entrar na média de meses fechados
    txs.append(
        Transaction(
            account_id=bank.id,
            pluggy_transaction_id="tx-current",
            date=_dt(today.replace(day=1)),
            description="Aluguel atual",
            amount=Decimal("-9000.00"),
            type=TransactionType.EXPENSE,
            status=TransactionStatus.POSTED,
            category_id=ess.id,
            context=FinancialContext.HOUSEHOLD,
        )
    )
    test_db_session.add_all(txs)

    rf = AssetClass(name="Renda Fixa", code="RENDA_FIXA")
    rv = AssetClass(name="Renda Variável", code="RENDA_VARIAVEL")
    test_db_session.add_all([rf, rv])
    await test_db_session.flush()
    test_db_session.add_all(
        [
            Investment(
                account_id=inv_acc.id,
                pluggy_investment_id="inv-rf",
                name="CDB Liquidez Diária",
                type="FIXED_INCOME",
                balance=Decimal("2000.00"),
                asset_class_id=rf.id,
            ),
            Investment(
                account_id=inv_acc.id,
                pluggy_investment_id="inv-rv",
                name="Ações",
                type="EQUITY",
                balance=Decimal("7000.00"),
                asset_class_id=rv.id,
            ),
        ]
    )
    await test_db_session.commit()

    headers = await _admin_headers(async_client)
    resp = await async_client.get("/api/v1/analysis/emergency-reserve?target_months=6", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert Decimal(body["essential_monthly_avg"]) == Decimal("1000.00")
    assert Decimal(body["target_amount"]) == Decimal("6000.00")
    assert Decimal(body["cash_balance"]) == Decimal("6000.00")
    assert Decimal(body["eligible_investments"]) == Decimal("2000.00")
    assert Decimal(body["eligible_balance"]) == Decimal("8000.00")
    assert body["covered_months"] == 8.0
    assert body["status"] == "OK"
    assert body["essential_categories"] == ["Moradia"]

    # Sem Renda Fixa: elegível = 6000, cobertura 6 meses, ainda OK
    resp2 = await async_client.get(
        "/api/v1/analysis/emergency-reserve?include_renda_fixa=false", headers=headers
    )
    assert resp2.status_code == 200
    body2 = resp2.json()
    assert Decimal(body2["eligible_balance"]) == Decimal("6000.00")


@pytest.mark.asyncio
async def test_net_worth_liabilities_and_monthly_series(
    async_client: AsyncClient, test_db_session: AsyncSession, create_test_users
):
    admin, conn, bank, hidden, credit, inv_acc = await _seed_base(test_db_session, create_test_users)

    rv = AssetClass(name="Renda Variável", code="RENDA_VARIAVEL")
    test_db_session.add(rv)
    await test_db_session.flush()
    test_db_session.add(
        Investment(
            account_id=inv_acc.id,
            pluggy_investment_id="inv-rv-nw",
            name="Ações",
            type="EQUITY",
            balance=Decimal("7000.00"),
            asset_class_id=rv.id,
        )
    )

    today = date.today()
    test_db_session.add_all(
        [
            Bill(
                account_id=credit.id,
                pluggy_bill_id="bill-open-nw",
                due_date=_dt(today),
                total_amount=Decimal("1000.00"),
                paid_amount=Decimal("200.00"),
                status="OPEN",
            ),
            Bill(
                account_id=credit.id,
                pluggy_bill_id="bill-paid-nw",
                due_date=_dt(today),
                total_amount=Decimal("5000.00"),
                paid_amount=Decimal("5000.00"),
                status="PAID",
            ),
        ]
    )

    this_month = _month_start(today)
    prev_month = _add_months(this_month, -1)
    test_db_session.add_all(
        [
            WealthSnapshot(
                snapshot_date=prev_month,
                cash_balance=Decimal("5000.00"),
                investment_balance=Decimal("6000.00"),
                credit_card_debt=Decimal("500.00"),
                net_worth=Decimal("10500.00"),
                household_net_worth=Decimal("10500.00"),
                personal_net_worth=Decimal("0.00"),
            ),
            WealthSnapshot(
                snapshot_date=today,
                cash_balance=Decimal("6000.00"),
                investment_balance=Decimal("7000.00"),
                credit_card_debt=Decimal("800.00"),
                net_worth=Decimal("12200.00"),
                household_net_worth=Decimal("12200.00"),
                personal_net_worth=Decimal("0.00"),
            ),
        ]
    )
    await test_db_session.commit()

    headers = await _admin_headers(async_client)
    resp = await async_client.get("/api/v1/analysis/net-worth?months=12", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert Decimal(body["cash_balance"]) == Decimal("6000.00")
    assert Decimal(body["investment_balance"]) == Decimal("7000.00")
    assert Decimal(body["credit_card_debt"]) == Decimal("800.00")
    assert Decimal(body["net_worth"]) == Decimal("12200.00")
    series = body["monthly_series"]
    assert len(series) == 2
    assert series[0]["month"] == prev_month.strftime("%Y-%m")
    assert series[1]["month"] == today.strftime("%Y-%m")
    assert Decimal(series[1]["change_from_previous"]) == Decimal("1700.00")
    assert series[1]["change_pct_from_previous"] == pytest.approx(16.19, abs=0.01)

    # Membro não vê dados pessoais/privados: só o escopo HOUSEHOLD
    login_member = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "member@test.com", "password": "MemberPass123!"},
    )
    member_headers = {"Authorization": f"Bearer {login_member.json()['access_token']}"}
    resp_m = await async_client.get("/api/v1/analysis/net-worth", headers=member_headers)
    assert resp_m.status_code == 200
    body_m = resp_m.json()
    assert Decimal(body_m["net_worth"]) == Decimal("12200.00")
    assert body_m["monthly_series"][1]["cash_balance"] == "0.00"
