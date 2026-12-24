"""
Testes dos endpoints de análise financeira (/api/v1/analysis/*):
- Reserva de emergência baseada em meses fechados e categorias essenciais
- Patrimônio líquido, passivos de fatura e série histórica mensal (com isolamento RBAC)
- Taxa de poupança mensal (excluindo transferências internas)
- Detecção de alertas (estouro de orçamento, aumento de assinatura, gasto atípico e fatura vencida)
- Geração do texto de fechamento mensal para envio no Telegram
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
from app.models.investment import AssetClass, Bill, Investment, WealthSnapshot


def _month_start(d: date) -> date:
    """Retorna o primeiro dia do mês referente à data informada."""
    return d.replace(day=1)


def _add_months(d: date, months: int) -> date:
    """Soma ou subtrai meses preservando o primeiro dia do mês resultante."""
    total = (d.year * 12 + (d.month - 1)) + months
    year, month = divmod(total, 12)
    return date(year, month + 1, 1)


def _dt(d: date) -> datetime:
    """Converte uma data simples para datetime UTC ao meio-dia."""
    return datetime.combine(d, time(12, 0), tzinfo=timezone.utc)


async def _admin_headers(async_client: AsyncClient) -> dict:
    """Realiza login como usuário ADMIN e retorna o cabeçalho Authorization Bearer."""
    resp = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "admin@test.com", "password": "AdminPass123!"},
    )
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


async def _seed_base(db: AsyncSession, create_test_users):
    """Popula conexão base e quatro contas padrão (corrente, oculta, cartão e investimento)."""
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
    """Valida cálculo da reserva de emergência usando apenas meses fechados, categorias essenciais e contas visíveis."""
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
    """Valida consolidação de patrimônio líquido, passivos em aberto, série mensal e restrição de escopo para MEMBER."""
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


def _month_str(d: date) -> str:
    """Formata uma data no padrão ano-mês (YYYY-MM)."""
    return d.strftime("%Y-%m")


@pytest.mark.asyncio
async def test_savings_rate_month_series(
    async_client: AsyncClient, test_db_session: AsyncSession, create_test_users
):
    """Valida cálculo da taxa de poupança mensal e média móvel ignorando transferências internas."""
    admin, conn, bank, hidden, credit, inv_acc = await _seed_base(test_db_session, create_test_users)
    today = date.today()
    cur = _month_start(today)
    txs = []
    for i in (-1, -2):
        m = _add_months(cur, i)
        txs.append(
            Transaction(
                account_id=bank.id, pluggy_transaction_id=f"inc-{i}", date=_dt(m.replace(day=5)),
                description="Salário", amount=Decimal("5000.00"), type=TransactionType.INCOME,
                status=TransactionStatus.POSTED, context=FinancialContext.HOUSEHOLD,
            )
        )
        txs.append(
            Transaction(
                account_id=bank.id, pluggy_transaction_id=f"exp-{i}", date=_dt(m.replace(day=6)),
                description="Gastos gerais", amount=Decimal("-4000.00"), type=TransactionType.EXPENSE,
                status=TransactionStatus.POSTED, context=FinancialContext.HOUSEHOLD,
            )
        )
    # Mês corrente: receita 4000, despesa 3000 => 25%
    txs.append(Transaction(
        account_id=bank.id, pluggy_transaction_id="inc-cur", date=_dt(cur.replace(day=1)),
        description="Salário", amount=Decimal("4000.00"), type=TransactionType.INCOME,
        status=TransactionStatus.POSTED, context=FinancialContext.HOUSEHOLD,
    ))
    txs.append(Transaction(
        account_id=bank.id, pluggy_transaction_id="exp-cur", date=_dt(cur.replace(day=2)),
        description="Gastos gerais", amount=Decimal("-3000.00"), type=TransactionType.EXPENSE,
        status=TransactionStatus.POSTED, context=FinancialContext.HOUSEHOLD,
    ))
    # Transferência interna não conta
    txs.append(Transaction(
        account_id=bank.id, pluggy_transaction_id="trf-cur", date=_dt(cur.replace(day=3)),
        description="Transferência", amount=Decimal("-9999.00"), type=TransactionType.TRANSFER,
        is_internal_transfer=True, status=TransactionStatus.POSTED, context=FinancialContext.HOUSEHOLD,
    ))
    test_db_session.add_all(txs)
    await test_db_session.commit()

    headers = await _admin_headers(async_client)
    resp = await async_client.get("/api/v1/analysis/savings-rate?months=3", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["months"] == 3
    series = body["series"]
    assert len(series) == 3
    assert series[0]["month"] == _month_str(_add_months(cur, -2))
    assert series[1]["savings_rate_pct"] == 20.0
    assert series[2]["month"] == _month_str(cur)
    assert series[2]["is_partial"] is True
    assert series[2]["savings_rate_pct"] == 25.0
    assert Decimal(series[2]["expenses"]) == Decimal("3000.00")
    assert body["average_rate_pct"] == pytest.approx(21.67, abs=0.02)


@pytest.mark.asyncio
async def test_alerts_detect_budget_atypical_subscription_and_overdue(
    async_client: AsyncClient, test_db_session: AsyncSession, create_test_users
):
    """Valida os 4 tipos de alerta financeiro: estouro de orçamento, alta em assinatura, gasto atípico e fatura vencida."""
    admin, conn, bank, hidden, credit, inv_acc = await _seed_base(test_db_session, create_test_users)
    today = date.today()
    cur = _month_start(today)

    c_budget = Category(name="Moradia", context=FinancialContext.HOUSEHOLD, is_essential=True, budget_amount=Decimal("500.00"))
    c_lazer = Category(name="Lazer", context=FinancialContext.HOUSEHOLD, is_essential=False)
    c_assin = Category(name="Assinaturas", context=FinancialContext.HOUSEHOLD, is_essential=False)
    test_db_session.add_all([c_budget, c_lazer, c_assin])
    await test_db_session.flush()

    def tx(pid, d, desc, amt, cat):
        return Transaction(
            account_id=bank.id, pluggy_transaction_id=pid, date=_dt(d), description=desc,
            amount=Decimal(amt), type=TransactionType.EXPENSE, status=TransactionStatus.POSTED,
            category_id=cat.id, context=FinancialContext.HOUSEHOLD,
        )

    txs = [
        # Orçamento: 800 > 500
        tx("al-budget", cur.replace(day=2), "Aluguel", "-800.00", c_budget),
        # Assinatura: 59.90 atual vs 39.90 em 2 meses anteriores => aumento de 20
        tx("al-net-cur", cur.replace(day=3), "NETFLIX.COM", "-59.90", c_assin),
        tx("al-net-p1", _add_months(cur, -1).replace(day=3), "NETFLIX.COM", "-39.90", c_assin),
        tx("al-net-p2", _add_months(cur, -2).replace(day=3), "NETFLIX.COM", "-39.90", c_assin),
        # Gasto atípico: Lazer 600 atual vs 100/mês nos 3 meses anteriores
        tx("al-lazer-cur", cur.replace(day=4), "Viagem fim de semana", "-600.00", c_lazer),
    ]
    for i in (1, 2, 3):
        txs.append(tx(f"al-lazer-p{i}", _add_months(cur, -i).replace(day=4), f"Cinema {i}", "-100.00", c_lazer))
    test_db_session.add_all(txs)

    # Fatura vencida há 2 dias com 400 em aberto
    test_db_session.add(
        Bill(
            account_id=credit.id, pluggy_bill_id="bill-overdue-test",
            due_date=_dt(today - __import__("datetime").timedelta(days=2)),
            total_amount=Decimal("500.00"), paid_amount=Decimal("100.00"), status="OPEN",
        )
    )
    await test_db_session.commit()

    headers = await _admin_headers(async_client)
    resp = await async_client.get("/api/v1/analysis/alerts", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    by_type = {}
    for a in body["alerts"]:
        by_type.setdefault(a["type"], []).append(a)
    assert "CATEGORY_OVER_BUDGET" in by_type
    assert Decimal(by_type["CATEGORY_OVER_BUDGET"][0]["amount"]) == Decimal("300.00")
    assert "SUBSCRIPTION_INCREASE" in by_type
    assert Decimal(by_type["SUBSCRIPTION_INCREASE"][0]["amount"]) == Decimal("20.00")
    assert "ATYPICAL_SPENDING" in by_type
    assert by_type["ATYPICAL_SPENDING"][0]["reference"] == "Lazer"
    assert "OVERDUE_BILL" in by_type
    assert Decimal(by_type["OVERDUE_BILL"][0]["amount"]) == Decimal("400.00")
    assert body["counts_by_type"]["OVERDUE_BILL"] == 1


@pytest.mark.asyncio
async def test_monthly_closing_builds_telegram_text(
    async_client: AsyncClient, test_db_session: AsyncSession, create_test_users
):
    """Valida geração do resumo de fechamento mensal formatado para Telegram e rejeição de mês futuro (422)."""
    admin, conn, bank, hidden, credit, inv_acc = await _seed_base(test_db_session, create_test_users)
    today = date.today()
    prev = _add_months(_month_start(today), -1)

    test_db_session.add_all(
        [
            Transaction(
                account_id=bank.id, pluggy_transaction_id="mc-inc", date=_dt(prev.replace(day=5)),
                description="Salário", amount=Decimal("5000.00"), type=TransactionType.INCOME,
                status=TransactionStatus.POSTED, context=FinancialContext.HOUSEHOLD,
            ),
            Transaction(
                account_id=bank.id, pluggy_transaction_id="mc-exp", date=_dt(prev.replace(day=6)),
                description="Moradia", amount=Decimal("-4500.00"), type=TransactionType.EXPENSE,
                status=TransactionStatus.POSTED, context=FinancialContext.HOUSEHOLD,
            ),
            WealthSnapshot(
                snapshot_date=prev, cash_balance=Decimal("6000.00"), investment_balance=Decimal("7000.00"),
                credit_card_debt=Decimal("800.00"), net_worth=Decimal("12200.00"),
                household_net_worth=Decimal("12200.00"), personal_net_worth=Decimal("0.00"),
            ),
        ]
    )
    await test_db_session.commit()

    headers = await _admin_headers(async_client)
    resp = await async_client.get(f"/api/v1/analysis/monthly-closing?month={_month_str(prev)}", headers=headers)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["month"] == _month_str(prev)
    assert body["is_partial"] is False
    assert Decimal(body["income"]) == Decimal("5000.00")
    assert Decimal(body["expenses"]) == Decimal("4500.00")
    assert body["savings_rate_pct"] == 10.0
    assert Decimal(body["net_worth_end"]) == Decimal("12200.00")
    assert body["send_enabled"] is False
    assert 1 <= len(body["highlights"]) <= 3
    assert "FECHAMENTO MENSAL" in body["telegram_text"]
    assert "Taxa de poupança: 10,0%" in body["telegram_text"]
    assert "Ação para o próximo mês" in body["telegram_text"]
    assert "poupança acima de 20%" in body["action"]

    # Mês futuro é rejeitado
    future = _add_months(_month_start(today), 1)
    bad = await async_client.get(f"/api/v1/analysis/monthly-closing?month={_month_str(future)}", headers=headers)
    assert bad.status_code == 422
