/**
 * @file Router.tsx
 * @description Definição central de rotas da aplicação, proteção de rotas autenticadas e redirecionamentos de compatibilidade.
 */
import { Routes, Route, Navigate } from 'react-router-dom';
import { AppShell } from '@/app/shell/AppShell';
import { LoginPage } from '@/features/auth/LoginPage';
import { DevComponentsCatalog } from '@/features/dev/DevComponentsCatalog';
import { OverviewPage } from '@/features/overview/OverviewPage';
import { CashflowPage } from '@/features/cashflow/CashflowPage';
import { TransactionsPage } from '@/features/transactions/TransactionsPage';
import { CardsPage } from '@/features/cards/CardsPage';
import { CategoriesPage } from '@/features/categories/CategoriesPage';
import { BudgetsPage } from '@/features/budgets/BudgetsPage';
import { GoalsPage } from '@/features/goals/GoalsPage';
import { AgendaPage } from '@/features/agenda/AgendaPage';
import { PortfolioPage } from '@/features/portfolio/PortfolioPage';
import { AdminPage } from '@/features/admin/AdminPage';
import { PermissionGate } from '@/components/ui/PermissionGate';
import { useAuth } from '@/app/providers/AuthProvider';

/**
 * Componente wrapper que exige sessão autenticada antes de renderizar o conteúdo filho.
 * Exibe spinner durante a verificação inicial e redireciona para /login caso não haja usuário ativo.
 */
function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { isAuthenticated, isLoading } = useAuth();

  if (isLoading) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-canvas">
        <div className="w-8 h-8 border-2 border-primary border-t-transparent rounded-full animate-spin" />
      </div>
    );
  }

  if (!isAuthenticated) {
    return <Navigate to="/login" replace />;
  }

  return <>{children}</>;
}

/**
 * Roteador principal da aplicação mapeando rotas públicas, rotas aninhadas no AppShell e fallback para a raiz.
 */
export function AppRouter() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />

      <Route
        path="/"
        element={
          <ProtectedRoute>
            <AppShell />
          </ProtectedRoute>
        }
      >
        <Route index element={<OverviewPage />} />
        <Route path="fluxo" element={<CashflowPage />} />
        <Route path="transacoes" element={<TransactionsPage />} />
        <Route path="cartoes" element={<CardsPage />} />
        <Route path="categorias" element={<CategoriesPage />} />
        {/* Alias em inglês redirecionado para manter compatibilidade de links */}
        <Route path="categories" element={<Navigate to="/categorias" replace />} />
        <Route path="orcamento" element={<BudgetsPage />} />
        <Route path="metas" element={<GoalsPage />} />
        <Route path="agenda" element={<AgendaPage />} />
        <Route path="patrimonio" element={<PortfolioPage />} />
        <Route
          path="admin"
          element={
            <PermissionGate requireAdmin>
              <AdminPage />
            </PermissionGate>
          }
        />
        {import.meta.env.DEV && <Route path="_dev/components" element={<DevComponentsCatalog />} />}
      </Route>

      <Route path="*" element={<Navigate to="/" replace />} />
    </Routes>
  );
}
