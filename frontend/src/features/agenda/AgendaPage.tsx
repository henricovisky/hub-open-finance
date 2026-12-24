/**
 * @fileoverview Página de Agenda & Projeção financeira.
 * Exibe o calendário mensal de vencimentos e a linha do tempo dos próximos 30 dias,
 * permitindo cadastrar recorrências e confirmar ou dispensar itens estimados.
 */
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/lib/api/client';
import { CalendarMonth } from '@/components/timeline/CalendarMonth';
import { Timeline, TimelineItem } from '@/components/timeline/Timeline';
import { Modal } from '@/components/ui/Modal';
import { formatMoney } from '@/lib/format';
import { useTheme } from '@/app/providers/ThemeProvider';
import { HelpCircle, Plus, Check, X, CalendarDays } from 'lucide-react';

/**
 * Componente principal da página de Agenda & Projeção.
 * Consulta faturas e recorrências reais em `/agenda` conforme contexto e filtro de estimativas.
 */
export function AgendaPage() {
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const { hideValues } = useTheme();
  const [includeEstimates, setIncludeEstimates] = useState(true);
  const [isCreateOpen, setIsCreateOpen] = useState(false);
  const [descriptionPattern, setDescriptionPattern] = useState('');
  const [expectedAmount, setExpectedAmount] = useState('');
  const [dayOfMonth, setDayOfMonth] = useState('10');
  const [formError, setFormError] = useState('');

  const context = searchParams.get('context') || 'HOUSEHOLD';

  // Busca eventos reais (faturas pendentes + regras recorrentes) da API
  const { data: events = [], isLoading } = useQuery({
    queryKey: ['agenda-events', context, includeEstimates],
    queryFn: async () => {
      const res = await api.get<any>('/agenda', {
        context,
        days: 30,
        include_estimates: includeEstimates,
      });
      return Array.isArray(res) ? res : (res?.data || []);
    },
  });

  const createRuleMutation = useMutation({
    mutationFn: async () => {
      const amount = parseFloat(expectedAmount);
      const day = parseInt(dayOfMonth, 10);
      if (!descriptionPattern.trim()) throw new Error('Informe a descrição da recorrência.');
      if (isNaN(amount) || amount <= 0) throw new Error('Informe um valor maior que zero.');
      if (isNaN(day) || day < 1 || day > 31) throw new Error('Dia do mês deve estar entre 1 e 31.');
      return api.post('/agenda/recurring', {
        description_pattern: descriptionPattern.trim(),
        expected_amount: amount,
        day_of_month: day,
        context: context === 'CONSOLIDATED' ? 'HOUSEHOLD' : context,
      });
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['agenda-events'] });
      setIsCreateOpen(false);
      setDescriptionPattern('');
      setExpectedAmount('');
      setDayOfMonth('10');
      setFormError('');
    },
    onError: (err: any) => setFormError(err?.message || 'Erro ao criar recorrência.'),
  });

  const updateRuleStatusMutation = useMutation({
    mutationFn: async ({ ruleId, status }: { ruleId: string; status: 'CONFIRMED' | 'DISMISSED' }) =>
      api.patch(`/agenda/recurring/${ruleId}`, { status }),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['agenda-events'] }),
  });

  const commitments: TimelineItem[] = events.map((e: any) => ({
    id: e.id,
    kind: e.type || 'TRANSACTION',
    date: e.date,
    title: e.title || e.description,
    amount: e.amount,
    certainty: e.certainty || 'CONFIRMED',
  }));

  const estimatedEvents = events.filter((e: any) => e.certainty === 'ESTIMATED' && e.rule_id);

  return (
    <div className="space-y-6">
      {/* Cabeçalho com filtro de estimativas e botão para nova recorrência */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-text-primary tracking-tight">Agenda & Projeção</h1>
          <p className="text-xs text-text-muted mt-0.5">Calendário de vencimentos e previsão de compromissos futuros</p>
        </div>

        <div className="flex flex-wrap items-center gap-2 self-start sm:self-auto">
          <label className="flex items-center gap-2 text-xs font-semibold text-text-secondary cursor-pointer select-none bg-surface-2 border border-border px-3 py-1.5 rounded-xl">
            <input
              type="checkbox"
              checked={includeEstimates}
              onChange={(e) => setIncludeEstimates(e.target.checked)}
              className="rounded text-primary focus:ring-0"
            />
            <span>Incluir estimativas e recorrências</span>
          </label>
          <button
            type="button"
            onClick={() => {
              setFormError('');
              setIsCreateOpen(true);
            }}
            className="inline-flex items-center gap-1.5 px-3 py-1.5 bg-primary text-white text-xs font-semibold rounded-xl hover:bg-primary-hover shadow-subtle"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Nova Recorrência</span>
          </button>
        </div>
      </div>

      {/* Sugestões estimadas aguardando confirmação ou dispensa */}
      {estimatedEvents.length > 0 && (
        <div className="bg-card border border-border rounded-card p-4 shadow-card space-y-2.5">
          <h2 className="text-xs font-bold text-text-primary uppercase tracking-wider">
            Recorrências estimadas para revisar
          </h2>
          <div className="space-y-2">
            {estimatedEvents.map((ev: any) => (
              <div
                key={ev.id}
                className="flex flex-wrap items-center justify-between gap-2 p-2.5 rounded-xl bg-surface-2 border border-border text-xs"
              >
                <div>
                  <span className="font-semibold text-text-primary">{ev.title}</span>
                  <span className="text-text-muted ml-2">
                    {ev.date} · {formatMoney(ev.amount, hideValues)}
                  </span>
                </div>
                <div className="flex items-center gap-1.5">
                  <button
                    type="button"
                    onClick={() => updateRuleStatusMutation.mutate({ ruleId: ev.rule_id, status: 'CONFIRMED' })}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-income-bg text-income font-semibold"
                  >
                    <Check className="w-3 h-3" />
                    Confirmar
                  </button>
                  <button
                    type="button"
                    onClick={() => updateRuleStatusMutation.mutate({ ruleId: ev.rule_id, status: 'DISMISSED' })}
                    className="inline-flex items-center gap-1 px-2.5 py-1 rounded-lg bg-danger-bg text-danger font-semibold"
                  >
                    <X className="w-3 h-3" />
                    Dispensar
                  </button>
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Grid: Calendário + Timeline de Compromissos */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-7">
          <CalendarMonth events={events} />
        </div>

        <div className="lg:col-span-5 bg-card border border-border rounded-card p-4 sm:p-5 shadow-card">
          <div className="flex items-center justify-between pb-3 border-b border-border mb-4">
            <h3 className="text-sm font-bold text-text-primary">Próximos 30 Dias</h3>
            <span className="text-xs text-text-muted">{commitments.length} eventos</span>
          </div>
          {isLoading ? (
            <div className="py-8 text-center text-xs text-text-muted">Carregando compromissos...</div>
          ) : commitments.length === 0 ? (
            <div className="py-8 text-center text-xs text-text-muted">
              Nenhum vencimento ou compromisso agendado para os próximos 30 dias.
            </div>
          ) : (
            <Timeline items={commitments} />
          )}
        </div>
      </div>

      {/* Painel Explicativo */}
      <div className="bg-surface-2 border border-border rounded-2xl p-4 sm:p-5 text-xs text-text-secondary space-y-2">
        <div className="flex items-center gap-2 font-bold text-text-primary">
          <HelpCircle className="w-4 h-4 text-primary" />
          <span>Como calculamos as projeções e vencimentos?</span>
        </div>
        <p className="leading-relaxed text-[11px]">
          As projeções combinam faturas de cartão de crédito abertas e fechadas obtidas via Open Finance com regras de recorrência cadastradas ou identificadas automaticamente. Compromissos estimados aparecem sinalizados como <strong>ESTIMADO</strong> até serem confirmados ou dispensados por você.
        </p>
      </div>

      {/* Modal de Nova Recorrência */}
      <Modal
        isOpen={isCreateOpen}
        onClose={() => setIsCreateOpen(false)}
        title="Nova Recorrência Mensal"
        icon={<CalendarDays className="w-4 h-4 text-primary" />}
        maxWidthClass="max-w-sm"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            createRuleMutation.mutate();
          }}
          className="space-y-3 text-xs"
        >
          <div>
            <label className="block text-text-secondary font-semibold mb-1" htmlFor="rec-desc">
              Descrição
            </label>
            <input
              id="rec-desc"
              type="text"
              required
              value={descriptionPattern}
              onChange={(e) => setDescriptionPattern(e.target.value)}
              placeholder="Ex.: Internet Fibra, Aluguel..."
              className="w-full bg-surface-2 border border-border rounded-xl px-3 py-2 text-text-primary"
              autoFocus
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-text-secondary font-semibold mb-1" htmlFor="rec-amount">
                Valor Previsto (R$)
              </label>
              <input
                id="rec-amount"
                type="number"
                step="0.01"
                min="0.01"
                required
                value={expectedAmount}
                onChange={(e) => setExpectedAmount(e.target.value)}
                placeholder="150.00"
                className="w-full bg-surface-2 border border-border rounded-xl px-3 py-2 text-text-primary tabular-nums"
              />
            </div>
            <div>
              <label className="block text-text-secondary font-semibold mb-1" htmlFor="rec-day">
                Dia do Vencimento
              </label>
              <input
                id="rec-day"
                type="number"
                min="1"
                max="31"
                required
                value={dayOfMonth}
                onChange={(e) => setDayOfMonth(e.target.value)}
                className="w-full bg-surface-2 border border-border rounded-xl px-3 py-2 text-text-primary tabular-nums"
              />
            </div>
          </div>
          {formError && <p className="text-[11px] text-danger">{formError}</p>}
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
              disabled={createRuleMutation.isPending}
              className="px-4 py-1.5 bg-primary text-white font-semibold rounded-xl hover:bg-primary-hover disabled:opacity-50"
            >
              {createRuleMutation.isPending ? 'Salvando...' : 'Salvar Recorrência'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
