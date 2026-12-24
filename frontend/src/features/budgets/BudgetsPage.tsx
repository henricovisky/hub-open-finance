/**
 * @fileoverview Página de Orçamentos mensais por categoria.
 * Apresenta limites configurados, progresso de consumo, projeção linear até o fim
 * do mês e fluxo completo de criação, edição e remoção de limites.
 */
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { api } from '@/lib/api/client';
import { formatMoney } from '@/lib/format';
import { useTheme } from '@/app/providers/ThemeProvider';
import { Modal } from '@/components/ui/Modal';
import { Target, AlertTriangle, Plus, Pencil, Trash2 } from 'lucide-react';
import clsx from 'clsx';

/**
 * Componente principal da página de Orçamentos.
 * Carrega os orçamentos reais da API (`/budgets`) e permite gerenciar tetos mensais por categoria.
 */
export function BudgetsPage() {
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const { hideValues } = useTheme();
  const context = searchParams.get('context') || 'HOUSEHOLD';
  const period = searchParams.get('period') || undefined;

  const [isModalOpen, setIsModalOpen] = useState(false);
  const [editingBudget, setEditingBudget] = useState<any | null>(null);
  const [selectedCategoryId, setSelectedCategoryId] = useState('');
  const [newCategoryName, setNewCategoryName] = useState('');
  const [limitValue, setLimitValue] = useState('');
  const [isEssential, setIsEssential] = useState(true);
  const [formError, setFormError] = useState('');

  // Consulta os orçamentos cadastrados para o contexto e período ativos
  const { data: budgets = [], isLoading } = useQuery({
    queryKey: ['budgets', context, period],
    queryFn: async () => {
      const res = await api.get<any>('/budgets', { context, period });
      return Array.isArray(res) ? res : (res?.data || []);
    },
  });

  // Carrega categorias disponíveis para seleção rápida no modal de criação
  const { data: categories = [] } = useQuery({
    queryKey: ['categories-entities', context],
    queryFn: async () => {
      const res = await api.get<any>('/categories', { context });
      return Array.isArray(res) ? res : (res?.data || []);
    },
  });

  const invalidateAll = () => {
    queryClient.invalidateQueries({ queryKey: ['budgets'] });
    queryClient.invalidateQueries({ queryKey: ['overview'] });
    queryClient.invalidateQueries({ queryKey: ['categories-full'] });
    queryClient.invalidateQueries({ queryKey: ['categories-summary'] });
  };

  // Mutação de criação/definição ou edição de limite de orçamento
  const saveMutation = useMutation({
    mutationFn: async () => {
      const parsedLimit = parseFloat(limitValue);
      if (isNaN(parsedLimit) || parsedLimit <= 0) {
        throw new Error('Informe um limite mensal maior que zero.');
      }
      if (editingBudget) {
        return api.patch(`/budgets/${editingBudget.category_id}`, { limit: parsedLimit });
      }
      const targetContext = context === 'CONSOLIDATED' ? 'HOUSEHOLD' : context;
      if (selectedCategoryId) {
        return api.post('/budgets', {
          category_id: selectedCategoryId,
          context: targetContext,
          limit: parsedLimit,
          is_essential: isEssential,
        });
      }
      if (!newCategoryName.trim()) {
        throw new Error('Selecione uma categoria existente ou informe um nome novo.');
      }
      return api.post('/budgets', {
        name: newCategoryName.trim(),
        context: targetContext,
        limit: parsedLimit,
        is_essential: isEssential,
      });
    },
    onSuccess: () => {
      invalidateAll();
      closeModal();
    },
    onError: (err: any) => setFormError(err?.message || 'Erro ao salvar orçamento.'),
  });

  // Mutação para remover o teto de orçamento (zera `budget_amount` preservando a categoria)
  const deleteMutation = useMutation({
    mutationFn: async (categoryId: string) => api.delete(`/budgets/${categoryId}`),
    onSuccess: () => invalidateAll(),
  });

  const openCreate = () => {
    setEditingBudget(null);
    setSelectedCategoryId('');
    setNewCategoryName('');
    setLimitValue('');
    setIsEssential(true);
    setFormError('');
    setIsModalOpen(true);
  };

  const openEdit = (b: any) => {
    setEditingBudget(b);
    setLimitValue(String(b.limit));
    setFormError('');
    setIsModalOpen(true);
  };

  const closeModal = () => {
    setIsModalOpen(false);
    setEditingBudget(null);
    setFormError('');
  };

  return (
    <div className="space-y-6">
      {/* Cabeçalho da página e ação para criação de novo orçamento */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-text-primary tracking-tight">Orçamentos</h1>
          <p className="text-xs text-text-muted mt-0.5">Defina limites mensais e acompanhe o ritmo de consumo</p>
        </div>

        <button
          type="button"
          onClick={openCreate}
          className="inline-flex items-center gap-1.5 px-3 py-2 bg-primary text-white text-xs font-semibold rounded-xl hover:bg-primary-hover shadow-subtle self-start sm:self-auto"
        >
          <Plus className="w-4 h-4" />
          <span>Novo Orçamento</span>
        </button>
      </div>

      {/* Estado de carregamento ou vazio */}
      {isLoading ? (
        <div className="bg-card border border-border rounded-card p-10 text-center text-xs text-text-muted shadow-card">
          Carregando orçamentos...
        </div>
      ) : budgets.length === 0 ? (
        <div className="bg-card border border-border rounded-card p-12 text-center shadow-card space-y-3">
          <Target className="w-10 h-10 text-text-muted mx-auto" />
          <h3 className="text-sm font-bold text-text-primary">Nenhum orçamento configurado</h3>
          <p className="text-xs text-text-muted max-w-sm mx-auto">
            Defina limites de despesas por categoria para receber alertas antes de estourar seu teto mensal.
          </p>
          <button
            type="button"
            onClick={openCreate}
            className="inline-flex items-center gap-1.5 px-3.5 py-2 bg-primary text-white text-xs font-semibold rounded-xl hover:bg-primary-hover shadow-subtle"
          >
            <Plus className="w-3.5 h-3.5" />
            <span>Configurar primeiro orçamento</span>
          </button>
        </div>
      ) : (
        /* Grade de cartões de orçamento */
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
          {budgets.map((b: any) => {
            const percent = b.limit > 0 ? (b.spent / b.limit) * 100 : 0;
            const isOver = percent >= 100;
            const isWarning = percent >= 80 && !isOver;

            return (
              <div
                key={b.id}
                className="bg-card border border-border rounded-card p-4 sm:p-5 shadow-card space-y-3"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="text-sm font-bold text-text-primary truncate">{b.category}</span>
                  <div className="flex items-center gap-1.5 shrink-0">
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
                    <button
                      type="button"
                      onClick={() => openEdit(b)}
                      aria-label={`Editar orçamento ${b.category}`}
                      className="p-1 rounded-md text-text-muted hover:text-primary hover:bg-surface-2 transition-colors"
                    >
                      <Pencil className="w-3.5 h-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        if (window.confirm(`Remover o limite de orçamento de "${b.category}"?`)) {
                          deleteMutation.mutate(b.category_id);
                        }
                      }}
                      aria-label={`Remover orçamento ${b.category}`}
                      className="p-1 rounded-md text-text-muted hover:text-danger hover:bg-danger-bg transition-colors"
                    >
                      <Trash2 className="w-3.5 h-3.5" />
                    </button>
                  </div>
                </div>

                {/* Barra de Progresso */}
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

      {/* Modal de Criação / Edição de Orçamento */}
      <Modal
        isOpen={isModalOpen}
        onClose={closeModal}
        title={editingBudget ? `Editar Orçamento: ${editingBudget.category}` : 'Novo Orçamento Mensal'}
        icon={<Target className="w-4 h-4 text-primary" />}
        maxWidthClass="max-w-sm"
      >
        <form
          onSubmit={(e) => {
            e.preventDefault();
            saveMutation.mutate();
          }}
          className="space-y-3 text-xs"
        >
          {!editingBudget && (
            <>
              <div>
                <label className="block text-text-secondary font-semibold mb-1" htmlFor="budget-category">
                  Categoria existente
                </label>
                <select
                  id="budget-category"
                  value={selectedCategoryId}
                  onChange={(e) => {
                    setSelectedCategoryId(e.target.value);
                    if (e.target.value) setNewCategoryName('');
                  }}
                  className="w-full bg-surface-2 border border-border rounded-xl px-3 py-2 text-text-primary"
                >
                  <option value="">Ou crie uma nova abaixo...</option>
                  {categories.map((cat: any) => (
                    <option key={cat.id} value={cat.id}>
                      {cat.name}
                    </option>
                  ))}
                </select>
              </div>

              {!selectedCategoryId && (
                <>
                  <div>
                    <label className="block text-text-secondary font-semibold mb-1" htmlFor="budget-new-name">
                      Nome da nova categoria
                    </label>
                    <input
                      id="budget-new-name"
                      type="text"
                      value={newCategoryName}
                      onChange={(e) => setNewCategoryName(e.target.value)}
                      placeholder="Ex.: Farmácia, Transporte..."
                      className="w-full bg-surface-2 border border-border rounded-xl px-3 py-2 text-text-primary"
                    />
                  </div>
                  <div className="grid grid-cols-2 gap-2">
                    <button
                      type="button"
                      onClick={() => setIsEssential(true)}
                      className={clsx(
                        'p-2 rounded-xl border text-center font-semibold',
                        isEssential ? 'bg-primary-light border-primary text-primary' : 'bg-surface-2 border-border text-text-muted'
                      )}
                    >
                      Essencial
                    </button>
                    <button
                      type="button"
                      onClick={() => setIsEssential(false)}
                      className={clsx(
                        'p-2 rounded-xl border text-center font-semibold',
                        !isEssential ? 'bg-warning-bg border-warning text-warning' : 'bg-surface-2 border-border text-text-muted'
                      )}
                    >
                      Estilo de Vida
                    </button>
                  </div>
                </>
              )}
            </>
          )}

          <div>
            <label className="block text-text-secondary font-semibold mb-1" htmlFor="budget-limit">
              Limite Mensal (R$)
            </label>
            <input
              id="budget-limit"
              type="number"
              step="0.01"
              min="0.01"
              required
              value={limitValue}
              onChange={(e) => setLimitValue(e.target.value)}
              placeholder="Ex.: 1200.00"
              className="w-full bg-surface-2 border border-border rounded-xl px-3 py-2 text-text-primary tabular-nums"
              autoFocus
            />
          </div>

          {formError && <p className="text-[11px] text-danger">{formError}</p>}

          <div className="flex justify-end gap-2 pt-2 border-t border-border">
            <button
              type="button"
              onClick={closeModal}
              className="px-3 py-1.5 rounded-xl border border-border text-text-secondary hover:text-text-primary"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={saveMutation.isPending}
              className="px-4 py-1.5 bg-primary text-white font-semibold rounded-xl hover:bg-primary-hover disabled:opacity-50"
            >
              {saveMutation.isPending ? 'Salvando...' : 'Salvar'}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
