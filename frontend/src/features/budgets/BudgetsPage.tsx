/**
 * @fileoverview Página de Orçamentos mensais por categoria (G-04).
 * Apresenta limites configurados, progresso de consumo e projeção até o fim do mês.
 */
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/lib/api/client';
import { formatMoney } from '@/lib/format';
import { useTheme } from '@/app/providers/ThemeProvider';
import { Target, AlertTriangle, CheckCircle, Plus } from 'lucide-react';
import clsx from 'clsx';

/**
 * Componente principal da página de Orçamentos.
 * Carrega a lista de orçamentos do contexto atual e exibe barras de consumo com alertas.
 */
export function BudgetsPage() {
  const [searchParams] = useSearchParams();
  const { hideValues } = useTheme();
  const context = searchParams.get('context') || 'HOUSEHOLD';

  // Consulta os orçamentos cadastrados para o contexto financeiro ativo
  const { data: budgets = [], isLoading } = useQuery({
    queryKey: ['budgets', context],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/budgets', { context });
        return res.data || res || [];
      } catch {
        return [];
      }
    },
  });

  return (
    <div className="space-y-6">
      {/* Cabeçalho da página e ação para criação de novo orçamento */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-text-primary tracking-tight">Orçamentos (G-04)</h1>
          <p className="text-xs text-text-muted mt-0.5">Defina limites mensais e acompanhe o ritmo de consumo</p>
        </div>

        <button
          type="button"
          className="inline-flex items-center gap-1.5 px-3 py-2 bg-primary text-white text-xs font-semibold rounded-xl hover:bg-primary-hover shadow-subtle self-start sm:self-auto"
        >
          <Plus className="w-4 h-4" />
          <span>Novo Orçamento</span>
        </button>
      </div>

      {/* Estado vazio quando não há orçamentos configurados */}
      {budgets.length === 0 ? (
        <div className="bg-card border border-border rounded-card p-12 text-center shadow-card space-y-3">
          <Target className="w-10 h-10 text-text-muted mx-auto" />
          <h3 className="text-sm font-bold text-text-primary">Nenhum orçamento configurado</h3>
          <p className="text-xs text-text-muted max-w-sm mx-auto">
            Defina limites de despesas por categoria para receber alertas antes de estourar seu teto mensal.
          </p>
        </div>
      ) : (
        /* Grade de cartões de orçamento G-04 */
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {budgets.map((b: any, idx: number) => {
            // Calcula o percentual consumido e define os limiares de atenção (80%) e estouro (100%)
            const percent = (b.spent / b.limit) * 100;
            const isOver = percent >= 100;
            const isWarning = percent >= 80 && !isOver;

            return (
              <div
                key={idx}
                className="bg-card border border-border rounded-card p-4 sm:p-5 shadow-card space-y-3"
              >
                <div className="flex items-center justify-between">
                  <span className="text-sm font-bold text-text-primary">{b.category}</span>
                  <span
                    className={clsx(
                      'text-xs font-bold tabular-nums px-2 py-0.5 rounded-md flex items-center gap-1',
                      isOver && 'bg-danger-bg text-danger',
                      isWarning && 'bg-warning-bg text-warning',
                      !isOver && !isWarning && 'bg-surface-2 text-text-secondary'
                    )}
                  >
                    {isOver && <AlertTriangle className="w-3 h-3" />}
                    {percent.toFixed(0)}%
                  </span>
                </div>

                {/* Barra de Progresso G-04 */}
                <div className="w-full h-2.5 bg-surface-2 rounded-full overflow-hidden border border-border">
                  <div
                    className={clsx(
                      'h-full rounded-full transition-all duration-300',
                      isOver ? 'bg-danger' : isWarning ? 'bg-warning' : 'bg-primary'
                    )}
                    style={{ width: `${Math.min(percent, 100)}%` }}
                  />
                </div>

                <div className="flex justify-between items-center text-xs">
                  <span className="text-text-muted">
                    Gasto: <strong>{formatMoney(b.spent, hideValues)}</strong>
                  </span>
                  <span className="text-text-muted">
                    Limite: <strong>{formatMoney(b.limit, hideValues)}</strong>
                  </span>
                </div>

                {/* Projeção de Fechamento */}
                <div className="pt-2 border-t border-border/60 flex items-center justify-between text-[11px] text-text-muted">
                  <span>Projeção até fim do mês:</span>
                  <span className={clsx('font-semibold tabular-nums', b.projected > b.limit ? 'text-danger' : 'text-text-primary')}>
                    {formatMoney(b.projected, hideValues)}
                  </span>
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
