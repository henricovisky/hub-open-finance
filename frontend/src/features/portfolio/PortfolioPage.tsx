/**
 * @fileoverview Página de Patrimônio, Investimentos & Planejador Financeiro.
 * Reúne KPIs estratégicos (Reserva de Emergência, Patrimônio Líquido, Taxa de Poupança,
 * Alertas), evolução patrimonial em ECharts, alocação atual vs. alvo, posições agrupadas
 * com reclassificação manual travada contra o sync, simulador de aporte e fechamento mensal
 * pronto para copiar e enviar no Telegram.
 */
import { useState, useMemo } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/lib/api/client';
import { KpiCard } from '@/components/ui/KpiCard';
import { ChartCard } from '@/components/ui/ChartCard';
import { NetWorthChart } from '@/components/charts/NetWorthChart';
import { formatMoney, formatPP, maskCurrencyInText } from '@/lib/format';
import { getPreviousPeriod, getCurrentPeriod } from '@/lib/dates';
import { useTheme } from '@/app/providers/ThemeProvider';
import { usePermissions } from '@/lib/permissions';
import {
  LineChart,
  PieChart,
  Calculator,
  ShieldCheck,
  ChevronDown,
  ChevronUp,
  Eye,
  EyeOff,
  Bell,
  Wallet,
  PiggyBank,
  Copy,
  Check,
  Lock,
} from 'lucide-react';
import clsx from 'clsx';

/** Traduz o código de status da reserva de emergência para rótulo amigável. */
function reserveStatusLabel(status?: string) {
  if (status === 'OK') return 'Meta atingida';
  if (status === 'PARCIAL') return 'Parcial (3+ meses)';
  if (status === 'BAIXO') return 'Abaixo do ideal';
  return 'Sem dados';
}

/**
 * Componente principal da página de Patrimônio & Planejador Financeiro.
 */
