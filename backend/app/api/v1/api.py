"""
Agregador principal de rotas da API v1.

Registra todos os sub-roteadores de domínio (autenticação, administração,
conexões Open Finance, contas, transações, faturas, cartões, investimentos,
patrimônio, análises, categorias, fluxo de caixa, dashboard e webhooks).
"""

from fastapi import APIRouter
from app.api.v1 import (
    accounts,
    admin,
    agenda,
    analysis,
    auth,
    bills,
    budgets,
    cards,
    cashflow,
    categories,
    connections,
    dashboard,
    goals,
    health,
    investments,
    transactions,
    wealth,
    webhooks,
)

# Instância agregada montada sob o prefixo /api/v1 em app/main.py
api_router = APIRouter()
api_router.include_router(health.router, tags=["health"])
api_router.include_router(auth.router)
api_router.include_router(admin.router)
api_router.include_router(connections.router)
api_router.include_router(accounts.router)
api_router.include_router(transactions.router)
api_router.include_router(bills.router)
api_router.include_router(cards.router)
api_router.include_router(investments.router)
api_router.include_router(wealth.router)
api_router.include_router(analysis.router)
api_router.include_router(categories.router)
api_router.include_router(budgets.router)
api_router.include_router(goals.router)
api_router.include_router(agenda.router)
api_router.include_router(cashflow.router)
api_router.include_router(dashboard.router)
api_router.include_router(webhooks.router)
