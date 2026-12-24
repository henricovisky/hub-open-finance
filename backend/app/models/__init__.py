"""
Pacote agregador dos modelos ORM SQLAlchemy do Hub Financeiro.

Importa e reexporta todas as entidades, mixins e enums para garantir que o
`Base.metadata` conheça todas as tabelas durante `create_all` e migrações Alembic.
"""

from app.models.base import Base, FinancialContext, TimestampMixin, UserRole
from app.models.connection import (
    ConnectionStatus,
    ConnectionSyncRun,
    FinancialConnection,
    SyncStatus,
    SyncTrigger,
    map_pluggy_status_to_internal,
)
from app.models.finance import (
    Account,
    AccountType,
    Card,
    Category,
    Transaction,
    TransactionStatus,
    TransactionType,
)
from app.models.investment import (
    AssetClass,
    Bill,
    BillStatus,
    Investment,
    InvestmentTransaction,
    WealthSnapshot,
    WealthSnapshotItem,
)
from app.models.user import (
    AccountPermission,
    AuditLog,
    FeaturePermission,
    User,
    UserSession,
)
from app.models.planning import (
    CategoryColor,
    Goal,
    GoalContribution,
    GoalContributionSource,
    GoalStatus,
    InsightState,
    RecurringRule,
    RecurringStatus,
    UserPreference,
)
from app.models.webhook import WebhookEvent, WebhookEventStatus

# Lista explícita de símbolos públicos expostos pelo pacote `app.models`
__all__ = [
    "Base",
    "TimestampMixin",
    "UserRole",
    "FinancialContext",
    "User",
    "UserSession",
    "AccountPermission",
    "FeaturePermission",
    "AuditLog",
    "FinancialConnection",
    "ConnectionSyncRun",
    "ConnectionStatus",
    "SyncTrigger",
    "SyncStatus",
    "map_pluggy_status_to_internal",
    "Account",
    "AccountType",
    "Card",
    "Category",
    "Transaction",
    "TransactionType",
    "TransactionStatus",
    "Bill",
    "BillStatus",
    "AssetClass",
    "Investment",
    "InvestmentTransaction",
    "WealthSnapshot",
    "WealthSnapshotItem",
    "WebhookEvent",
    "WebhookEventStatus",
    "Goal",
    "GoalStatus",
    "GoalContribution",
    "GoalContributionSource",
    "RecurringRule",
    "RecurringStatus",
    "UserPreference",
    "CategoryColor",
    "InsightState",
]
