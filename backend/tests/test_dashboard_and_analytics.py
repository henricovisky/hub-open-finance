"""
Testes integrados dos endpoints de Dashboard, Analytics, Pulso Semanal e Briefing Hermes:
- Métricas consolidadas e médias móveis de 3 meses (/dashboard/overview)
- Agrupamento por categoria e variação percentual (/dashboard/categories)
- Controle RBAC na categorização de transações (/transactions/{id})
- Pulso semanal por escopo e limitação pelo saldo líquido real (/dashboard/weekly-pulse)
- Briefing automatizado do Hermes com YoY, lembretes recorrentes e exclusões (/dashboard/hermes-briefing)
"""

import uuid
from datetime import datetime, timezone
from decimal import Decimal
import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from app.core.security import hash_password
from app.models.base import FinancialContext, UserRole
from app.models.connection import ConnectionStatus, FinancialConnection
from app.models.finance import Account, AccountType, Category, Transaction, TransactionStatus, TransactionType
from app.models.investment import Bill, WealthSnapshot
from app.models.user import AccountPermission, User


@pytest.mark.asyncio
async def test_dashboard_overview_metrics_and_moving_averages(
    async_client: AsyncClient,
    test_db_session: AsyncSession,
):
    """
    Valida o cálculo dos indicadores essenciais do Dashboard:
    - Saldo líquido disponível
    - Receitas e despesas do mês corrente
    - Exclusão de transferências internas e despesas marcadas como ignoradas
    - Média móvel dos 3 meses anteriores
    - Dívida de fatura de cartão em aberto
    """
    admin = User(
        email="admin_dash@example.com",
        password_hash=hash_password("password123"),
        name="Admin Dash",
        role=UserRole.ADMIN,
        is_active=True,
    )
    test_db_session.add(admin)
    await test_db_session.flush()

    conn = FinancialConnection(
        owner_user_id=admin.id,
        pluggy_item_id="item-dash-01",
        connector_id=1,
        institution_name="Banco Principal",
        status=ConnectionStatus.CONNECTED,
    )
    test_db_session.add(conn)
    await test_db_session.flush()

    # Conta Corrente com R$ 10.000 de saldo
    acc = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-dash-01",
        name="Conta Principal",
        type=AccountType.BANK,
        current_balance=Decimal("10000.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
    )
    test_db_session.add(acc)
    await test_db_session.flush()

    # Mês atual (ano e mês dinâmicos)
    now = datetime.now(timezone.utc)
    curr_date = datetime(now.year, now.month, 10, 12, 0, 0, tzinfo=timezone.utc)

    # Transações do Mês Atual
    tx_salario = Transaction(
        account_id=acc.id,
        pluggy_transaction_id="tx-salario-curr",
        date=curr_date,
        description="Salário",
        amount=Decimal("8000.00"),
        type=TransactionType.INCOME,
        status=TransactionStatus.POSTED,
        context=FinancialContext.HOUSEHOLD,
    )
    tx_mercado = Transaction(
        account_id=acc.id,
        pluggy_transaction_id="tx-mercado-curr",
        date=curr_date,
        description="Supermercado",
        amount=Decimal("2500.00"),
        type=TransactionType.EXPENSE,
        status=TransactionStatus.POSTED,
        context=FinancialContext.HOUSEHOLD,
    )
    # Transferência interna (deve ser ignorada no total de receitas/despesas)
    tx_transfer = Transaction(
        account_id=acc.id,
        pluggy_transaction_id="tx-transf-curr",
        date=curr_date,
        description="Transferência Poupança",
        amount=Decimal("1000.00"),
        type=TransactionType.TRANSFER,
        is_internal_transfer=True,
        status=TransactionStatus.POSTED,
        context=FinancialContext.HOUSEHOLD,
    )
    # Despesa desconsiderada em analytics
    tx_ignored = Transaction(
        account_id=acc.id,
        pluggy_transaction_id="tx-ignored-curr",
        date=curr_date,
        description="Reembolso de Terceiro",
        amount=Decimal("500.00"),
        type=TransactionType.EXPENSE,
        is_ignored_in_analytics=True,
        status=TransactionStatus.POSTED,
        context=FinancialContext.HOUSEHOLD,
    )

    # Transações dos 3 Meses Anteriores para formar média
    prev_txs = []
    for m_back in [1, 2, 3]:
        prev_m = now.month - m_back
        prev_y = now.year
        while prev_m <= 0:
            prev_m += 12
            prev_y -= 1
        p_dt = datetime(prev_y, prev_m, 15, 10, 0, 0, tzinfo=timezone.utc)
        prev_txs.append(
            Transaction(
                account_id=acc.id,
                pluggy_transaction_id=f"tx-inc-{m_back}",
                date=p_dt,
                description=f"Salário Mês -{m_back}",
                amount=Decimal("6000.00"),
                type=TransactionType.INCOME,
                context=FinancialContext.HOUSEHOLD,
            )
        )
        prev_txs.append(
            Transaction(
                account_id=acc.id,
                pluggy_transaction_id=f"tx-exp-{m_back}",
                date=p_dt,
                description=f"Gastos Mês -{m_back}",
                amount=Decimal("3000.00"),
                type=TransactionType.EXPENSE,
                context=FinancialContext.HOUSEHOLD,
            )
        )

    # Fatura de Cartão Aberta
    bill = Bill(
        account_id=acc.id,
        pluggy_bill_id="bill-dash-01",
        due_date=curr_date,
        total_amount=Decimal("1800.00"),
        paid_amount=Decimal("300.00"),  # Aberto restante: 1500.00
        status="OPEN",
    )

    test_db_session.add_all([tx_salario, tx_mercado, tx_transfer, tx_ignored, bill] + prev_txs)
    await test_db_session.commit()

    # Login como Admin
    login_resp = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "admin_dash@example.com", "password": "password123"},
    )
    assert login_resp.status_code == 200
    token = login_resp.json()["access_token"]

    # Consulta Dashboard Overview
    overview_resp = await async_client.get(
        "/api/v1/dashboard/overview",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert overview_resp.status_code == 200
    data = overview_resp.json()

    assert Decimal(str(data["liquid_balance"])) == Decimal("10000.00")
    assert Decimal(str(data["monthly_income"])) == Decimal("8000.00")
    assert Decimal(str(data["monthly_expenses"])) == Decimal("2500.00")
    assert Decimal(str(data["monthly_net"])) == Decimal("5500.00")  # 8000 - 2500
    assert Decimal(str(data["pending_bills_amount"])) == Decimal("1500.00")  # 1800 - 300
    assert Decimal(str(data["three_month_avg_income"])) == Decimal("6000.00")  # 18000 / 3
    assert Decimal(str(data["three_month_avg_expenses"])) == Decimal("3000.00")  # 9000 / 3


@pytest.mark.asyncio
async def test_dashboard_categories_and_variation_vs_average(
    async_client: AsyncClient,
    test_db_session: AsyncSession,
):
    """Valida o agrupamento de despesas por categoria e comparação percentual contra média móvel."""
    admin = User(
        email="admin_cat@example.com",
        password_hash=hash_password("password123"),
        name="Admin Cat",
        role=UserRole.ADMIN,
        is_active=True,
    )
    test_db_session.add(admin)
    await test_db_session.flush()

    conn = FinancialConnection(
        owner_user_id=admin.id,
        pluggy_item_id="item-cat-01",
        connector_id=1,
        institution_name="Banco Categorias",
        status=ConnectionStatus.CONNECTED,
    )
    test_db_session.add(conn)
    await test_db_session.flush()

    acc = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-cat-01",
        name="Conta Cartão",
        type=AccountType.CREDIT,
        current_balance=Decimal("0.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
    )
    cat_mercado = Category(id=uuid.uuid4(), name="Alimentação", context=FinancialContext.HOUSEHOLD, color="#10B981")
    cat_transporte = Category(id=uuid.uuid4(), name="Transporte", context=FinancialContext.HOUSEHOLD, color="#3B82F6")
    test_db_session.add_all([acc, cat_mercado, cat_transporte])
    await test_db_session.flush()

    now = datetime.now(timezone.utc)
    curr_dt = datetime(now.year, now.month, 12, 10, 0, 0, tzinfo=timezone.utc)

    # Transação do mês atual: Alimentação = R$ 1200, Transporte = R$ 400
    tx1 = Transaction(
        account_id=acc.id,
        pluggy_transaction_id="tx-cat-curr-1",
        date=curr_dt,
        description="Supermercado ABC",
        amount=Decimal("1200.00"),
        type=TransactionType.EXPENSE,
        category_id=cat_mercado.id,
        context=FinancialContext.HOUSEHOLD,
    )
    tx2 = Transaction(
        account_id=acc.id,
        pluggy_transaction_id="tx-cat-curr-2",
        date=curr_dt,
        description="Combustível Posto",
        amount=Decimal("400.00"),
        type=TransactionType.EXPENSE,
        category_id=cat_transporte.id,
        context=FinancialContext.HOUSEHOLD,
    )

    # Média histórica anterior (Alimentação média = R$ 1000/mês, ou seja R$ 3000 nos 3 meses)
    hist_txs = []
    for m in [1, 2, 3]:
        prev_m = now.month - m
        prev_y = now.year
        while prev_m <= 0:
            prev_m += 12
            prev_y -= 1
        h_dt = datetime(prev_y, prev_m, 10, 0, 0, 0, tzinfo=timezone.utc)
        hist_txs.append(
            Transaction(
                account_id=acc.id,
                pluggy_transaction_id=f"tx-hist-{m}",
                date=h_dt,
                description="Mercado Passado",
                amount=Decimal("1000.00"),
                type=TransactionType.EXPENSE,
                category_id=cat_mercado.id,
                context=FinancialContext.HOUSEHOLD,
            )
        )

    test_db_session.add_all([tx1, tx2] + hist_txs)
    await test_db_session.commit()

    # Login
    login_resp = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "admin_cat@example.com", "password": "password123"},
    )
    token = login_resp.json()["access_token"]

    # Consulta categorias
    resp = await async_client.get(
        "/api/v1/dashboard/categories",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    items = resp.json()
    assert len(items) == 2

    # Primeira categoria deve ser Alimentação (R$ 1200)
    food_item = next(i for i in items if i["category_name"] == "Alimentação")
    assert Decimal(str(food_item["total_amount"])) == Decimal("1200.00")
    assert Decimal(str(food_item["three_month_avg"])) == Decimal("1000.00")
    # Variação esperada: (1200 - 1000) / 1000 * 100 = +20.0%
    assert Decimal(str(food_item["variation_vs_avg_pct"])) == Decimal("20.0")


@pytest.mark.asyncio
async def test_transaction_categorization_and_rbac(
    async_client: AsyncClient,
    test_db_session: AsyncSession,
):
    """
    Testa PATCH /transactions/{id} com regras de RBAC:
    - Admin pode editar qualquer transação.
    - Membro pode editar transações de contas onde can_categorize=True.
    - Membro recebe 403 Forbidden se can_categorize=False.
    """
    admin = User(
        email="admin_tx@example.com",
        password_hash=hash_password("password123"),
        name="Admin TX",
        role=UserRole.ADMIN,
        is_active=True,
    )
    member = User(
        email="member_tx@example.com",
        password_hash=hash_password("password123"),
        name="Member TX",
        role=UserRole.MEMBER,
        is_active=True,
    )
    test_db_session.add_all([admin, member])
    await test_db_session.flush()

    conn = FinancialConnection(
        owner_user_id=admin.id,
        pluggy_item_id="item-tx-rbac",
        connector_id=1,
        institution_name="Banco RBAC",
        status=ConnectionStatus.CONNECTED,
    )
    test_db_session.add(conn)
    await test_db_session.flush()

    # Conta 1: Membro pode visualizar e categorizar
    acc_allowed = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-allowed",
        name="Conta Casa",
        type=AccountType.BANK,
        current_balance=Decimal("1000.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
    )
    # Conta 2: Membro apenas visualiza, NÃO pode categorizar
    acc_readonly = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-readonly",
        name="Conta Somente Leitura",
        type=AccountType.BANK,
        current_balance=Decimal("500.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
    )
    test_db_session.add_all([acc_allowed, acc_readonly])
    await test_db_session.flush()

    test_db_session.add_all([
        AccountPermission(user_id=member.id, account_id=acc_allowed.id, can_view=True, can_categorize=True),
        AccountPermission(user_id=member.id, account_id=acc_readonly.id, can_view=True, can_categorize=False),
    ])

    cat = Category(id=uuid.uuid4(), name="Lazer", context=FinancialContext.HOUSEHOLD)
    test_db_session.add(cat)
    await test_db_session.flush()

    tx1 = Transaction(
        account_id=acc_allowed.id,
        pluggy_transaction_id="tx-editable-01",
        date=datetime.now(timezone.utc),
        description="Cinema",
        amount=Decimal("50.00"),
        type=TransactionType.EXPENSE,
        context=FinancialContext.HOUSEHOLD,
    )
    tx2 = Transaction(
        account_id=acc_readonly.id,
        pluggy_transaction_id="tx-readonly-01",
        date=datetime.now(timezone.utc),
        description="Livro",
        amount=Decimal("80.00"),
        type=TransactionType.EXPENSE,
        context=FinancialContext.HOUSEHOLD,
    )
    test_db_session.add_all([tx1, tx2])
    await test_db_session.commit()

    # Login como Membro
    login_resp = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "member_tx@example.com", "password": "password123"},
    )
    member_token = login_resp.json()["access_token"]

    # 1. Membro atualiza tx1 na conta com permissão de categorização -> 200 OK
    patch_ok = await async_client.patch(
        f"/api/v1/transactions/{tx1.id}",
        headers={"Authorization": f"Bearer {member_token}"},
        json={"category_id": str(cat.id)},
    )
    assert patch_ok.status_code == 200
    assert patch_ok.json()["category_id"] == str(cat.id)

    # 2. Membro tenta atualizar tx2 na conta somente leitura -> 403 Forbidden!
    patch_forbidden = await async_client.patch(
        f"/api/v1/transactions/{tx2.id}",
        headers={"Authorization": f"Bearer {member_token}"},
        json={"category_id": str(cat.id)},
    )
    assert patch_forbidden.status_code == 403


