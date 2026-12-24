/**
 * @fileoverview Página de Metas Financeiras.
 * Exibe objetivos de curto, médio e longo prazo com progresso acumulado,
 * aporte mensal necessário e modais para criar metas, registrar aportes e excluir.
 */
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/lib/api/client';
import { formatMoney } from '@/lib/format';
import { formatDate } from '@/lib/dates';
import { useTheme } from '@/app/providers/ThemeProvider';
import { Modal } from '@/components/ui/Modal';
import { Flag, Plus, Calendar, TrendingUp, Trash2, PiggyBank, CheckCircle2 } from 'lucide-react';
import clsx from 'clsx';

/**
 * Componente principal da página de Metas Financeiras.
 * Consome `/goals` com criação, registro de aportes e exclusão de metas.
 */
export function GoalsPage() {
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const { hideValues } = useTheme();
  const context = searchParams.get('context') || 'HOUSEHOLD';

  // Estado do modal de criação de meta
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [name, setName] = useState('');
  const [targetAmount, setTargetAmount] = useState('');
  const [targetDate, setTargetDate] = useState('');
  const [createError, setCreateError] = useState('');

  // Estado do modal de aporte
  const [contributingGoal, setContributingGoal] = useState<any | null>(null);
  const [contribAmount, setContribAmount] = useState('');
  const [contribNotes, setContribNotes] = useState('');
  const [contribError, setContribError] = useState('');

  // Consulta metas financeiras filtradas pelo contexto selecionado na URL
  const { data: goals = [], isLoading } = useQuery({
    queryKey: ['goals', context],
    queryFn: async () => {
      const res = await api.get<any>('/goals', { context });
      return Array.isArray(res) ? res : (res?.data || []);
    },
  });

  const createGoalMutation = useMutation({
    mutationFn: async () => {
      const amt = parseFloat(targetAmount);
      if (!name.trim()) throw new Error('Informe o nome da meta.');
      if (isNaN(amt) || amt <= 0) throw new Error('Informe um valor alvo maior que zero.');
      return api.post('/goals', {
        name: name.trim(),
        target_amount: amt,
        target_date: targetDate || null,
        context: context === 'CONSOLIDATED' ? 'HOUSEHOLD' : context,
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['goals'] });
      setIsCreateOpen(false);
      setName('');
      setTargetAmount('');
      setTargetDate('');
      setCreateError('');
    },
    onError: (err: any) => setCreateError(err?.message || 'Erro ao criar meta.'),
  });

  const contributeMutation = useMutation({
    mutationFn: async () => {
      const amt = parseFloat(contribAmount);
      if (isNaN(amt) || amt <= 0) throw new Error('Informe um aporte maior que zero.');
      return api.post(`/goals/${contributingGoal.id}/contributions`, {
        amount: amt,
        notes: contribNotes.trim() || null,
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['goals'] });
      setContributingGoal(null);
      setContribAmount('');
      setContribNotes('');
      setContribError('');
    },
    onError: (err: any) => setContribError(err?.message || 'Erro ao registrar aporte.'),
  });

  const deleteGoalMutation = useMutation({
    mutationFn: async (id: string) => api.delete(`/goals/${id}`),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['goals'] }),
  });

  return (
    <div className="space-y-6">
      {/* Cabeçalho com título e botão de criação de nova meta */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-text-primary tracking-tight">Metas Financeiras</h1>
          <p className="text-xs text-text-muted mt-0.5">Planeje seus objetivos e acompanhe o ritmo necessário para atingi-los</p>
        </div>

        <button
          type="button"
          onClick={() => {
            setCreateError('');
            setIsCreateOpen(true);
          }}
          className="inline-flex items-center gap-1.5 px-3 py-2 bg-primary text-white text-xs font-semibold rounded-xl hover:bg-primary-hover shadow-subtle self-start sm:self-auto"
        >
          <Plus className="w-4 h-4" />
          <span>Nova Meta</span>
        </button>
      </div>

      {/* Carregamento ou estado vazio */}
      {isLoading ? (
        <div className="bg-card border border-border rounded-card p-10 text-center text-xs text-text-muted shadow-card">
          Carregando metas...
        </div>
      ) : goals.length === 0 ? (
        <div className="bg-card border border-border rounded-card p-12 text-center shadow-card space-y-3">
          <Flag className="w-10 h-10 text-text-muted mx-auto" />
          <h3 className="text-sm font-bold text-text-primary">Nenhuma meta financeira cadastrada</h3>
          <p className="text-xs text-text-muted max-w-sm mx-auto">
            Crie metas de curto, médio e longo prazo (como Reserva de Emergência, Viagens ou Compras) para acompanhar o progresso mensal.
          </p>
          <button
            type="button"
            onClick={() => setIsCreateOpen(true)}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-primary text-white text-xs font-semibold rounded-xl hover:bg-primary-hover shadow-subtle"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Criar primeira meta</span>
          </button>
        </div>
      ) : (
        /* Grade de cartões de metas financeiras */
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {goals.map((goal: any) => {
            const percent = goal.target_amount > 0 ? (goal.current_amount / goal.target_amount) * 100 : 0;
            const isCompleted = goal.status === 'COMPLETED' || percent >= 100;

            return (
              <div
                key={goal.id}
                className="bg-card border border-border rounded-card p-4 sm:p-5 shadow-card space-y-4"
              >
                <div className="flex items-start justify-between gap-2">
                  <div className="min-w-0">
                    <span className="text-sm font-bold text-text-primary flex items-center gap-1.5">
                      <span className="truncate">{goal.name}</span>
                      {isCompleted && <CheckCircle2 className="w-4 h-4 text-income shrink-0" />}
                    </span>
                    <span className="text-xs text-text-muted flex items-center gap-1 mt-0.5">
                      <Calendar className="w-3.5 h-3.5" />
                      {goal.target_date ? `Meta para ${formatDate(goal.target_date, 'short')}` : 'Sem prazo definido'}
                    </span>
                  </div>
                  <span
                    className={clsx(
                      'px-2 py-0.5 rounded-full text-xs font-bold tabular-nums shrink-0',
                      isCompleted ? 'bg-income-bg text-income' : 'bg-primary-light text-primary'
                    )}
                  >
                    {percent.toFixed(0)}%
                  </span>
                </div>

                {/* Barra de Progresso */}
                <div className="w-full h-3 bg-surface-2 rounded-full overflow-hidden border border-border">
                  <div
                    className={clsx('h-full rounded-full transition-all duration-300', isCompleted ? 'bg-income' : 'bg-primary')}
                    style={{ width: `${Math.min(percent, 100)}%` }}
                  />
                </div>

                <div className="flex justify-between items-center text-xs">
                  <span className="text-text-muted">
                    Acumulado: <strong className="text-text-primary">{formatMoney(goal.current_amount, hideValues)}</strong>
                  </span>
                  <span className="text-text-muted">
                    Alvo: <strong className="text-text-primary">{formatMoney(goal.target_amount, hideValues)}</strong>
                  </span>
                </div>

                <div className="pt-2 border-t border-border flex flex-wrap items-center justify-between gap-2 text-xs text-text-muted">
                  <span className="flex items-center gap-1">
                    <TrendingUp className="w-3.5 h-3.5 text-income" />
                    Ritmo necessário:{' '}
                    <strong className="text-text-primary tabular-nums">
                      {formatMoney(goal.monthly_contribution_needed, hideValues)} / mês
                    </strong>
                  </span>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => {
                        setContributingGoal(goal);
                        setContribAmount('');
                        setContribNotes('');
                        setContribError('');
                      }}
                      className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-primary-light text-primary font-semibold hover:opacity-90"
                    >
                      <PiggyBank className="w-3.5 h-3.5" />
                      <span>Aportar</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        if (window.confirm(`Excluir a meta "${goal.name}" e seus aportes?`)) {
                          deleteGoalMutation.mutate(goal.id);
                        }
                      }}
                      aria-label={`Excluir meta ${goal.name}`}
                      className="p-1.5 rounded-lg text-text-muted hover:text-danger hover:bg-danger-bg"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* Modal de Nova Meta */}
      <Modal
        isOpen={isCreateOpen}
        onClose={() => setIsCreateOpen(false)}
        title="Nova Meta Financeira"
        icon={<Flag className="w-4 h-4 text-primary" />}
        maxWidthClass="max-w-sm"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createGoalMutation.mutate();
          }}
          className="space-y-3 text-xs"
        >
          <div>
            <label className="block text-text-secondary font-semibold mb-1" htmlFor="goal-name">
              Nome da Meta
            </label>
            <input
              id="goal-name"
              type="text"
              required
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Ex.: Viagem, Reserva de Emergência..."
              className="w-full bg-surface-2 border border-border rounded-xl px-3 py-2 text-text-primary"
              autoFocus
            />
          </div>
          <div>
            <label className="block text-text-secondary font-semibold mb-1" htmlFor="goal-amount">
              Valor Alvo (R$)
            </label>
            <input
              id="goal-amount"
              type="number"
              step="0.01"
              min="0.01"
              required
              value={targetAmount}
              onChange={(e) => setTargetAmount(e.target.value)}
              placeholder="Ex.: 10000.00"
              className="w-full bg-surface-2 border border-border rounded-xl px-3 py-2 text-text-primary tabular-nums"
            />
          </div>
          <div>
            <label className="block text-text-secondary font-semibold mb-1" htmlFor="goal-date">
              Data Alvo (opcional)
            </label>
            <input
              id="goal-date"
              type="date"
              value={targetDate}
              onChange={(e) => setTargetDate(e.target.value)}
              className="w-full bg-surface-2 border border-border rounded-xl px-3 py-2 text-text-primary"
            />
          </div>
          {createError && <p className="text-[11px] text-danger">{createError}</p>}
          <div className="flex justify-end gap-2 pt-2 border-t border-border">
            <button
              type="button"
              onClick={() => setIsCreateOpen(false)}
              className="px-3 py-1.5 rounded-xl border border-border text-text-secondary hover:text-text-primary"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={createGoalMutation.isPending}
              className="px-4 py-1.5 bg-primary text-white font-semibold rounded-xl hover:bg-primary-hover disabled:opacity-50"
            >
              {createGoalMutation.isPending ? 'Criando...' : 'Criar Meta'}
            </button>
          </div>
        </form>
      </Modal>

      {/* Modal de Aporte na Meta */}
      <Modal
        isOpen={!!contributingGoal}
        onClose={() => setContributingGoal(null)}
        title={`Registrar Aporte · ${contributingGoal?.name || ''}`}
        icon={<PiggyBank className="w-4 h-4 text-primary" />}
        maxWidthClass="max-w-sm"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            contributeMutation.mutate();
          }}
          className="space-y-3 text-xs"
        >
          <div>
            <label className="block text-text-secondary font-semibold mb-1" htmlFor="contrib-amount">
              Valor do Aporte (R$)
            </label>
            <input
              id="contrib-amount"
              type="number"
              step="0.01"
              min="0.01"
              required
              value={contribAmount}
              onChange={(e) => setContribAmount(e.target.value)}
              placeholder="Ex.: 500.00"
              className="w-full bg-surface-2 border border-border rounded-xl px-3 py-2 text-text-primary tabular-nums"
              autoFocus
            />
          </div>
          <div>
            <label className="block text-text-secondary font-semibold mb-1" htmlFor="contrib-notes">
              Observação (opcional)
            </label>
            <input
              id="contrib-notes"
              type="text"
              value={contribNotes}
              onChange={(e) => setContribNotes(e.target.value)}
              placeholder="Ex.: Aporte mensal"
              className="w-full bg-surface-2 border border-border rounded-xl px-3 py-2 text-text-primary"
            />
          </div>
          {contribError && <p className="text-[11px] text-danger">{contribError}</p>}
          <div className="flex justify-end gap-2 pt-2 border-t border-border">
            <button
              type="button"
              onClick={() => setContributingGoal(null)}
              className="px-3 py-1.5 rounded-xl border border-border text-text-secondary hover:text-text-primary"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={contributeMutation.isPending}
              className="px-4 py-1.5 bg-primary text-white font-semibold rounded-xl hover:bg-primary-hover disabled:opacity-50"
            >
              {contributeMutation.isPending ? 'Registrando...' : 'Registrar Aporte'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
