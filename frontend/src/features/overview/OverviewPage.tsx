/**
 * @fileoverview Página principal de Visão Geral (Modo Foco Visual).
 * Estrutura o resumo financeiro em 3 atos narrativos com divulgação progressiva:
 * 1) Pulso da Semana (gastos do dia a dia e saldo livre semanal),
 * 2) Visão do Mês vs. Média dos Últimos 3 Meses,
 * 3) Divisão por Categorias (Essenciais vs. Estilo de Vida), além de atalho para
 * gerenciamento de visibilidade de contas e últimos lançamentos sob demanda.
 */
import { useState, useMemo } from 'react';
import { useSearchParams, useNavigate } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/lib/api/client';
import { DataStatusBadge } from '@/components/ui/DataStatusBadge';
import { CategorySelector } from '@/components/ui/CategorySelector';
import { InsightBanner } from '@/components/ui/InsightBanner';
import { Modal } from '@/components/ui/Modal';
import { usePermissions } from '@/lib/permissions';
import {
  WeeklyDailyBars,
  WeeklyFourWeekTrend,
  MonthlyThreeMonthComparison,
} from '@/components/charts/WeeklyPulseCharts';
import { formatMoney, formatCompactMoney, maskCurrencyInText } from '@/lib/format';
import { formatDate } from '@/lib/dates';
import { useTheme } from '@/app/providers/ThemeProvider';
import {
  RefreshCw,
  CheckCircle2,
  AlertTriangle,
  AlertCircle,
  ArrowRight,
  ArrowDownLeft,
  ArrowUpRight,
  ChevronDown,
  ChevronUp,
  Download,
  Sparkles,
  CalendarDays,
  BarChart3,
  Layers,
  Wallet,
  SlidersHorizontal,
  Eye,
  EyeOff,
  X,
} from 'lucide-react';
import clsx from 'clsx';

/**
 * Exibe a pílula visual do status de ritmo semanal (No ritmo, Ritmo acelerado ou Acima do teto).
 */
function StatusPill({ status }: { status: 'ON_TRACK' | 'ATTENTION' | 'OVER' | string }) {
  if (status === 'OVER') {
    return (
      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold bg-danger-bg text-danger border border-danger/30">
        <AlertCircle className="w-3.5 h-3.5" />
        Acima do teto
      </span>
    );
  }
  if (status === 'ATTENTION') {
    return (
      <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold bg-warning-bg text-warning border border-warning/30">
        <AlertTriangle className="w-3.5 h-3.5" />
        Ritmo acelerado
      </span>
    );
  }
  return (
    <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-bold bg-income-bg text-income border border-income/30">
      <CheckCircle2 className="w-3.5 h-3.5" />
      No ritmo
    </span>
  );
}

/**
 * Rótulos amigáveis para os tipos de conta retornados pela API.
 */
const ACCOUNT_TYPE_LABELS: Record<string, string> = {
  BANK: 'Conta Corrente',
  CREDIT: 'Cartão de Crédito',
  INVESTMENT: 'Investimentos',
  OTHER: 'Outro',
};

/**
 * Rótulos amigáveis para os contextos de propriedade das contas.
 */
const CONTEXT_LABELS: Record<string, string> = {
  HOUSEHOLD: 'Casa',
  PERSONAL: 'Pessoal',
};

/**
 * Componente principal da página de Visão Geral.
 * Coordena consultas React Query para pulso semanal, métricas mensais, histórico de 4 meses,
 * categorias e modal rápido de visibilidade de contas.
 */