@pytest.mark.asyncio
async def test_dashboard_weekly_pulse_day_to_day_scope(
    async_client: AsyncClient,
    test_db_session: AsyncSession,
):
    """
    Valida o endpoint /dashboard/weekly-pulse:
    - Separa gastos do dia a dia (scope=day_to_day) de contas fixas (Moradia)
    - Calcula gasto da semana ativa, teto semanal e breakdown de 7 dias
    """
    admin = User(
        email="admin_weekly@example.com",
        password_hash=hash_password("password123"),
        name="Admin Weekly",
        role=UserRole.ADMIN,
        is_active=True,
    )
    test_db_session.add(admin)
    await test_db_session.flush()

    conn = FinancialConnection(
        owner_user_id=admin.id,
        pluggy_item_id="item-weekly-01",
        connector_id=1,
        institution_name="Nubank",
        status=ConnectionStatus.CONNECTED,
    )
    test_db_session.add(conn)
    await test_db_session.flush()

    acc = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-weekly-01",
        name="Nubank C/C",
        type=AccountType.BANK,
        current_balance=Decimal("2500.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
    )
    cat_moradia = Category(
        id=uuid.uuid4(),
        name="🏠 Moradia",
        context=FinancialContext.HOUSEHOLD,
        is_essential=True,
        budget_amount=Decimal("1800.00"),
    )
    cat_alimentacao = Category(
        id=uuid.uuid4(),
        name="🛒 Alimentação",
        context=FinancialContext.HOUSEHOLD,
        is_essential=True,
        budget_amount=Decimal("866.00"),  # ~200/semana
    )
    test_db_session.add_all([acc, cat_moradia, cat_alimentacao])
    await test_db_session.flush()

    now = datetime.now(timezone.utc)
    tx_aluguel = Transaction(
        account_id=acc.id,
        pluggy_transaction_id="tx-weekly-aluguel",
        date=now,
        description="Aluguel",
        amount=Decimal("1800.00"),
        type=TransactionType.EXPENSE,
        category_id=cat_moradia.id,
        context=FinancialContext.HOUSEHOLD,
    )
    tx_mercado = Transaction(
        account_id=acc.id,
        pluggy_transaction_id="tx-weekly-mercado",
        date=now,
        description="Supermercado Dia",
        amount=Decimal("120.00"),
        type=TransactionType.EXPENSE,
        category_id=cat_alimentacao.id,
        context=FinancialContext.HOUSEHOLD,
    )
    test_db_session.add_all([tx_aluguel, tx_mercado])
    await test_db_session.commit()

    login_resp = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "admin_weekly@example.com", "password": "password123"},
    )
    token = login_resp.json()["access_token"]

    # Escopo day_to_day exclui Moradia (1800) e mantém Alimentação (120)
    resp = await async_client.get(
        "/api/v1/dashboard/weekly-pulse?scope=day_to_day",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["scope"] == "day_to_day"
    assert Decimal(str(data["spent_this_week"])) == Decimal("120.00")
    assert len(data["daily_breakdown"]) == 7
    assert len(data["recent_weeks"]) == 4
    assert data["top_categories"][0]["name"] == "🛒 Alimentação"

    # Escopo all inclui Moradia + Alimentação (1920)
    resp_all = await async_client.get(
        "/api/v1/dashboard/weekly-pulse?scope=all",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp_all.status_code == 200
    assert Decimal(str(resp_all.json()["spent_this_week"])) == Decimal("1920.00")


@pytest.mark.asyncio
async def test_hermes_briefing_with_yoy_and_recurring_reminders(
    async_client: AsyncClient,
    test_db_session: AsyncSession,
    monkeypatch,
):
    """
    Valida o endpoint /dashboard/hermes-briefing:
    - Autenticação via header X-Hermes-Token
    - Comparação YoY (mesmo mês do ano anterior)
    - Auto-detecção de pagamento recorrente presente nos últimos meses e ainda não pago no mês atual
    """
    from app.core.config import settings

    monkeypatch.setattr(settings, "HERMES_API_TOKEN", "test-hermes-secret-123")

    admin = User(
        email="admin_hermes@example.com",
        password_hash=hash_password("password123"),
        name="Admin Hermes",
        role=UserRole.ADMIN,
        is_active=True,
    )
    test_db_session.add(admin)
    await test_db_session.flush()

    conn = FinancialConnection(
        owner_user_id=admin.id,
        pluggy_item_id="item-hermes-01",
        connector_id=1,
        institution_name="Nubank",
        status=ConnectionStatus.CONNECTED,
    )
    test_db_session.add(conn)
    await test_db_session.flush()

    acc = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-hermes-01",
        name="Nubank C/C",
        type=AccountType.BANK,
        current_balance=Decimal("4000.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
    )
    test_db_session.add(acc)
    await test_db_session.flush()

    now = datetime.now(timezone.utc)
    # Gasto do mesmo mês no ano anterior (YoY)
    yoy_dt = datetime(now.year - 1, now.month, 10, 12, 0, 0, tzinfo=timezone.utc)
    tx_yoy = Transaction(
        account_id=acc.id,
        pluggy_transaction_id="tx-hermes-yoy",
        date=yoy_dt,
        description="Gastos Ano Passado",
        amount=Decimal("2000.00"),
        type=TransactionType.EXPENSE,
        context=FinancialContext.HOUSEHOLD,
    )

    # Recorrente (Internet Fibra) paga nos últimos 2 meses, mas ainda não paga neste mês
    rec_txs = []
    for m_back in [1, 2]:
        pm = now.month - m_back
        py = now.year
        while pm <= 0:
            pm += 12
            py -= 1
        rec_day = min(now.day + 2, 28)
        rec_txs.append(
            Transaction(
                account_id=acc.id,
                pluggy_transaction_id=f"tx-hermes-net-{m_back}",
                date=datetime(py, pm, rec_day, 10, 0, 0, tzinfo=timezone.utc),
                description="Internet Fibra Mensal",
                amount=Decimal("120.00"),
                type=TransactionType.EXPENSE,
                context=FinancialContext.HOUSEHOLD,
            )
        )

    # Adiciona categoria para testar exclusão em recorrentes
    cat_mercado = Category(name="Supermercado", context=FinancialContext.HOUSEHOLD, icon="cart", color="#ff0000")
    test_db_session.add(cat_mercado)
    await test_db_session.flush()

    # Recorrente falso-positivo (Supermercado) - deve ser filtrado pela categoria
    rec_txs_mercado = []
    for m_back in [1, 2]:
        pm = now.month - m_back
        py = now.year
        while pm <= 0:
            pm += 12
            py -= 1
        rec_day = min(now.day + 2, 28)
        rec_txs_mercado.append(
            Transaction(
                account_id=acc.id,
                category_id=cat_mercado.id,
                pluggy_transaction_id=f"tx-hermes-mercado-{m_back}",
                date=datetime(py, pm, rec_day, 10, 0, 0, tzinfo=timezone.utc),
                description="Mercado Semanal Dia a Dia",
                amount=Decimal("150.00"),
                type=TransactionType.EXPENSE,
                context=FinancialContext.HOUSEHOLD,
            )
        )

    # Recorrente falso-positivo com valor instável (> 15% variação)
    rec_txs_instavel = []
    for m_back, amt in [(1, Decimal("100.00")), (2, Decimal("150.00"))]:
        pm = now.month - m_back
        py = now.year
        while pm <= 0:
            pm += 12
            py -= 1
        rec_day = min(now.day + 2, 28)
        rec_txs_instavel.append(
            Transaction(
                account_id=acc.id,
                pluggy_transaction_id=f"tx-hermes-instavel-{m_back}",
                date=datetime(py, pm, rec_day, 10, 0, 0, tzinfo=timezone.utc),
                description="Servico Variavel Freelance",
                amount=amt,
                type=TransactionType.EXPENSE,
                context=FinancialContext.HOUSEHOLD,
            )
        )

    test_db_session.add_all([tx_yoy] + rec_txs + rec_txs_mercado + rec_txs_instavel)
    await test_db_session.commit()

    resp = await async_client.get(
        "/api/v1/dashboard/hermes-briefing?lookahead_days=31",
        headers={"X-Hermes-Token": "test-hermes-secret-123"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["same_month_last_year"]["has_data"] is True
    assert data["same_month_last_year"]["is_comparable"] is True
    assert Decimal(str(data["same_month_last_year"]["expenses"])) == Decimal("2000.00")
    assert any("Internet Fibra" in r["title"] for r in data["recurring_reminders"])
    # Garante que falso-positivos de varejo e instáveis foram filtrados
    assert not any("Mercado" in r["title"] for r in data["recurring_reminders"])
    assert not any("Servico Variavel" in r["title"] for r in data["recurring_reminders"])
    assert "Briefing Financeiro" in data["compact_markdown"]


@pytest.mark.asyncio
async def test_dashboard_weekly_pulse_capped_by_liquid_balance(
    async_client: AsyncClient,
    test_db_session: AsyncSession,
):
    """
    Valida a regra de teto semanal dinâmico limitado pelo saldo real em conta:
    Quando liquid_balance = 57.51 e planned_weekly_target > 57.51:
    - remaining_this_week == 57.51
    - is_balance_capped is True
    - status == 'ATTENTION'
    """
    admin = User(
        email="admin_capped@example.com",
        password_hash=hash_password("password123"),
        name="Admin Capped",
        role=UserRole.ADMIN,
        is_active=True,
    )
    test_db_session.add(admin)
    await test_db_session.flush()

    conn = FinancialConnection(
        owner_user_id=admin.id,
        pluggy_item_id="item-capped-01",
        connector_id=1,
        institution_name="Nubank",
        status=ConnectionStatus.CONNECTED,
    )
    test_db_session.add(conn)
    await test_db_session.flush()

    acc = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-capped-01",
        name="Nubank C/C",
        type=AccountType.BANK,
        current_balance=Decimal("57.51"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
    )
    cat_alimentacao = Category(
        id=uuid.uuid4(),
        name="🛒 Alimentação",
        context=FinancialContext.HOUSEHOLD,
        is_essential=True,
        budget_amount=Decimal("1300.00"),
    )
    test_db_session.add_all([acc, cat_alimentacao])
    await test_db_session.commit()

    login_resp = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "admin_capped@example.com", "password": "password123"},
    )
    token = login_resp.json()["access_token"]

    resp = await async_client.get(
        "/api/v1/dashboard/weekly-pulse?scope=day_to_day",
        headers={"Authorization": f"Bearer {token}"},
    )
    assert resp.status_code == 200
    data = resp.json()

    assert Decimal(str(data["liquid_balance"])) == Decimal("57.51")
    assert Decimal(str(data["planned_weekly_target"])) > Decimal("57.51")
    assert Decimal(str(data["remaining_this_week"])) == Decimal("57.51")
    assert data["is_balance_capped"] is True
    assert data["status"] == "ATTENTION"
    assert "Limitado pelo saldo" in data["story_headline"]


@pytest.mark.asyncio
async def test_accounts_and_exclusions_with_hermes_token(
    async_client: AsyncClient,
    test_db_session: AsyncSession,
    monkeypatch,
):
    """
    Valida:
    1. Acesso a GET /api/v1/accounts e PATCH /api/v1/accounts/{id} via X-Hermes-Token.
    2. Filtragem por exclude_account_types e exclude_account_ids no /dashboard/hermes-briefing.
    3. Trava de sanidade de YoY (is_comparable=False quando despesa passada é irrisória).
    """
    from app.core.config import settings

    monkeypatch.setattr(settings, "HERMES_API_TOKEN", "hermes-accounts-token-456")

    admin = User(
        email="admin_accounts_hermes@example.com",
        password_hash=hash_password("password123"),
        name="Admin Accounts Hermes",
        role=UserRole.ADMIN,
        is_active=True,
    )
    test_db_session.add(admin)
    await test_db_session.flush()

    conn = FinancialConnection(
        owner_user_id=admin.id,
        pluggy_item_id="item-hermes-acc",
        connector_id=2,
        institution_name="Itaú",
        status=ConnectionStatus.CONNECTED,
    )
    test_db_session.add(conn)
    await test_db_session.flush()

    acc_bank = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-bank-1",
        name="Itaú C/C",
        type=AccountType.BANK,
        current_balance=Decimal("1500.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
    )
    acc_credit = Account(
        connection_id=conn.id,
        pluggy_account_id="acc-credit-1",
        name="Itaú Black",
        type=AccountType.CREDIT,
        current_balance=Decimal("0.00"),
        owner_context=FinancialContext.HOUSEHOLD,
        is_active=True,
    )
    test_db_session.add_all([acc_bank, acc_credit])
    await test_db_session.flush()

    now = datetime.now(timezone.utc)
    # Transação ínfima no mesmo mês ano passado (ex: 2.00) vs mês atual (ex: 1000.00)
    tx_tiny_yoy = Transaction(
        account_id=acc_bank.id,
        pluggy_transaction_id="tx-tiny-yoy",
        date=datetime(now.year - 1, now.month, 5, 12, 0, 0, tzinfo=timezone.utc),
        description="Bala",
        amount=Decimal("2.00"),
        type=TransactionType.EXPENSE,
        context=FinancialContext.HOUSEHOLD,
    )
    tx_credit = Transaction(
        account_id=acc_credit.id,
        pluggy_transaction_id="tx-credit-exp",
        date=now,
        description="Compra Cartao",
        amount=Decimal("350.00"),
        type=TransactionType.EXPENSE,
        context=FinancialContext.HOUSEHOLD,
    )
    test_db_session.add_all([tx_tiny_yoy, tx_credit])
    await test_db_session.commit()

    headers = {"X-Hermes-Token": "hermes-accounts-token-456"}

    # 1. GET /api/v1/accounts via Hermes token
    resp_accs = await async_client.get("/api/v1/accounts?include_hidden=true", headers=headers)
    assert resp_accs.status_code == 200
    acc_list = resp_accs.json()
    assert len(acc_list) >= 2
    assert any(a["id"] == str(acc_credit.id) for a in acc_list)

    # 2. PATCH /api/v1/accounts/{id} via Hermes token para ocultar conta
    resp_patch = await async_client.patch(
        f"/api/v1/accounts/{acc_credit.id}",
        json={"is_hidden": True},
        headers=headers,
    )
    assert resp_patch.status_code == 200
    assert resp_patch.json()["is_hidden"] is True

    # Reativa a conta para testar o parâmetro exclude_account_types no briefing
    await async_client.patch(
        f"/api/v1/accounts/{acc_credit.id}",
        json={"is_hidden": False},
        headers=headers,
    )

    # 3. GET /dashboard/hermes-briefing com exclusão de CREDIT
    resp_briefing = await async_client.get(
        "/api/v1/dashboard/hermes-briefing?exclude_account_types=CREDIT",
        headers=headers,
    )
    assert resp_briefing.status_code == 200
    briefing_data = resp_briefing.json()

    # Como tx_tiny_yoy é R$ 2,00 (menor que 500 e menor que 25% da média), is_comparable deve ser False
    assert briefing_data["same_month_last_year"]["has_data"] is True
    assert briefing_data["same_month_last_year"]["is_comparable"] is False
    assert "Mesmo mês ano passado" not in briefing_data["compact_markdown"]
    assert "Briefing Financeiro — Consolidado" in briefing_data["compact_markdown"]
