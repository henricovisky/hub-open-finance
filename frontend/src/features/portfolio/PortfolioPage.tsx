import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/lib/api/client';
import { KpiCard } from '@/components/ui/KpiCard';
import { formatMoney, formatPP } from '@/lib/format';
import { useTheme } from '@/app/providers/ThemeProvider';
import {
  LineChart,
  PieChart,
  Calculator,
  ShieldCheck,
  ArrowUpRight,
  ChevronDown,
  ChevronUp,
  Eye,
  EyeOff,
  Bell,
  Wallet,
  PiggyBank,
} from 'lucide-react';

function statusLabel(status?: string) {
  if (status === 'OK') return 'Meta atingida';
  if (status === 'PARCIAL') return 'Parcial (3+ meses)';
  if (status === 'BAIXO') return 'Baixa';
  return 'Sem dados';
}

export function PortfolioPage() {
  const [searchParams] = useSearchParams();
  const { hideValues } = useTheme();
  const context = searchParams.get('context') || 'HOUSEHOLD';

  const [contributionAmount, setContributionAmount] = useState('5000');
  const [showZero, setShowZero] = useState(false);
  const [expandedKey, setExpandedKey] = useState<string | null>(null);

  const { data: assetAllocation = [], isLoading } = useQuery({
    queryKey: ['portfolio-allocation', context],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/investments/portfolio', { context });
        return res.data || res || [];
      } catch {
        return [];
      }
    },
  });

  const { data: positions = [], isLoading: isPositionsLoading } = useQuery<any[]>({
    queryKey: ['portfolio-positions', context, showZero],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/investments/positions', { context, include_zero: showZero });
        return res.data || res || [];
      } catch {
        return [];
      }
    },
  });

  const { data: reserve } = useQuery<any>({
    queryKey: ['analysis-emergency-reserve'],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/analysis/emergency-reserve');
        return res.data || res;
      } catch {
        return null;
      }
    },
  });

  const { data: netWorth } = useQuery<any>({
    queryKey: ['analysis-net-worth'],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/analysis/net-worth');
        return res.data || res;
      } catch {
        return null;
      }
    },
  });

  const { data: savingsRate } = useQuery<any>({
    queryKey: ['analysis-savings-rate'],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/analysis/savings-rate');
        return res.data || res;
      } catch {
        return null;
      }
    },
  });

  const { data: alertsData } = useQuery<any>({
    queryKey: ['analysis-alerts'],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/analysis/alerts');
        return res.data || res;
      } catch {
        return null;
      }
    },
  });

  const { data: closing } = useQuery<any>({
    queryKey: ['analysis-monthly-closing'],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/analysis/monthly-closing');
        return res.data || res;
      } catch {
        return null;
      }
    },
  });

  const totalPortfolio = assetAllocation.reduce((acc: number, curr: any) => acc + (curr.currentVal || 0), 0);
  const alerts: any[] = alertsData?.alerts || [];
  const lastSaving = savingsRate?.series?.[savingsRate.series.length - 1];

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-text-primary tracking-tight">Patrimônio & Investimentos</h1>
        <p className="text-xs text-text-muted mt-0.5">Alocação por classes de ativos, evolução histórica e simulador de aportes</p>
      </div>

      {/* Resumo do planejador financeiro */}
      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3 sm:gap-4">
        <KpiCard
          title="Reserva de Emergência"
          value={reserve?.covered_months != null ? `${Number(reserve.covered_months).toFixed(1).replace('.', ',')} meses` : 'sem dado'}
          icon={<ShieldCheck className="w-4 h-4 text-primary" />}
          subtitle={`${statusLabel(reserve?.status)} · meta ${formatMoney(Number(reserve?.target_amount || 0), hideValues)}`}
        />
        <KpiCard
          title="Patrimônio Líquido"
          value={netWorth ? formatMoney(Number(netWorth.net_worth), hideValues) : 'sem dado'}
          icon={<Wallet className="w-4 h-4 text-primary" />}
          subtitle={netWorth ? `Ativos ${formatMoney(Number(netWorth.total_assets), hideValues)} · dívidas ${formatMoney(Number(netWorth.total_liabilities), hideValues)}` : 'sem dado'}
        />
        <KpiCard
          title="Taxa de Poupança"
          value={savingsRate?.average_rate_pct != null ? `${Number(savingsRate.average_rate_pct).toFixed(1).replace('.', ',')}%` : 'sem dado'}
          icon={<PiggyBank className="w-4 h-4 text-income" />}
          subtitle={lastSaving ? `${lastSaving.month}${lastSaving.is_partial ? ' (parcial)' : ''}: ${lastSaving.savings_rate_pct != null ? `${Number(lastSaving.savings_rate_pct).toFixed(1).replace('.', ',')}%` : 'sem dado'}` : 'média dos meses na série'}
        />
        <KpiCard
          title="Alertas"
          value={alerts.length}
          icon={<Bell className="w-4 h-4 text-warning" />}
          subtitle={alerts.length ? alerts[0].title : 'Nenhum alerta no momento'}
        />
      </div>

      {/* Fechamento do mês */}
      {closing?.telegram_text && (
        <div className="bg-card border border-border rounded-card p-4 sm:p-5 shadow-card space-y-2">
          <div className="flex items-center justify-between gap-2 pb-2 border-b border-border">
            <h3 className="text-sm font-bold text-text-primary">Fechamento do mês · {closing.month}</h3>
            <span className="text-[11px] text-text-muted">
              {closing.send_enabled ? 'envio automático ativo' : 'envio automático desativado'}
            </span>
          </div>
          <pre className="text-[11px] sm:text-xs text-text-secondary whitespace-pre-wrap font-sans leading-relaxed">
            {closing.telegram_text}
          </pre>
        </div>
      )}

      {assetAllocation.length === 0 ? (
        <div className="bg-card border border-border rounded-card p-12 text-center shadow-card space-y-3">
          <LineChart className="w-10 h-10 text-text-muted mx-auto" />
          <h3 className="text-sm font-bold text-text-primary">Nenhum investimento sincronizado</h3>
          <p className="text-xs text-text-muted max-w-sm mx-auto">
            Conecte sua corretora ou banco de investimentos na aba Conexões & Admin para visualizar seu patrimônio total, classes de ativos e rebalanceamento.
          </p>
        </div>
      ) : (
        <>
          {/* KPIs de Patrimônio */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 sm:gap-4">
            <KpiCard
              title="Patrimônio Total Custodiado"
              value={totalPortfolio}
              icon={<LineChart className="w-4 h-4 text-primary" />}
              subtitle="Soma de contas de investimento conectadas"
            />
            <KpiCard
              title="Rendimento no Ano (2026)"
              value="0.0%"
              icon={<ArrowUpRight className="w-4 h-4 text-income" />}
            />
            <KpiCard
              title="Colchão de Liquidez"
              value={reserve?.covered_months != null ? `${Number(reserve.covered_months).toFixed(0)} meses` : '0 meses'}
              icon={<ShieldCheck className="w-4 h-4 text-warning" />}
              subtitle={`Status: ${statusLabel(reserve?.status)}`}
            />
          </div>

          {/* Alocação Atual vs Alvo (G-16) expressa em p.p. */}
          <div className="bg-card border border-border rounded-card p-4 sm:p-5 shadow-card space-y-4">
            <div className="flex items-center justify-between pb-3 border-b border-border">
              <div className="flex items-center gap-2">
                <PieChart className="w-4 h-4 text-primary" />
                <h3 className="text-sm font-bold text-text-primary">Alocação de Ativos: Atual vs Alvo (G-16)</h3>
              </div>
              <span className="text-xs text-text-muted">Desvios em pontos percentuais (p.p.)</span>
            </div>

            <div className="space-y-3">
              {assetAllocation.map((item: any, idx: number) => {
                const diffPP = (item.current || 0) - (item.target || 0);

                return (
                  <div key={idx} className="p-3 bg-surface-2 rounded-xl text-xs space-y-2">
                    <div className="flex items-center justify-between">
                      <span className="font-semibold text-text-primary">{item.name}</span>
                      <div className="flex items-center gap-3">
                        <span className="text-text-muted tabular-nums">
                          Atual: <strong>{item.current?.toFixed(1) || '0.0'}%</strong> ({formatMoney(item.currentVal || 0, hideValues)})
                        </span>
                        <span className="text-text-muted tabular-nums">
                          Alvo: <strong>{item.target?.toFixed(1) || '0.0'}%</strong>
                        </span>
                        <span
                          className={`font-bold tabular-nums px-2 py-0.5 rounded text-[11px] ${
                            diffPP > 0 ? 'bg-primary-light text-primary' : 'bg-warning-bg text-warning'
                          }`}
                        >
                          {formatPP(diffPP)}
                        </span>
                      </div>
                    </div>

                    {/* Barra de Comparação */}
                    <div className="w-full h-2 bg-surface rounded-full overflow-hidden border border-border relative">
                      <div
                        className="h-full bg-primary rounded-full transition-all"
                        style={{ width: `${item.current || 0}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </div>

          {/* Posições agrupadas por instituição + produto */}
          <div className="bg-card border border-border rounded-card p-4 sm:p-5 shadow-card space-y-3">
            <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-2 pb-3 border-b border-border">
              <div>
                <h3 className="text-sm font-bold text-text-primary">Posições</h3>
                <p className="text-[11px] text-text-muted">CDBs do mesmo banco aparecem numa linha só; toque para ver cada posição.</p>
              </div>
              <button
                type="button"
                onClick={() => setShowZero((value) => !value)}
                className="inline-flex items-center gap-1.5 self-start px-2.5 py-1 rounded-lg text-[11px] font-semibold border border-border bg-surface-2 text-text-secondary hover:text-text-primary"
                title="Posições encerradas podem ajudar no imposto de renda"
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
                              <span className="text-[10px] font-semibold px-1.5 py-0.5 rounded bg-primary/10 text-primary">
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
                            <div key={position.id} className="flex items-center justify-between gap-3 px-3 py-2 text-[11px]">
                              <div className="min-w-0 text-text-muted">
                                <span className="text-text-secondary">{position.account_name || 'Conta'}</span>
                                {position.due_date && <span> · vence {String(position.due_date).slice(0, 10)}</span>}
                                {position.status && position.status !== 'ACTIVE' && <span> · {position.status}</span>}
                              </div>
                              <div className="text-right shrink-0 tabular-nums">
                                <div className="font-semibold text-text-primary">{formatMoney(Number(position.balance), hideValues)}</div>
                                {position.invested_amount != null && (
                                  <div className="text-text-muted">aplicado {formatMoney(Number(position.invested_amount), hideValues)}</div>
                                )}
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

          {/* Simulador de Aporte para Rebalanceamento (G-17) */}
          <div className="bg-card border border-border rounded-card p-4 sm:p-5 shadow-card space-y-4">
            <div className="flex items-center gap-2 pb-3 border-b border-border">
              <Calculator className="w-4 h-4 text-primary" />
              <div>
                <h3 className="text-sm font-bold text-text-primary">Simulador de Aporte de Rebalanceamento (G-17)</h3>
                <p className="text-[11px] text-text-muted">Calcula onde investir para aproximar a carteira dos alvos sem resgates</p>
              </div>
            </div>

            <div className="flex items-center gap-3">
              <label className="text-xs font-semibold text-text-secondary" htmlFor="aporte">
                Valor a aportar (R$):
              </label>
              <input
                id="aporte"
                type="number"
                value={contributionAmount}
                onChange={(e) => setContributionAmount(e.target.value)}
                className="w-36 bg-surface-2 border border-border rounded-xl px-3 py-1.5 text-xs text-text-primary font-bold tabular-nums"
              />
            </div>

            <p className="text-[11px] text-text-muted bg-surface-2 p-2.5 rounded-lg leading-relaxed">
              <strong>Aviso:</strong> Este simulador é estritamente matemático e visa rebalancear a alocação configurada por você. Não constitui recomendação de investimento.
            </p>
          </div>
        </>
      )}
    </div>
  );
}