export function OverviewPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const { hideValues } = useTheme();
  const { isAdmin } = usePermissions();

  // Controla abertura do modal rápido de ocultar/exibir contas
  const [showAccountsModal, setShowAccountsModal] = useState(false);

  // Alertas determinísticos do planejador financeiro (Fase 1)
  const { data: alertsData } = useQuery<any>({
    queryKey: ['analysis-alerts'],
    queryFn: async () => {
      try {
        return await api.get<any>('/analysis/alerts');
      } catch {
        return null;
      }
    },
  });
  const activeAlerts: any[] = alertsData?.alerts || [];

  // Consulta de contas incluindo ocultas para o seletor rápido
  const { data: allAccounts = [], isLoading: isAccountsLoading } = useQuery<any[]>({
    queryKey: ['accounts', 'include-hidden'],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/accounts?include_hidden=true');
        return Array.isArray(res) ? res : (res?.data || []);
      } catch {
        return [];
      }
    },
  });

  // Contabiliza quantas contas estão ocultas para exibir o badge no botão "Contas"
  const hiddenCount = useMemo(() => {
    return allAccounts.filter((a: any) => a.is_hidden).length;
  }, [allAccounts]);

  // Mutação para alternar visibilidade da conta e invalidar todos os indicadores afetados
  const toggleAccountMutation = useMutation({
    mutationFn: async ({ accountId, is_hidden }: { accountId: string; is_hidden: boolean }) => {
      return api.patch(`/accounts/${accountId}`, { is_hidden });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['accounts'] });
      queryClient.invalidateQueries({ queryKey: ['weekly-pulse'] });
      queryClient.invalidateQueries({ queryKey: ['overview'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard-cashflow-4m'] });
      queryClient.invalidateQueries({ queryKey: ['categories-summary'] });
      queryClient.invalidateQueries({ queryKey: ['recent-transactions'] });
    },
  });

  const context = searchParams.get('context') || 'HOUSEHOLD';
  const period = searchParams.get('period') || '';

  // Controles leves de divulgação progressiva (sem sobrecarga na carga inicial)
  const [weeklyScope, setWeeklyScope] = useState<'day_to_day' | 'all'>('day_to_day');
  const [showWeeklyTx, setShowWeeklyTx] = useState(false);
  const [activeCategoryTab, setActiveCategoryTab] = useState<'ALL' | 'ESSENTIAL' | 'NON_ESSENTIAL'>('ALL');
  const [showAllCategories, setShowAllCategories] = useState(false);
  const [showRecentTx, setShowRecentTx] = useState(false);
  const [syncSuccessMsg, setSyncSuccessMsg] = useState<string | null>(null);

  // 1. Pulso Semanal (Ato 1 — Gastos do dia a dia)
  const { data: weeklyPulse, isLoading: isWeeklyLoading } = useQuery({
    queryKey: ['weekly-pulse', context, period, weeklyScope],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/dashboard/weekly-pulse', {
          context,
          period: period || undefined,
          scope: weeklyScope,
        });
        return res.data || res;
      } catch {
        return null;
      }
    },
  });

  // 2. Resumo do Mês vs Média dos Últimos 3 Meses (Ato 2)
  const { data: overviewData, isLoading: isOverviewLoading } = useQuery({
    queryKey: ['overview', context, period],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/dashboard/overview', {
          context,
          period: period || undefined,
        });
        return res.data || res;
      } catch {
        return null;
      }
    },
  });

  // 3. Série Mensal (Últimos 3 meses + Mês atual) para o gráfico de storytelling do Ato 2
  const { data: monthlyHistory = [], isLoading: isMonthlyHistoryLoading } = useQuery({
    queryKey: ['dashboard-cashflow-4m', context, period],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/dashboard/cashflow', {
          context,
          period: period || undefined,
          months: 4,
        });
        return Array.isArray(res) ? res : res.data || [];
      } catch {
        return [];
      }
    },
  });

  // 4. Resumo de Categorias com média de 3 meses (Ato 3)
  const { data: categoriesData = [], isLoading: isCategoriesLoading } = useQuery({
    queryKey: ['categories-summary', context, period],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/categories/summary', {
          context,
          period: period || undefined,
        });
        return Array.isArray(res) ? res : res.data || [];
      } catch {
        return [];
      }
    },
  });

  // 5. Transações recentes — carregadas apenas quando o usuário expande (divulgação progressiva)
  const { data: txData = [], isLoading: isTxLoading } = useQuery({
    queryKey: ['recent-transactions', context],
    enabled: showRecentTx,
    queryFn: async () => {
      try {
        const res = await api.get<any>('/transactions', { context, page_size: 20 });
        return res.results || res.data || res.items || (Array.isArray(res) ? res : []);
      } catch {
        return [];
      }
    },
  });

  // Sincronização 1-clique
  const syncMutation = useMutation({
    mutationFn: async () => api.post('/connections/sync-nubank'),
    onSuccess: (data: any) => {
      queryClient.invalidateQueries({ queryKey: ['weekly-pulse'] });
      queryClient.invalidateQueries({ queryKey: ['overview'] });
      queryClient.invalidateQueries({ queryKey: ['dashboard-cashflow-4m'] });
      queryClient.invalidateQueries({ queryKey: ['categories-summary'] });
      queryClient.invalidateQueries({ queryKey: ['recent-transactions'] });
      setSyncSuccessMsg(`Sincronizado! ${data?.records_read || 0} lançamentos verificados.`);
      setTimeout(() => setSyncSuccessMsg(null), 4000);
    },
  });

  // Seed de categorias padrão se vazio
  const seedCategoriesMutation = useMutation({
    mutationFn: async () => api.post('/categories/seed-defaults'),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['categories-summary'] });
      queryClient.invalidateQueries({ queryKey: ['overview'] });
      queryClient.invalidateQueries({ queryKey: ['weekly-pulse'] });
    },
  });

  // Map de categorias para o seletor inline
  const categoryMap = useMemo(() => {
    const map = new Map<string, any>();
    categoriesData.forEach((c: any) => map.set(c.id, c));
    return map;
  }, [categoriesData]);

  // Cálculos do Ato 1 (Pulso Semanal)
  const spentWeek = parseFloat(weeklyPulse?.spent_this_week || '0') || 0;
  const targetWeek = parseFloat(weeklyPulse?.weekly_target || '0') || 0;
  const plannedTargetWeek = parseFloat(weeklyPulse?.planned_weekly_target || '0') || targetWeek;
  const remainingWeek = parseFloat(weeklyPulse?.remaining_this_week || '0') || 0;
  const pctWeek = weeklyPulse?.pct_of_target ?? 0;
  const daysRemaining = weeklyPulse?.days_remaining_in_week ?? 0;
  const dailySafeAllowance =
    remainingWeek > 0 && daysRemaining > 0 ? remainingWeek / daysRemaining : 0;

  // Cálculos do Ato 2 (Mês vs Média 3 Meses)
  const monthlyIncome = parseFloat(overviewData?.monthly_income || '0') || 0;
  const monthlyExpenses = parseFloat(overviewData?.monthly_expenses || '0') || 0;
  const monthlyNet = parseFloat(overviewData?.monthly_net || '0') || 0;
  const avg3mExpenses = parseFloat(overviewData?.three_month_avg_expenses || '0') || 0;
  const liquidBalance = parseFloat(overviewData?.liquid_balance || '0') || 0;
  const totalBudget =
    parseFloat(overviewData?.total_budget || '0') ||
    categoriesData.reduce((acc: number, c: any) => acc + (parseFloat(c.budget_amount) || 0), 0);

  const monthElapsedPct = overviewData?.month_elapsed_pct ?? 50;
  const budgetUsedPct = totalBudget > 0 ? Math.min(200, (monthlyExpenses / totalBudget) * 100) : 0;
  const diffVs3mPct =
    avg3mExpenses > 0 ? ((monthlyExpenses - avg3mExpenses) / avg3mExpenses) * 100 : null;

  // Headline narrativa do Ato 2 (Mês vs 3 meses)
  const monthlyHeadline = useMemo(() => {
    if (isOverviewLoading) return 'Calculando o ritmo do seu mês...';
    if (monthlyExpenses === 0 && monthlyIncome === 0) {
      return 'Sem lançamentos registrados neste mês ainda.';
    }
    if (diffVs3mPct !== null) {
      if (diffVs3mPct <= -8) {
        return `Mês mais leve: você gastou ${Math.abs(diffVs3mPct).toFixed(0)}% abaixo da sua média dos últimos 3 meses.`;
      }
      if (diffVs3mPct >= 10) {
        return `Mês mais pesado: saídas ${diffVs3mPct.toFixed(0)}% acima da média dos últimos 3 meses.`;
      }
      return `Mês estável: gastos alinhados com a sua média dos últimos 3 meses (${diffVs3mPct >= 0 ? '+' : ''}${diffVs3mPct.toFixed(0)}%).`;
    }
    if (totalBudget > 0) {
      return `Você já usou ${budgetUsedPct.toFixed(0)}% do orçamento com ${monthElapsedPct.toFixed(0)}% do mês decorrido.`;
    }
    return `Resultado do mês em ${formatMoney(monthlyNet, hideValues)}.`;
  }, [
    isOverviewLoading,
    monthlyExpenses,
    monthlyIncome,
    diffVs3mPct,
    totalBudget,
    budgetUsedPct,
    monthElapsedPct,
    monthlyNet,
    hideValues,
  ]);

  // Cálculos do Ato 3 (Categorias)
  const essentialCategories = useMemo(
    () => categoriesData.filter((c: any) => c.is_essential),
    [categoriesData]
  );
  const nonEssentialCategories = useMemo(
    () => categoriesData.filter((c: any) => !c.is_essential),
    [categoriesData]
  );

  const essentialSpent = essentialCategories.reduce(
    (acc: number, c: any) => acc + (parseFloat(c.current_amount) || 0),
    0
  );
  const nonEssentialSpent = nonEssentialCategories.reduce(
    (acc: number, c: any) => acc + (parseFloat(c.current_amount) || 0),
    0
  );
  const totalCatSpent = essentialSpent + nonEssentialSpent;
  const pctEssential = totalCatSpent > 0 ? Math.round((essentialSpent / totalCatSpent) * 100) : 0;
  const pctNonEssential = totalCatSpent > 0 ? 100 - pctEssential : 0;

  const filteredCategories = useMemo(() => {
    const base =
      activeCategoryTab === 'ESSENTIAL'
        ? essentialCategories
        : activeCategoryTab === 'NON_ESSENTIAL'
        ? nonEssentialCategories
        : categoriesData;
    // Ordena por maior gasto real no mês para destacar o que importa primeiro
    return [...base].sort(
      (a, b) => (parseFloat(b.current_amount) || 0) - (parseFloat(a.current_amount) || 0)
    );
  }, [activeCategoryTab, essentialCategories, nonEssentialCategories, categoriesData]);

  const visibleCategories = showAllCategories
    ? filteredCategories
    : filteredCategories.slice(0, 5);

  /**
   * Exporta o resumo atual de categorias para arquivo CSV compatível com Excel (separador `;` e BOM UTF-8).
   */
  const exportCategoriesCSV = () => {
    const headers = ['Categoria', 'Tipo', 'Orçado', 'Gasto', 'Média 3m', 'Variação vs 3m (%)'];
    const rows = categoriesData.map((c: any) => [
      `"${(c.name || '').replace(/"/g, '""')}"`,
      c.is_essential ? 'Essencial' : 'Estilo de Vida',
      (parseFloat(c.budget_amount) || 0).toFixed(2).replace('.', ','),
      (parseFloat(c.current_amount) || 0).toFixed(2).replace('.', ','),
      (parseFloat(c.average_3m) || 0).toFixed(2).replace('.', ','),
      c.difference_percent !== null && c.difference_percent !== undefined
        ? String(c.difference_percent).replace('.', ',')
        : '',
    ]);
    const csv = 'data:text/csv;charset=utf-8,\uFEFF' + [headers.join(';'), ...rows.map((r: string[]) => r.join(';'))].join('\n');
    const link = document.createElement('a');
    link.setAttribute('href', encodeURI(csv));
    link.setAttribute('download', `resumo_financeiro_${new Date().toISOString().slice(0, 10)}.csv`);
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
  };

  return (
    <div className="max-w-5xl mx-auto space-y-6 pb-8">
      {/* Faixa de Cabeçalho Calma e Direta */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="text-xl sm:text-2xl font-bold text-text-primary tracking-tight">
              Seu Resumo Financeiro
            </h1>
            <DataStatusBadge asOf={overviewData?.as_of} isStale={overviewData?.has_stale_connections} />
          </div>
          <p className="text-xs text-text-muted flex items-center gap-2">
            <Wallet className="w-3.5 h-3.5 text-primary" />
            <span>
              Saldo em conta:{' '}
              <strong className="text-text-primary tabular-nums">
                {formatMoney(liquidBalance, hideValues)}
              </strong>
            </span>
          </p>
        </div>

        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setShowAccountsModal(true)}
            className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-xl bg-surface border border-border text-text-secondary hover:text-text-primary hover:bg-surface-2 transition-colors"
            title="Gerenciar visibilidade das contas"
          >
            <SlidersHorizontal className="w-3.5 h-3.5" />
            <span>
              Contas
              {hiddenCount > 0 && (
                <span className="ml-1 px-1.5 py-0.5 rounded-full text-[10px] font-bold bg-warning-bg text-warning border border-warning/30">
                  {hiddenCount} oculta{hiddenCount > 1 ? 's' : ''}
                </span>
              )}
            </span>
          </button>

          <button
            type="button"
            onClick={() => syncMutation.mutate()}
            disabled={syncMutation.isPending}
            className={clsx(
              'inline-flex items-center gap-1.5 px-3.5 py-2 text-xs font-semibold rounded-xl text-white transition-all shadow-subtle',
              syncMutation.isPending
                ? 'bg-primary/70 cursor-not-allowed'
                : 'bg-primary hover:bg-primary-hover active:scale-95'
            )}
          >
            <RefreshCw className={clsx('w-3.5 h-3.5', syncMutation.isPending && 'animate-spin')} />
            <span>{syncMutation.isPending ? 'Sincronizando...' : 'Sincronizar'}</span>
          </button>

          <button
            type="button"
            onClick={exportCategoriesCSV}
            className="inline-flex items-center gap-1.5 px-3 py-2 text-xs font-medium rounded-xl bg-surface border border-border text-text-secondary hover:text-text-primary hover:bg-surface-2 transition-colors"
            title="Exportar resumo de categorias em CSV"
          >
            <Download className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">CSV</span>
          </button>
        </div>
      </div>

      {syncSuccessMsg && (
        <div className="flex items-center gap-2 px-3.5 py-2.5 bg-income-bg text-income border border-income/30 rounded-xl text-xs font-semibold">
          <CheckCircle2 className="w-4 h-4 shrink-0" />
          <span>{syncSuccessMsg}</span>
        </div>
      )}

      {/* Onboarding direto quando nenhuma conta foi conectada ainda */}
      {!isAccountsLoading && allAccounts.length === 0 && isAdmin && (
        <InsightBanner
          severity="info"
          title="Nenhuma conta conectada ainda"
          message="Conecte sua primeira instituição financeira via Open Finance para acompanhar saldo, fluxo semanal e alertas automáticos."
          actionLabel="Conectar primeira instituição"
          onAction={() => navigate('/admin')}
        />
      )}

      {/* Alertas acionáveis de anomalias, orçamentos e vencimentos (mascarados em modo privacidade) */}
      {activeAlerts.length > 0 && (
        <div className="space-y-2">
          {activeAlerts.slice(0, 3).map((alert: any, idx: number) => (
            <InsightBanner
              key={`${alert.type}-${alert.reference || idx}`}
              severity={alert.severity === 'alta' ? 'danger' : alert.severity === 'media' ? 'warning' : 'info'}
              title={alert.title}
              message={maskCurrencyInText(alert.detail, hideValues)}
            />
          ))}
        </div>
      )}

      {/* ================================================================= */}
      {/* ATO 1 — PULSO DA SEMANA (GASTOS DO DIA A DIA)                     */}
      {/* ================================================================= */}
      <section
        aria-label="Pulso da Semana"
        className="bg-card border border-border rounded-2xl p-4 sm:p-6 shadow-card space-y-5"
      >
        {/* Topo do Ato 1: Rótulo + Toggle Dia a Dia / Tudo */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <span className="inline-flex items-center justify-center w-7 h-7 rounded-lg bg-primary-light text-primary">
              <CalendarDays className="w-4 h-4" />
            </span>
            <div>
              <p className="text-[11px] font-bold uppercase tracking-wider text-primary">
                1. Esta Semana ({weeklyPulse?.week_label || '7 dias'})
              </p>
              <h2 className="text-base sm:text-lg font-bold text-text-primary leading-snug">
                {isWeeklyLoading
                  ? 'Lendo seus gastos da semana...'
                  : maskCurrencyInText(
                      weeklyPulse?.story_headline || 'Acompanhamento semanal do seu dia a dia.',
                      hideValues
                    )}
              </h2>
            </div>
          </div>

          <div className="flex items-center gap-2 self-start sm:self-auto">
            {weeklyPulse?.status && <StatusPill status={weeklyPulse.status} />}
            <div className="inline-flex p-0.5 bg-surface-2 border border-border rounded-xl text-[11px] font-semibold">
              <button
                type="button"
                onClick={() => setWeeklyScope('day_to_day')}
                className={clsx(
                  'px-2.5 py-1 rounded-lg transition-colors',
                  weeklyScope === 'day_to_day'
                    ? 'bg-card text-text-primary shadow-subtle'
                    : 'text-text-muted hover:text-text-primary'
                )}
              >
                Dia a dia
              </button>
              <button
                type="button"
                onClick={() => setWeeklyScope('all')}
                className={clsx(
                  'px-2.5 py-1 rounded-lg transition-colors',
                  weeklyScope === 'all'
                    ? 'bg-card text-text-primary shadow-subtle'
                    : 'text-text-muted hover:text-text-primary'
                )}
              >
                Tudo
              </button>
            </div>
          </div>
        </div>

        {/* Bloco Hero de 3 Números Concretos (Offload de matemática mental) */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          {/* KPI 1: Livre na Semana */}
          <div className="p-4 rounded-xl bg-surface-2/70 border border-border/70 space-y-1">
            <span className="text-xs font-medium text-text-muted">
              {remainingWeek >= 0 ? 'Livre até domingo' : 'Passou do teto semanal'}
            </span>
            <p
              className={clsx(
                'text-2xl sm:text-3xl font-extrabold tabular-nums tracking-tight',
                remainingWeek < 0
                  ? 'text-danger'
                  : weeklyPulse?.status === 'ATTENTION'
                  ? 'text-warning'
                  : 'text-income'
              )}
            >
              {formatMoney(Math.abs(remainingWeek), hideValues)}
            </p>
            <p className="text-[11px] text-text-muted">
              {weeklyPulse?.is_balance_capped
                ? `Limitado pelo saldo · ≈ ${formatMoney(dailySafeAllowance, hideValues)}/dia`
                : remainingWeek > 0 && daysRemaining > 0
                ? `≈ ${formatMoney(dailySafeAllowance, hideValues)} por dia (${daysRemaining}d restantes)`
                : daysRemaining === 0
                ? 'Último dia da semana'
                : 'Recomeça na próxima segunda'}
            </p>
          </div>

          {/* KPI 2: Gasto nesta semana */}
          <div className="p-4 rounded-xl bg-surface-2/40 border border-border/60 space-y-1">
            <span className="text-xs font-medium text-text-muted">Gasto nesta semana</span>
            <p className="text-2xl font-bold text-text-primary tabular-nums">
              {formatMoney(spentWeek, hideValues)}
            </p>
            <div className="w-full h-2 bg-surface rounded-full overflow-hidden border border-border/40">
              <div
                className={clsx(
                  'h-full rounded-full transition-all duration-300',
                  weeklyPulse?.status === 'OVER'
                    ? 'bg-danger'
                    : weeklyPulse?.status === 'ATTENTION'
                    ? 'bg-warning'
                    : 'bg-income'
                )}
                style={{ width: `${Math.min(pctWeek, 100)}%` }}
              />
            </div>
            <p className="text-[11px] text-text-muted tabular-nums">
              {weeklyPulse?.is_balance_capped
                ? `Teto ajustado: ${formatMoney(targetWeek, hideValues)} (meta: ${formatMoney(plannedTargetWeek, hideValues)})`
                : targetWeek > 0
                ? `${pctWeek.toFixed(0)}% do teto de ${formatMoney(targetWeek, hideValues)}`
                : 'Sem teto definido ainda'}
            </p>
          </div>

          {/* KPI 3: Ritmo vs últimas 3 semanas */}
          <div className="p-4 rounded-xl bg-surface-2/40 border border-border/60 space-y-1">
            <span className="text-xs font-medium text-text-muted">Média das 3 sem. anteriores</span>
            <p className="text-2xl font-bold text-text-primary tabular-nums">
              {formatMoney(weeklyPulse?.avg_previous_weeks || 0, hideValues)}
            </p>
            <p className="text-[11px] text-text-muted">
              {weeklyPulse?.variation_vs_prev_weeks_pct !== null &&
              weeklyPulse?.variation_vs_prev_weeks_pct !== undefined ? (
                <span
                  className={clsx(
                    'font-semibold',
                    weeklyPulse.variation_vs_prev_weeks_pct > 10
                      ? 'text-danger'
                      : weeklyPulse.variation_vs_prev_weeks_pct < -10
                      ? 'text-income'
                      : 'text-text-secondary'
                  )}
                >
                  {weeklyPulse.variation_vs_prev_weeks_pct > 0 ? '+' : ''}
                  {weeklyPulse.variation_vs_prev_weeks_pct.toFixed(0)}% em relação às 3 anteriores
                </span>
              ) : (
                'Referência construída automaticamente'
              )}
            </p>
          </div>
        </div>

        {/* Gráficos Visuais da Semana (Lado a Lado, Zero Ruído) */}
        {weeklyPulse?.daily_breakdown && weeklyPulse.daily_breakdown.length > 0 && (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-1">
            <div className="p-3.5 rounded-xl bg-surface-2/30 border border-border/60">
              <div className="flex items-center justify-between mb-1">
                <span className="text-xs font-bold text-text-primary">Dia a dia (Seg–Dom)</span>
                <span className="text-[11px] text-text-muted">Hoje em destaque</span>
              </div>
              <WeeklyDailyBars
                days={weeklyPulse.daily_breakdown}
                dailyAllowance={targetWeek > 0 ? targetWeek / 7 : undefined}
                height="165px"
              />
            </div>

            <div className="p-3.5 rounded-xl bg-surface-2/30 border border-border/60">
              <div className="flex items-center justify-between mb-1">
                <span className="text-xs font-bold text-text-primary">Últimas 4 semanas</span>
                <span className="text-[11px] text-text-muted">Linha tracejada = teto</span>
              </div>
              <WeeklyFourWeekTrend
                weeks={weeklyPulse.recent_weeks || []}
                weeklyTarget={targetWeek}
                status={weeklyPulse.status}
                height="165px"
              />
            </div>
          </div>
        )}

        {/* Onde foi o dinheiro na semana (Top 3 pílulas + Detalhes sob demanda) */}
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 pt-2 border-t border-border/60">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold text-text-muted">Principais da semana:</span>
            {weeklyPulse?.top_categories && weeklyPulse.top_categories.length > 0 ? (
              weeklyPulse.top_categories.slice(0, 3).map((cat: any) => (
                <span
                  key={cat.name}
                  className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-surface-2 border border-border text-xs font-medium text-text-primary tabular-nums"
                >
                  <span>{cat.name}</span>
                  <strong className="text-primary">
                    {formatCompactMoney(cat.amount, hideValues)}
                  </strong>
                </span>
              ))
            ) : (
              <span className="text-xs text-text-muted">Nenhum gasto registrado nesta semana.</span>
            )}
          </div>

          {weeklyPulse?.top_transactions && weeklyPulse.top_transactions.length > 0 && (
            <button
              type="button"
              onClick={() => setShowWeeklyTx((prev) => !prev)}
              className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline self-start sm:self-auto shrink-0"
            >
              <span>{showWeeklyTx ? 'Ocultar gastos da semana' : 'Ver 5 maiores da semana'}</span>
              {showWeeklyTx ? <ChevronUp className="w-3.5 h-3.5" /> : <ChevronDown className="w-3.5 h-3.5" />}
            </button>
          )}
        </div>

        {/* Progressive Disclosure: 5 maiores gastos da semana */}
        {showWeeklyTx && weeklyPulse?.top_transactions && (
          <div className="divide-y divide-border/50 rounded-xl bg-surface-2/40 border border-border/60 px-3.5">
            {weeklyPulse.top_transactions.map((tx: any) => (
              <div key={tx.id} className="py-2.5 flex items-center justify-between gap-3 text-xs">
                <div className="min-w-0">
                  <p className="font-semibold text-text-primary truncate">{tx.description}</p>
                  <p className="text-[11px] text-text-muted">
                    {formatDate(tx.date)} · {tx.category_name}
                  </p>
                </div>
                <span className="font-bold text-text-primary tabular-nums shrink-0">
                  - {formatMoney(tx.amount, hideValues)}
                </span>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* ================================================================= */}
      {/* ATO 2 — O MÊS VS MÉDIA DOS ÚLTIMOS 3 MESES                        */}
      {/* ================================================================= */}
      <section
        aria-label="Visão Mensal e Comparação com os Últimos 3 Meses"
        className="bg-card border border-border rounded-2xl p-4 sm:p-6 shadow-card space-y-5"
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <span className="inline-flex items-center justify-center w-7 h-7 rounded-lg bg-surface-2 text-text-primary border border-border">
              <BarChart3 className="w-4 h-4 text-primary" />
            </span>
            <div>
              <p className="text-[11px] font-bold uppercase tracking-wider text-text-muted">
                2. Visão do Mês vs. Últimos 3 Meses
              </p>
              <h2 className="text-base sm:text-lg font-bold text-text-primary leading-snug">
                {monthlyHeadline}
              </h2>
            </div>
          </div>

          <button
            type="button"
            onClick={() => navigate('/fluxo')}
            className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline self-start sm:self-auto shrink-0"
          >
            <span>Fluxo detalhado</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>

        {/* 3 KPIs do Mês (Regra dos 3 blocos) */}
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
          {/* Gasto do Mês + Badge vs Média 3m */}
          <div className="p-4 rounded-xl bg-surface-2/40 border border-border/60 space-y-1">
            <div className="flex items-center justify-between gap-2">
              <span className="text-xs font-medium text-text-muted">Saídas do mês</span>
              {diffVs3mPct !== null && (
                <span
                  className={clsx(
                    'text-[10px] font-bold px-2 py-0.5 rounded-full',
                    diffVs3mPct > 10
                      ? 'bg-danger-bg text-danger'
                      : diffVs3mPct < -8
                      ? 'bg-income-bg text-income'
                      : 'bg-surface text-text-secondary border border-border'
                  )}
                >
                  {diffVs3mPct > 0 ? '+' : ''}
                  {diffVs3mPct.toFixed(0)}% vs 3m
                </span>
              )}
            </div>
            <p className="text-2xl font-bold text-text-primary tabular-nums">
              {formatMoney(monthlyExpenses, hideValues)}
            </p>
            <p className="text-[11px] text-text-muted tabular-nums">
              Média 3 meses: {formatMoney(avg3mExpenses, hideValues)}
            </p>
          </div>

          {/* Ritmo do Orçamento vs Tempo Decorrido */}
          <div className="p-4 rounded-xl bg-surface-2/40 border border-border/60 space-y-1.5">
            <div className="flex items-center justify-between">
              <span className="text-xs font-medium text-text-muted">Ritmo do orçamento</span>
              <span className="text-[11px] font-bold text-text-secondary tabular-nums">
                {monthElapsedPct.toFixed(0)}% do mês
              </span>
            </div>
            <p className="text-2xl font-bold text-text-primary tabular-nums">
              {totalBudget > 0 ? `${budgetUsedPct.toFixed(0)}%` : '—'}
            </p>
            {/* Barra com marcador vertical de "Hoje no mês" */}
            <div className="relative w-full h-2.5 bg-surface rounded-full overflow-visible border border-border/50">
              <div
                className={clsx(
                  'h-full rounded-full transition-all duration-300',
                  budgetUsedPct > 100
                    ? 'bg-danger'
                    : budgetUsedPct > monthElapsedPct + 12
                    ? 'bg-warning'
                    : 'bg-primary'
                )}
                style={{ width: `${Math.min(budgetUsedPct, 100)}%` }}
              />
              <div
                className="absolute -top-1 -bottom-1 w-0.5 bg-text-primary rounded-full"
                style={{ left: `${Math.min(Math.max(monthElapsedPct, 2), 98)}%` }}
                title={`Dia atual: ${monthElapsedPct.toFixed(0)}% do mês`}
              />
            </div>
            <p className="text-[11px] text-text-muted tabular-nums">
              Meta: {formatMoney(totalBudget, hideValues)} (traço = hoje)
            </p>
          </div>

          {/* Resultado Líquido do Mês */}
          <div className="p-4 rounded-xl bg-surface-2/40 border border-border/60 space-y-1">
            <span className="text-xs font-medium text-text-muted">Sobra do mês</span>
            <p
              className={clsx(
                'text-2xl font-bold tabular-nums',
                monthlyNet >= 0 ? 'text-income' : 'text-danger'
              )}
            >
              {monthlyNet >= 0 ? '+' : ''}
              {formatMoney(monthlyNet, hideValues)}
            </p>
            <p className="text-[11px] text-text-muted tabular-nums">
              Entradas: {formatMoney(monthlyIncome, hideValues)}
            </p>
          </div>
        </div>

        {/* Gráfico Comparativo: Últimos 3 Meses + Mês Atual */}
        <div className="p-3.5 rounded-xl bg-surface-2/30 border border-border/60">
          <div className="flex items-center justify-between mb-1">
            <span className="text-xs font-bold text-text-primary">
              Evolução de gastos: últimos 3 meses vs. mês atual
            </span>
            <span className="text-[11px] text-text-muted">Linha tracejada = média 3m</span>
          </div>
          {isMonthlyHistoryLoading ? (
            <div className="h-[200px] flex items-center justify-center text-xs text-text-muted animate-pulse">
              Carregando comparativo de 3 meses...
            </div>
          ) : monthlyHistory.length === 0 ? (
            <div className="h-[180px] flex items-center justify-center text-xs text-text-muted">
              Histórico mensal ainda sem dados suficientes.
            </div>
          ) : (
            <MonthlyThreeMonthComparison
              items={monthlyHistory}
              threeMonthAvg={avg3mExpenses}
              height="200px"
            />
          )}
        </div>
      </section>

      {/* ================================================================= */}
      {/* ATO 3 — DIVISÃO POR CATEGORIAS (MANTIDA, VISUAL E SOB DEMANDA)    */}
      {/* ================================================================= */}
      <section
        aria-label="Divisão por Categorias"
        className="bg-card border border-border rounded-2xl p-4 sm:p-6 shadow-card space-y-4"
      >
        <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
          <div className="flex items-center gap-2">
            <span className="inline-flex items-center justify-center w-7 h-7 rounded-lg bg-surface-2 text-primary border border-border">
              <Layers className="w-4 h-4" />
            </span>
            <div>
              <p className="text-[11px] font-bold uppercase tracking-wider text-text-muted">
                3. Onde Foi o Dinheiro no Mês
              </p>
              <h2 className="text-base sm:text-lg font-bold text-text-primary leading-snug">
                Divisão por categorias (vs. meta e média de 3 meses)
              </h2>
            </div>
          </div>

          {/* Filtro simples de 3 abas */}
          <div className="grid grid-cols-3 gap-1 bg-surface-2 border border-border p-1 rounded-xl text-xs font-semibold w-full sm:w-auto">
            <button
              type="button"
              onClick={() => setActiveCategoryTab('ALL')}
              className={clsx(
                'px-2.5 py-1 rounded-lg transition-colors text-center',
                activeCategoryTab === 'ALL'
                  ? 'bg-card text-text-primary shadow-subtle'
                  : 'text-text-muted hover:text-text-primary'
              )}
            >
              Todas ({categoriesData.length})
            </button>
            <button
              type="button"
              onClick={() => setActiveCategoryTab('ESSENTIAL')}
              className={clsx(
                'px-2.5 py-1 rounded-lg transition-colors text-center',
                activeCategoryTab === 'ESSENTIAL'
                  ? 'bg-card text-sky-500 shadow-subtle'
                  : 'text-text-muted hover:text-text-primary'
              )}
            >
              Essenciais
            </button>
            <button
              type="button"
              onClick={() => setActiveCategoryTab('NON_ESSENTIAL')}
              className={clsx(
                'px-2.5 py-1 rounded-lg transition-colors text-center',
                activeCategoryTab === 'NON_ESSENTIAL'
                  ? 'bg-card text-purple-500 shadow-subtle'
                  : 'text-text-muted hover:text-text-primary'
              )}
            >
              Estilo
            </button>
          </div>
        </div>

        {/* Barra Única de Equilíbrio Macro (Essenciais vs Estilo de Vida) */}
        {totalCatSpent > 0 && (
          <div className="space-y-1.5 p-3 rounded-xl bg-surface-2/40 border border-border/60">
            <div className="flex items-center justify-between text-xs">
              <span className="font-semibold text-sky-500 tabular-nums">
                Essenciais: {pctEssential}% ({formatMoney(essentialSpent, hideValues)})
              </span>
              <span className="font-semibold text-purple-500 tabular-nums">
                Estilo de Vida: {pctNonEssential}% ({formatMoney(nonEssentialSpent, hideValues)})
              </span>
            </div>
            <div className="w-full h-2.5 rounded-full overflow-hidden flex bg-surface">
              <div className="bg-sky-500 h-full transition-all duration-300" style={{ width: `${pctEssential}%` }} />
              <div className="bg-purple-500 h-full transition-all duration-300" style={{ width: `${pctNonEssential}%` }} />
            </div>
          </div>
        )}

        {/* Lista Visual de Categorias (Top 5 inicialmente, resto sob demanda) */}
        {isCategoriesLoading ? (
          <div className="py-10 text-center text-xs text-text-muted animate-pulse">
            Carregando categorias...
          </div>
        ) : filteredCategories.length === 0 ? (
          <div className="py-8 px-4 flex flex-col items-center text-center space-y-3 bg-surface-2/30 rounded-xl border border-dashed border-border">
            <Sparkles className="w-5 h-5 text-primary" />
            <p className="text-xs text-text-muted max-w-sm">
              Nenhuma categoria configurada ainda. Crie as categorias padrão em 1 clique.
            </p>
            <button
              type="button"
              onClick={() => seedCategoriesMutation.mutate()}
              disabled={seedCategoriesMutation.isPending}
              className="px-3.5 py-2 bg-primary text-white text-xs font-semibold rounded-xl hover:bg-primary-hover"
            >
              {seedCategoriesMutation.isPending ? 'Criando...' : 'Criar categorias padrão'}
            </button>
          </div>
        ) : (
          <div className="space-y-2.5">
            {visibleCategories.map((c: any) => {
              const budgetNum = parseFloat(c.budget_amount) || 0;
              const spentNum = parseFloat(c.current_amount) || 0;
              const avg3m = parseFloat(c.average_3m) || 0;
              const pctBudget = budgetNum > 0 ? (spentNum / budgetNum) * 100 : 0;
              const isOver = budgetNum > 0 && pctBudget > 100;
              const isClose = budgetNum > 0 && pctBudget >= 80 && !isOver;
              const diffPct = c.difference_percent;

              return (
                <div
                  key={c.id}
                  className="p-3.5 rounded-xl bg-surface-2/40 border border-border/60 space-y-2"
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex items-center gap-2 min-w-0">
                      <span className="font-bold text-sm text-text-primary truncate">{c.name}</span>
                      {diffPct !== null && diffPct !== undefined && avg3m > 0 && (
                        <span
                          className={clsx(
                            'text-[10px] font-semibold px-2 py-0.5 rounded-full tabular-nums',
                            diffPct > 15
                              ? 'bg-danger-bg text-danger'
                              : diffPct < -15
                              ? 'bg-income-bg text-income'
                              : 'bg-surface text-text-muted border border-border/60'
                          )}
                        >
                          {diffPct > 0 ? '+' : ''}
                          {diffPct.toFixed(0)}% vs 3m
                        </span>
                      )}
                    </div>

                    <div className="text-right tabular-nums text-xs">
                      <span className="font-extrabold text-sm text-text-primary">
                        {formatMoney(spentNum, hideValues)}
                      </span>
                      {budgetNum > 0 && (
                        <span className="text-text-muted ml-1">
                          / {formatMoney(budgetNum, hideValues)}
                        </span>
                      )}
                    </div>
                  </div>

                  {/* Barra de progresso limpa */}
                  <div className="w-full h-2 bg-surface rounded-full overflow-hidden border border-border/40">
                    <div
                      className={clsx(
                        'h-full rounded-full transition-all duration-300',
                        isOver
                          ? 'bg-danger'
                          : isClose
                          ? 'bg-warning'
                          : c.is_essential
                          ? 'bg-sky-500'
                          : 'bg-purple-500'
                      )}
                      style={{
                        width: `${
                          budgetNum > 0
                            ? Math.min(pctBudget, 100)
                            : totalCatSpent > 0
                            ? Math.min((spentNum / totalCatSpent) * 100, 100)
                            : 0
                        }%`,
                      }}
                    />
                  </div>
                </div>
              );
            })}

            {/* Botão de Divulgação Progressiva para ver todas as categorias */}
            <div className="flex items-center justify-between pt-1">
              {filteredCategories.length > 5 ? (
                <button
                  type="button"
                  onClick={() => setShowAllCategories((prev) => !prev)}
                  className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
                >
                  <span>
                    {showAllCategories
                      ? 'Mostrar apenas as 5 maiores'
                      : `Ver todas as ${filteredCategories.length} categorias`}
                  </span>
                  {showAllCategories ? (
                    <ChevronUp className="w-3.5 h-3.5" />
                  ) : (
                    <ChevronDown className="w-3.5 h-3.5" />
                  )}
                </button>
              ) : (
                <span />
              )}

              <button
                type="button"
                onClick={() => navigate('/categorias')}
                className="inline-flex items-center gap-1 text-xs font-medium text-text-secondary hover:text-primary"
              >
                <span>Ajustar metas e regras</span>
                <ArrowRight className="w-3.5 h-3.5" />
              </button>
            </div>
          </div>
        )}
      </section>

      {/* ================================================================= */}
      {/* CAMADA SOB DEMANDA — ÚLTIMOS LANÇAMENTOS (COLAPSADA POR PADRÃO)   */}
      {/* ================================================================= */}
      <section className="bg-card border border-border rounded-2xl p-4 shadow-subtle">
        <div className="flex items-center justify-between gap-2">
          <button
            type="button"
            onClick={() => setShowRecentTx((prev) => !prev)}
            className="flex items-center gap-2 text-xs font-bold text-text-primary hover:text-primary transition-colors"
          >
            {showRecentTx ? <ChevronUp className="w-4 h-4" /> : <ChevronDown className="w-4 h-4" />}
            <span>{showRecentTx ? 'Ocultar lançamentos recentes' : 'Revisar últimos lançamentos (opcional)'}</span>
          </button>

          <button
            type="button"
            onClick={() => navigate('/transacoes')}
            className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline"
          >
            <span>Abrir extrato completo</span>
            <ArrowRight className="w-3.5 h-3.5" />
          </button>
        </div>

        {showRecentTx && (
          <div className="mt-4 pt-3 border-t border-border/60">
            {isTxLoading ? (
              <div className="py-6 text-center text-xs text-text-muted animate-pulse">
                Carregando últimos lançamentos...
              </div>
            ) : txData.length === 0 ? (
              <p className="py-6 text-center text-xs text-text-muted">Nenhum lançamento recente.</p>
            ) : (
              <div className="divide-y divide-border/50">
                {txData.slice(0, 10).map((tx: any) => {
                  const isIncome = tx.type === 'INCOME';
                  const amtNum = Math.abs(parseFloat(tx.amount) || 0);
                  const cat = tx.category_id ? categoryMap.get(tx.category_id) : null;
                  return (
                    <div key={tx.id} className="py-2.5 flex items-center justify-between gap-3">
                      <div className="flex items-center gap-2.5 min-w-0">
                        <div
                          className={clsx(
                            'w-7 h-7 rounded-full flex items-center justify-center shrink-0',
                            isIncome ? 'bg-income-bg text-income' : 'bg-surface-2 text-text-secondary'
                          )}
                        >
                          {isIncome ? (
                            <ArrowDownLeft className="w-3.5 h-3.5" />
                          ) : (
                            <ArrowUpRight className="w-3.5 h-3.5" />
                          )}
                        </div>
                        <div className="min-w-0">
                          <p className="text-xs font-semibold text-text-primary truncate">{tx.description}</p>
                          <div className="flex items-center gap-1.5 mt-0.5 text-[10px] text-text-muted">
                            <span>{formatDate(tx.date)}</span>
                            <span>•</span>
                            <CategorySelector
                              transactionId={tx.id}
                              currentCategoryId={tx.category_id}
                              currentCategoryName={cat?.name}
                              transactionDescription={tx.description}
                            />
                          </div>
                        </div>
                      </div>
                      <span
                        className={clsx(
                          'text-xs font-bold tabular-nums shrink-0',
                          isIncome ? 'text-income' : 'text-text-primary'
                        )}
                      >
                        {isIncome ? '+' : '-'} {formatMoney(amtNum, hideValues)}
                      </span>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </section>

      {/* Modal acessível de Gerenciamento de Contas e Visibilidade */}
      <Modal
        isOpen={showAccountsModal}
        onClose={() => setShowAccountsModal(false)}
        title="Gerenciar Visibilidade de Contas"
        subtitle="Contas ocultas são desconsideradas no saldo livre, pulso semanal e relatórios."
        icon={<SlidersHorizontal className="w-4 h-4 text-primary" />}
        maxWidthClass="max-w-lg"
      >
        <div className="space-y-2 pr-1">
              {isAccountsLoading ? (
                <div className="p-4 text-center text-xs text-text-muted">Carregando contas...</div>
              ) : allAccounts.length === 0 ? (
                <div className="p-4 text-center text-xs text-text-muted">Nenhuma conta encontrada.</div>
              ) : (
                allAccounts.map((acc: any) => {
                  const isHidden = !!acc.is_hidden;
                  const typeLabel = ACCOUNT_TYPE_LABELS[acc.type] || acc.type;
                  const contextLabel = CONTEXT_LABELS[acc.owner_context] || acc.owner_context || 'Geral';

                  return (
                    <div
                      key={acc.id}
                      className={clsx(
                        'flex items-center justify-between p-3 rounded-xl border transition-colors',
                        isHidden
                          ? 'bg-surface-2/40 border-border/50 opacity-70'
                          : 'bg-surface border-border hover:border-border-strong'
                      )}
                    >
                      <div className="space-y-1 min-w-0 pr-3">
                        <div className="flex items-center gap-2">
                          <span
                            className={clsx(
                              'text-xs font-semibold truncate',
                              isHidden ? 'text-text-muted line-through' : 'text-text-primary'
                            )}
                          >
                            {acc.name}
                          </span>
                        </div>
                        <div className="flex items-center gap-1.5 text-[10px]">
                          <span className="px-1.5 py-0.5 rounded-md bg-surface-2 text-text-secondary border border-border">
                            {typeLabel}
                          </span>
                          <span className="px-1.5 py-0.5 rounded-md bg-surface-2 text-text-muted">
                            {contextLabel}
                          </span>
                        </div>
                      </div>

                      <button
                        type="button"
                        onClick={() =>
                          toggleAccountMutation.mutate({
                            accountId: acc.id,
                            is_hidden: !isHidden,
                          })
                        }
                        disabled={toggleAccountMutation.isPending}
                        className={clsx(
                          'inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg text-xs font-semibold transition-all shrink-0',
                          isHidden
                            ? 'bg-surface-2 text-text-muted hover:text-text-primary border border-border'
                            : 'bg-emerald-500/10 text-emerald-500 hover:bg-emerald-500/20 border border-emerald-500/30'
                        )}
                        title={isHidden ? 'Clique para reexibir' : 'Clique para ocultar'}
                      >
                        {isHidden ? (
                          <>
                            <EyeOff className="w-3.5 h-3.5" />
                            <span>Oculta</span>
                          </>
                        ) : (
                          <>
                            <Eye className="w-3.5 h-3.5" />
                            <span>Visível</span>
                          </>
                        )}
                      </button>
                    </div>
                  );
                })
              )}
        </div>
      </Modal>
    </div>
  );
}