export function PortfolioPage() {
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const { hideValues } = useTheme();
  const { isAdmin } = usePermissions();

  // Contexto padrão: ADMIN vê Consolidado; MEMBER vê Casa
  const defaultContext = isAdmin ? 'CONSOLIDATED' : 'HOUSEHOLD';
  const context = searchParams.get('context') || defaultContext;

  const [contributionAmount, setContributionAmount] = useState('5000');
  const [simResult, setSimResult] = useState<any | null>(null);
  const [simError, setSimError] = useState<string | null>(null);
  const [showZero, setShowZero] = useState(false);
  const [expandedKey, setExpandedKey] = useState<string | null>(null);
  const [closingMonth, setClosingMonth] = useState(() => getPreviousPeriod(getCurrentPeriod()));
  const [copiedTelegram, setCopiedTelegram] = useState(false);

  // 1. Alocação atual vs. alvo
  const { data: assetAllocation = [] } = useQuery<any[]>({
    queryKey: ['portfolio-allocation', context],
    queryFn: async () => {
      const res = await api.get<any>('/investments/portfolio', { context });
      return Array.isArray(res) ? res : (res?.data || []);
    },
  });

  // 2. Posições agrupadas por instituição + produto (convergência Molotov)
  const { data: positions = [], isLoading: isPositionsLoading } = useQuery<any[]>({
    queryKey: ['portfolio-positions', context, showZero],
    queryFn: async () => {
      const res = await api.get<any>('/investments/positions', { context, include_zero: showZero });
      return Array.isArray(res) ? res : (res?.data || []);
    },
  });

  // 3. Classes de ativos para reclassificação manual travada contra o sync (ADMIN)
  const { data: assetClasses = [] } = useQuery<any[]>({
    queryKey: ['asset-classes'],
    enabled: isAdmin,
    queryFn: async () => {
      const res = await api.get<any>('/investments/asset-classes');
      return Array.isArray(res) ? res : (res?.data || []);
    },
  });

  // 4. Análises da Fase 1 do planejador financeiro
  const { data: reserve } = useQuery<any>({
    queryKey: ['analysis-emergency-reserve'],
    queryFn: async () => {
      try {
        return await api.get<any>('/analysis/emergency-reserve');
      } catch {
        return null;
      }
    },
  });

  const { data: netWorth, isLoading: isNetWorthLoading } = useQuery<any>({
    queryKey: ['analysis-net-worth'],
    queryFn: async () => {
      try {
        return await api.get<any>('/analysis/net-worth', { months: 12 });
      } catch {
        return null;
      }
    },
  });

  const { data: savingsRate } = useQuery<any>({
    queryKey: ['analysis-savings-rate'],
    queryFn: async () => {
      try {
        return await api.get<any>('/analysis/savings-rate', { months: 6 });
      } catch {
        return null;
      }
    },
  });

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

  const { data: closing, isError: isClosingError } = useQuery<any>({
    queryKey: ['analysis-monthly-closing', closingMonth],
    queryFn: async () => api.get<any>('/analysis/monthly-closing', { month: closingMonth }),
  });

  // Mutação para reclassificar manualmente uma posição (trava contra sobrescrita do sync)
  const reclassifyMutation = useMutation({
    mutationFn: async ({ investmentId, assetClassId }: { investmentId: string; assetClassId: string | null }) =>
      api.patch(`/investments/${investmentId}/asset-class`, { asset_class_id: assetClassId }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['portfolio-positions'] });
      queryClient.invalidateQueries({ queryKey: ['portfolio-allocation'] });
      queryClient.invalidateQueries({ queryKey: ['analysis-emergency-reserve'] });
    },
  });

  // Mutação para simular aporte de rebalanceamento (apenas compras)
  const simulateMutation = useMutation({
    mutationFn: async () => {
      const amount = parseFloat(contributionAmount);
      if (isNaN(amount) || amount <= 0) {
        throw new Error('Informe um valor de aporte maior que zero.');
      }
      return api.post<any>('/investments/simulate-contribution', {
        amount,
        context,
      });
    },
    onSuccess: (data) => {
      setSimResult(data);
      setSimError(null);
    },
    onError: (err: any) => {
      setSimResult(null);
      setSimError(err?.message || 'Não foi possível simular o aporte.');
    },
  });

  const alerts: any[] = alertsData?.alerts || [];
  const savingsSeries: any[] = savingsRate?.series || [];
  const lastSaving = savingsSeries[savingsSeries.length - 1];
  const monthlySeries: any[] = netWorth?.monthly_series || [];

  const totalPortfolio = useMemo(
    () => assetAllocation.reduce((acc: number, curr: any) => acc + (curr.currentVal || 0), 0),
    [assetAllocation]
  );

  // Variação do patrimônio líquido entre o primeiro e o último snapshot da série
  const nwDelta = useMemo(() => {
    if (monthlySeries.length < 2) return null;
    const first = parseFloat(String(monthlySeries[0].net_worth || 0));
    const last = parseFloat(String(monthlySeries[monthlySeries.length - 1].net_worth || 0));
    if (first === 0) return null;
    const pct = ((last - first) / Math.abs(first)) * 100;
    return { percent: pct, text: 'no período', isGood: pct >= 0 };
  }, [monthlySeries]);

  /** Copia o texto de fechamento mensal formatado para a área de transferência. */
  const handleCopyTelegram = async () => {
    if (!closing?.telegram_text) return;
    try {
      await navigator.clipboard.writeText(closing.telegram_text);
      setCopiedTelegram(true);
      setTimeout(() => setCopiedTelegram(false), 2500);
    } catch {
      // Fallback silencioso quando clipboard não está disponível
    }
  };

  return (
    <div className="space-y-6">
      {/* Cabeçalho da página */}
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-text-primary tracking-tight">Patrimônio & Planejador</h1>
        <p className="text-xs text-text-muted mt-0.5">
          Reserva de emergência, evolução patrimonial, taxa de poupança, alocação e simulador de aportes
        </p>
      </div>

      {/* KPIs do Planejador Financeiro */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <KpiCard
          title="Colchão de Liquidez"
          valueFormat="text"
          value={
            reserve?.covered_months != null
              ? `${Number(reserve.covered_months).toFixed(1).replace('.', ',')} meses`
              : 'Sem dados'
          }
          icon={<ShieldCheck className="w-4 h-4 text-primary" />}
          subtitle={`${reserveStatusLabel(reserve?.status)} · meta ${formatMoney(Number(reserve?.target_amount || 0), hideValues)}`}
        />
        <KpiCard
          title="Patrimônio Líquido"
          value={netWorth ? Number(netWorth.net_worth) : totalPortfolio}
          icon={<Wallet className="w-4 h-4 text-primary" />}
          delta={nwDelta || undefined}
          subtitle={
            !nwDelta && netWorth
              ? `Ativos ${formatMoney(Number(netWorth.total_assets), hideValues)} · dívidas ${formatMoney(Number(netWorth.total_liabilities), hideValues)}`
              : undefined
          }
        />
        <KpiCard
          title="Taxa de Poupança"
          valueFormat="text"
          value={
            savingsRate?.average_rate_pct != null
              ? `${Number(savingsRate.average_rate_pct).toFixed(1).replace('.', ',')}%`
              : 'Sem dados'
          }
          icon={<PiggyBank className="w-4 h-4 text-income" />}
          subtitle={
            lastSaving
              ? `${lastSaving.month}${lastSaving.is_partial ? ' (parcial)' : ''}: ${
                  lastSaving.savings_rate_pct != null
                    ? `${Number(lastSaving.savings_rate_pct).toFixed(1).replace('.', ',')}%`
                    : 'sem renda'
                }`
              : 'média dos últimos 6 meses'
          }
        />
        <KpiCard
          title="Alertas Ativos"
          valueFormat="text"
          value={`${alerts.length} alerta${alerts.length === 1 ? '' : 's'}`}
          icon={<Bell className="w-4 h-4 text-warning" />}
          subtitle={alerts.length ? alerts[0].title : 'Nenhum alerta no momento'}
        />
      </div>

      {/* Evolução Patrimonial (ECharts) */}
      <ChartCard
        title="Evolução Patrimonial"
        subtitle="Série mensal de patrimônio líquido (ativos em contas e investimentos menos faturas em aberto)"
        summaryValue={formatMoney(netWorth?.net_worth ?? totalPortfolio, hideValues)}
        isLoading={isNetWorthLoading}
        tableAlternative={
          monthlySeries.length === 0 ? (
            <div className="py-6 text-center text-xs text-text-muted">Sem snapshots patrimoniais registrados ainda.</div>
          ) : (
            <table className="w-full text-xs text-left">
              <thead>
                <tr className="border-b border-border text-text-muted">
                  <th className="py-2">Mês</th>
                  <th className="py-2 text-right">Caixa</th>
                  <th className="py-2 text-right">Investimentos</th>
                  <th className="py-2 text-right">Faturas</th>
                  <th className="py-2 text-right">Patrimônio Líquido</th>
                </tr>
              </thead>
              <tbody>
                {monthlySeries.map((pt: any) => (
                  <tr key={pt.month} className="border-b border-border/50 tabular-nums">
                    <td className="py-2 font-medium">{pt.month}</td>
                    <td className="py-2 text-right">{formatMoney(pt.cash_balance, hideValues)}</td>
                    <td className="py-2 text-right">{formatMoney(pt.investment_balance, hideValues)}</td>
                    <td className="py-2 text-right text-expense">{formatMoney(pt.credit_card_debt, hideValues)}</td>
                    <td className="py-2 text-right font-bold">{formatMoney(pt.net_worth, hideValues)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )
        }
      >
        {monthlySeries.length === 0 ? (
          <div className="h-[240px] flex items-center justify-center text-xs text-text-muted">
            Sem histórico patrimonial suficiente para traçar o gráfico.
          </div>
        ) : (
          <NetWorthChart series={monthlySeries} height="260px" />
        )}
      </ChartCard>

      {/* Detalhamento da Reserva de Emergência & Taxa de Poupança */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-4">
        <div className="bg-card border border-border rounded-card p-4 sm:p-5 shadow-card space-y-3">
          <div className="flex items-center justify-between pb-2 border-b border-border">
            <h3 className="text-sm font-bold text-text-primary flex items-center gap-1.5">
              <ShieldCheck className="w-4 h-4 text-primary" />
              Reserva de Emergência
            </h3>
            <span
              className={clsx(
                'text-[10px] font-bold px-2 py-0.5 rounded-full',
                reserve?.status === 'OK' && 'bg-income-bg text-income',
                reserve?.status === 'PARCIAL' && 'bg-warning-bg text-warning',
                reserve?.status === 'BAIXO' && 'bg-danger-bg text-danger',
                (!reserve || reserve?.status === 'SEM_DADOS') && 'bg-surface-2 text-text-muted'
              )}
            >
              {reserveStatusLabel(reserve?.status)}
            </span>
          </div>
          {reserve ? (
            <div className="space-y-2 text-xs">
              <div className="flex justify-between">
                <span className="text-text-muted">Saldo elegível (caixa + RF/Reserva):</span>
                <strong className="tabular-nums text-text-primary">{formatMoney(reserve.eligible_balance, hideValues)}</strong>
              </div>
              <div className="flex justify-between">
                <span className="text-text-muted">Meta ({reserve.target_months} meses essenciais):</span>
                <strong className="tabular-nums text-text-primary">{formatMoney(reserve.target_amount, hideValues)}</strong>
              </div>
              <div className="flex justify-between">
                <span className="text-text-muted">Falta para atingir a meta:</span>
                <strong className={clsx('tabular-nums', Number(reserve.shortfall) > 0 ? 'text-warning' : 'text-income')}>
                  {formatMoney(reserve.shortfall, hideValues)}
                </strong>
              </div>
              <div className="w-full h-2.5 bg-surface-2 rounded-full overflow-hidden border border-border mt-2">
                <div
                  className={clsx(
                    'h-full rounded-full transition-all',
                    reserve.status === 'OK' ? 'bg-income' : reserve.status === 'PARCIAL' ? 'bg-warning' : 'bg-primary'
                  )}
                  style={{
                    width: `${
                      Number(reserve.target_amount) > 0
                        ? Math.min(100, (Number(reserve.eligible_balance) / Number(reserve.target_amount)) * 100)
                        : 0
                    }%`,
                  }}
                />
              </div>
              {reserve.notes?.length > 0 && (
                <p className="text-[11px] text-text-muted pt-1 leading-relaxed">
                  {maskCurrencyInText(reserve.notes[0], hideValues)}
                </p>
              )}
            </div>
          ) : (
            <p className="text-xs text-text-muted">Sem dados suficientes para calcular a reserva.</p>
          )}
        </div>

        <div className="bg-card border border-border rounded-card p-4 sm:p-5 shadow-card space-y-3">
          <div className="flex items-center justify-between pb-2 border-b border-border">
            <h3 className="text-sm font-bold text-text-primary flex items-center gap-1.5">
              <PiggyBank className="w-4 h-4 text-income" />
              Taxa de Poupança (6 meses)
            </h3>
            <span className="text-[11px] text-text-muted">
              Média:{' '}
              <strong className="text-text-primary tabular-nums">
                {savingsRate?.average_rate_pct != null
                  ? `${Number(savingsRate.average_rate_pct).toFixed(1).replace('.', ',')}%`
                  : '—'}
              </strong>
            </span>
          </div>
          {savingsSeries.length === 0 ? (
            <p className="text-xs text-text-muted">Sem movimentações suficientes para calcular a série.</p>
          ) : (
            <div className="space-y-2 text-xs">
              {savingsSeries.map((m: any) => {
                const rate = m.savings_rate_pct;
                const widthPct = rate != null ? Math.min(100, Math.max(0, rate)) : 0;
                return (
                  <div key={m.month} className="space-y-1">
                    <div className="flex items-center justify-between">
                      <span className="font-medium text-text-primary">
                        {m.month}
                        {m.is_partial && (
                          <span className="ml-1.5 text-[10px] text-text-muted font-normal">(parcial)</span>
                        )}
                      </span>
                      <span
                        className={clsx(
                          'font-bold tabular-nums',
                          rate == null ? 'text-text-muted' : rate >= 20 ? 'text-income' : rate >= 0 ? 'text-warning' : 'text-danger'
                        )}
                      >
                        {rate != null ? `${Number(rate).toFixed(1).replace('.', ',')}%` : 'sem renda'}
                      </span>
                    </div>
                    <div className="w-full h-1.5 bg-surface-2 rounded-full overflow-hidden">
                      <div
                        className={clsx('h-full rounded-full', rate != null && rate >= 20 ? 'bg-income' : 'bg-primary')}
                        style={{ width: `${widthPct}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>
      </div>

      {/* Carteira: Alocação, Posições Agrupadas e Simulador */}
      {assetAllocation.length === 0 && positions.length === 0 ? (
        <div className="bg-card border border-border rounded-card p-10 text-center shadow-card space-y-2">
          <LineChart className="w-10 h-10 text-text-muted mx-auto" />
          <h3 className="text-sm font-bold text-text-primary">Nenhum investimento sincronizado neste contexto</h3>
          <p className="text-xs text-text-muted max-w-sm mx-auto">
            Alterne para o contexto Consolidado ou conecte sua corretora em Conexões & Admin para visualizar posições e rebalanceamento.
          </p>
        </div>
      ) : (
        <>
          {/* Alocação Atual vs Alvo */}
          <div className="bg-card border border-border rounded-card p-4 sm:p-5 shadow-card space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-border">
              <div className="flex items-center gap-2">
                <PieChart className="w-4 h-4 text-primary" />
                <h3 className="text-sm font-bold text-text-primary">Alocação de Ativos: Atual vs Alvo</h3>
              </div>
              <span className="text-xs text-text-muted">Desvios em p.p.</span>
            </div>

            <div className="space-y-3">
              {assetAllocation.map((item: any, idx: number) => {
                const diffPP = (item.current || 0) - (item.target || 0);
                return (
                  <div key={idx} className="p-3 bg-surface-2 rounded-xl text-xs space-y-2">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <span className="font-semibold text-text-primary">{item.name}</span>
                      <div className="flex flex-wrap items-center gap-3">
                        <span className="text-text-muted tabular-nums">
                          Atual: <strong>{item.current?.toFixed(1) || '0.0'}%</strong> ({formatMoney(item.currentVal || 0, hideValues)})
                        </span>
                        <span className="text-text-muted tabular-nums">
                          Alvo: <strong>{item.target?.toFixed(1) || '0.0'}%</strong>
                        </span>
                        <span
                          className={clsx(
                            'font-bold tabular-nums px-2 py-0.5 rounded text-[11px]',
                            diffPP > 0 ? 'bg-primary-light text-primary' : 'bg-warning-bg text-warning'
                          )}
                        >
                          {formatPP(diffPP)}
                        </span>
                      </div>
                    </div>
                    <div className="w-full h-2 bg-surface rounded-full overflow-hidden border border-border">
                      <div
                        className="h-full bg-primary rounded-full transition-all"
                        style={{ width: `${Math.min(100, item.current || 0)}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Posições agrupadas por instituição + produto (com reclassificação manual ADMIN) */}
          <div className="bg-card border border-border rounded-card p-4 sm:p-5 shadow-card space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-border">
              <div>
                <h3 className="text-sm font-bold text-text-primary">Posições</h3>
                <p className="text-[11px] text-text-muted">
                  CDBs do mesmo banco aparecem agrupados; toque para expandir e ajustar a classe.
                </p>
              </div>
              <button
                type="button"
                onClick={() => setShowZero((value) => !value)}
                className="inline-flex items-center gap-1.5 self-start px-2.5 py-1 rounded-lg text-[11px] font-semibold border border-border bg-surface-2 text-text-secondary hover:text-text-primary"
              >
                {showZero ? <EyeOff className="w-3.5 h-3.5" /> : <Eye className="w-3.5 h-3.5" />}
                {showZero ? 'Ocultar encerradas' : 'Mostrar encerradas (IR)'}
              </button>
            </div>

            {isPositionsLoading ? (
              <div className="p-6 text-center text-xs text-text-muted">Carregando posições...</div>
            ) : positions.length === 0 ? (
              <div className="p-6 text-center text-xs text-text-muted bg-surface-2/40 rounded-xl border border-dashed border-border">
                Nenhuma posição com saldo{showZero ? '' : ' (ou todas encerradas)'}.
              </div>
            ) : (
              <div className="space-y-2">
                {positions.map((group: any) => {
                  const key = `${group.institution}::${group.name}`;
                  const open = expandedKey === key;
                  return (
                    <div key={key} className="border border-border rounded-xl overflow-hidden">
                      <button
                        type="button"
                        onClick={() => setExpandedKey(open ? null : key)}
                        className="w-full flex items-center justify-between gap-3 p-3 text-left hover:bg-surface-2/60 transition-colors"
                      >
                        <div className="min-w-0">
                          <div className="flex items-center gap-2 flex-wrap">
                            <span className="font-semibold text-xs text-text-primary truncate">{group.name}</span>
                            <span className="text-[10px] uppercase font-semibold px-1.5 py-0.5 rounded bg-surface-2 text-text-muted">
                              {group.institution}
                            </span>
                            {group.asset_class_name && (
                              <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-primary-light text-primary">
                                {group.asset_class_name}
                              </span>
                            )}
                          </div>
                          <span className="text-[11px] text-text-muted">{group.positions_count} posição(ões)</span>
                        </div>
                        <div className="flex items-center gap-3 shrink-0">
                          <span className="text-xs font-bold tabular-nums text-text-primary">
                            {formatMoney(Number(group.balance), hideValues)}
                          </span>
                          {open ? <ChevronUp className="w-4 h-4 text-text-muted" /> : <ChevronDown className="w-4 h-4 text-text-muted" />}
                        </div>
                      </button>

                      {open && (
                        <div className="border-t border-border divide-y divide-border bg-surface-2/30">
                          {group.positions.map((position: any) => (
                            <div key={position.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 text-[11px]">
                              <div className="min-w-0 text-text-muted">
                                <span className="text-text-secondary font-medium">{position.account_name || 'Conta'}</span>
                                {position.due_date && <span> · vence {String(position.due_date).slice(0, 10)}</span>}
                                {position.status && position.status !== 'ACTIVE' && <span> · {position.status}</span>}
                              </div>
                              <div className="flex items-center gap-2">
                                {isAdmin && assetClasses.length > 0 && (
                                  <select
                                    aria-label={`Reclassificar ${group.name}`}
                                    defaultValue=""
                                    onChange={(e) => {
                                      const val = e.target.value;
                                      reclassifyMutation.mutate({
                                        investmentId: position.id,
                                        assetClassId: val === '__AUTO__' ? null : val,
                                      });
                                    }}
                                    className="bg-surface border border-border rounded-md px-1.5 py-0.5 text-[10px] text-text-primary"
                                  >
                                    <option value="" disabled>
                                      Classe...
                                    </option>
                                    <option value="__AUTO__">Automático (sync)</option>
                                    {assetClasses.map((ac: any) => (
                                      <option key={ac.id} value={ac.id}>
                                        {ac.name}
                                      </option>
                                    ))}
                                  </select>
                                )}
                                <div className="text-right shrink-0 tabular-nums">
                                  <div className="font-semibold text-text-primary">
                                    {formatMoney(Number(position.balance), hideValues)}
                                  </div>
                                  {position.invested_amount != null && (
                                    <div className="text-text-muted">
                                      aplicado {formatMoney(Number(position.invested_amount), hideValues)}
                                    </div>
                                  )}
                                </div>
                              </div>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Simulador de Aporte para Rebalanceamento */}
          <div className="bg-card border border-border rounded-card p-4 sm:p-5 shadow-card space-y-4">
            <div className="flex items-center gap-2 pb-3 border-b border-border">
              <Calculator className="w-4 h-4 text-primary" />
              <div>
                <h3 className="text-sm font-bold text-text-primary">Simulador de Aporte de Rebalanceamento</h3>
                <p className="text-[11px] text-text-muted">Calcula onde investir para aproximar a carteira dos alvos sem resgates</p>
              </div>
            </div>

            <form
              onSubmit={(e) => {
                e.preventDefault();
                simulateMutation.mutate();
              }}
              className="flex flex-wrap items-center gap-3"
            >
              <label className="text-xs font-semibold text-text-secondary" htmlFor="aporte">
                Valor a aportar (R$):
              </label>
              <input
                id="aporte"
                type="number"
                step="0.01"
                min="1"
                value={contributionAmount}
                onChange={(e) => setContributionAmount(e.target.value)}
                className="w-36 bg-surface-2 border border-border rounded-xl px-3 py-1.5 text-xs text-text-primary font-bold tabular-nums"
              />
              <button
                type="submit"
                disabled={simulateMutation.isPending}
                className="px-3.5 py-1.5 rounded-xl bg-primary text-white text-xs font-semibold hover:bg-primary-hover disabled:opacity-50"
              >
                {simulateMutation.isPending ? 'Calculando...' : 'Simular Aporte'}
              </button>
            </form>

            {simError && (
              <div className="p-2.5 rounded-xl bg-warning-bg border border-warning/30 text-warning text-xs flex items-center gap-2">
                <Lock className="w-3.5 h-3.5 shrink-0" />
                <span>{simError}</span>
              </div>
            )}

            {simResult?.items?.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead className="text-text-muted border-b border-border">
                    <tr>
                      <th className="py-2">Classe</th>
                      <th className="py-2 text-right">Atual</th>
                      <th className="py-2 text-right">Alvo</th>
                      <th className="py-2 text-right">Aporte Sugerido</th>
                      <th className="py-2 text-right">Novo %</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-border/50 tabular-nums">
                    {simResult.items.map((row: any) => (
                      <tr key={row.asset_class_code}>
                        <td className="py-2 font-medium text-text-primary">{row.asset_class_name}</td>
                        <td className="py-2 text-right text-text-muted">{row.current_pct.toFixed(1)}%</td>
                        <td className="py-2 text-right text-text-muted">{row.target_pct.toFixed(1)}%</td>
                        <td className="py-2 text-right font-bold text-primary">
                          {formatMoney(row.suggested_amount, hideValues)}
                        </td>
                        <td className="py-2 text-right font-semibold text-text-primary">{row.new_pct.toFixed(1)}%</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <p className="text-[11px] text-text-muted bg-surface-2 p-2.5 rounded-lg leading-relaxed">
              <strong>Aviso:</strong> Este simulador é estritamente matemático e visa rebalancear a alocação configurada por você. Não constitui recomendação de investimento.
            </p>
          </div>
        </>
      )}

      {/* Fechamento Mensal pronto para Telegram */}
      <div className="bg-card border border-border rounded-card p-4 sm:p-5 shadow-card space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 pb-2 border-b border-border">
          <div>
            <h3 className="text-sm font-bold text-text-primary">Fechamento Mensal (Telegram)</h3>
            <p className="text-[11px] text-text-muted">Resumo estruturado pronto para copiar e colar</p>
          </div>
          <div className="flex items-center gap-2">
            <input
              type="month"
              value={closingMonth}
              max={getCurrentPeriod()}
              onChange={(e) => setClosingMonth(e.target.value)}
              aria-label="Mês do fechamento"
              className="bg-surface-2 border border-border rounded-lg px-2 py-1 text-xs text-text-primary"
            />
            <button
              type="button"
              onClick={handleCopyTelegram}
              disabled={!closing?.telegram_text}
              className="inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-primary text-white text-xs font-semibold hover:bg-primary-hover disabled:opacity-50"
            >
              {copiedTelegram ? <Check className="w-3.5 h-3.5" /> : <Copy className="w-3.5 h-3.5" />}
              <span>{copiedTelegram ? 'Copiado!' : 'Copiar para Telegram'}</span>
            </button>
          </div>
        </div>

        {isClosingError ? (
          <p className="text-xs text-danger">Não foi possível gerar o fechamento para o mês selecionado.</p>
        ) : closing?.telegram_text ? (
          <pre className="text-[11px] sm:text-xs text-text-secondary whitespace-pre-wrap font-sans leading-relaxed bg-surface-2 border border-border rounded-xl p-3">
            {maskCurrencyInText(closing.telegram_text, hideValues)}
          </pre>
        ) : (
          <p className="text-xs text-text-muted">Carregando resumo mensal...</p>
        )}
      </div>
    </div>
  );
}
