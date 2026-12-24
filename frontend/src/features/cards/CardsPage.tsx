/**
 * @fileoverview Página de Cartões de Crédito.
 * Permite selecionar um cartão conectado, acompanhar a fatura aberta, visualizar o
 * percentual de uso do limite e listar os lançamentos e parcelas da fatura atual.
 */
import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import { api } from '@/lib/api/client';
import { KpiCard } from '@/components/ui/KpiCard';
import { formatMoney } from '@/lib/format';
import { useTheme } from '@/app/providers/ThemeProvider';
import { CreditCard, Calendar, ShoppingBag, ShieldCheck, Tag } from 'lucide-react';
import clsx from 'clsx';

/**
 * Componente principal da página de Cartões de Crédito.
 * Gerencia o cartão ativo selecionado e consulta faturas e transações associadas.
 */
export function CardsPage() {
  const [searchParams] = useSearchParams();
  const { hideValues } = useTheme();
  const context = searchParams.get('context') || 'HOUSEHOLD';

  // ID do cartão selecionado manualmente pelo usuário (vazio = seleciona o primeiro da lista)
  const [selectedCardId, setSelectedCardId] = useState<string>('');

  // Busca lista de cartões de crédito filtrada pelo contexto ativo
  const { data: cards = [], isLoading } = useQuery({
    queryKey: ['cards-list', context],
    queryFn: async () => {
      try {
        const res = await api.get<any>('/cards', { context });
        const list = Array.isArray(res) ? res : (res?.data || []);
        // Se a lista estiver vazia para o contexto atual mas o usuário estiver testando ou em contexto sem cartões, busca todos os cartões autorizados
        if (list.length === 0 && context !== 'CONSOLIDATED') {
          const fallback = await api.get<any>('/cards');
          const allCards = Array.isArray(fallback) ? fallback : (fallback?.data || []);
          return allCards;
        }
        return list;
      } catch {
        return [];
      }
    },
  });

  // Resolve o cartão atualmente selecionado (ou o primeiro disponível como padrão)
  const activeCardId = selectedCardId || (cards.length > 0 ? cards[0].id : '');
  const currentCard = cards.find((c: any) => c.id === activeCardId) || null;

  // Busca transações recentes vinculadas ao cartão selecionado
  const { data: cardTransactions = [] } = useQuery({
    queryKey: ['card-transactions', currentCard?.id || currentCard?.account_id],
    enabled: !!(currentCard?.id || currentCard?.account_id),
    queryFn: async () => {
      try {
        const accId = currentCard.account_id || currentCard.id;
        const res = await api.get<any>('/transactions', {
          account_id: accId,
          page_size: 50,
        });
        return res?.results || res?.data || res?.items || (Array.isArray(res) ? res : []);
      } catch {
        return [];
      }
    },
  });

  // Cálculos numéricos para exibição da barra de utilização do limite (sempre em valor absoluto)
  const limitUsedNum = Math.abs(parseFloat(currentCard?.current_balance || '0') || 0);
  const limitTotalNum = Math.abs(parseFloat(currentCard?.credit_limit || '0') || 0);
  const availableLimitNum =
    currentCard?.available_limit != null && currentCard?.available_limit !== ''
      ? Math.max(0, parseFloat(currentCard.available_limit))
      : Math.max(0, limitTotalNum - limitUsedNum);
  const limitPercent = limitTotalNum > 0 ? (limitUsedNum / limitTotalNum) * 100 : 0;

  return (
    <div className="space-y-6">
      {/* Cabeçalho da página */}
      <div>
        <h1 className="text-xl sm:text-2xl font-bold text-text-primary tracking-tight">Cartões de Crédito</h1>
        <p className="text-xs text-text-muted mt-0.5">Acompanhamento de faturas abertas, limites e lançamentos</p>
      </div>

      {cards.length === 0 ? (
        <div className="bg-card border border-border rounded-card p-12 text-center shadow-card space-y-3">
          <CreditCard className="w-10 h-10 text-text-muted mx-auto" />
          <h3 className="text-sm font-bold text-text-primary">Nenhum cartão de crédito conectado</h3>
          <p className="text-xs text-text-muted max-w-sm mx-auto">
            Conecte suas contas bancárias na aba Conexões & Admin para visualizar faturas, limites e compras parceladas.
          </p>
        </div>
      ) : (
        <>
          {/* Seletor Visual de Cartões */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-4">
            {cards.map((card: any) => {
              const isSelected = card.id === currentCard?.id;
              const cardLastFour = card.last_four_digits || (card.name?.toLowerCase().includes('rico') ? 'Visa' : 'Master');
              const cardBillAbs = Math.abs(parseFloat(card.current_balance || '0') || 0);
              return (
                <div
                  key={card.id}
                  onClick={() => setSelectedCardId(card.id)}
                  style={
                    isSelected
                      ? { background: 'linear-gradient(135deg, var(--color-primary), var(--color-primary-active))' }
                      : undefined
                  }
                  className={clsx(
                    'cursor-pointer p-4 sm:p-5 rounded-2xl border transition-all relative overflow-hidden select-none',
                    isSelected
                      ? 'text-white border-primary shadow-elevated'
                      : 'bg-card border-border hover:border-primary/50 text-text-primary shadow-card'
                  )}
                >
                  <div className="flex items-center justify-between mb-4">
                    <span className="text-xs font-semibold">{card.name}</span>
                    <CreditCard className="w-5 h-5 opacity-80" />
                  </div>
                  <div className="text-lg sm:text-xl font-bold tabular-nums tracking-wider mb-3">
                    •••• •••• •••• {cardLastFour}
                  </div>
                  <div
                    className={clsx(
                      'flex items-center justify-between text-xs opacity-90 pt-2 border-t',
                      isSelected ? 'border-white/25' : 'border-border'
                    )}
                  >
                    <span>Fatura Aberta:</span>
                    <span className="font-bold tabular-nums">
                      {formatMoney(cardBillAbs, hideValues)}
                    </span>
                  </div>
                </div>
              );
            })}
          </div>

          {/* Detalhes do Cartão Selecionado */}
          {currentCard && (
            <div className="space-y-5">
              {/* KPIs do Cartão */}
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 sm:gap-4">
                <KpiCard
                  title="Fatura Atual Aberta"
                  value={limitUsedNum}
                  icon={<CreditCard className="w-4 h-4 text-primary" />}
                  subtitle={`Fechamento estimado: Dia ${currentCard.closing_day || '—'}`}
                />
                <KpiCard
                  title="Limite Disponível"
                  value={limitTotalNum > 0 ? availableLimitNum : limitUsedNum}
                  icon={<ShieldCheck className="w-4 h-4 text-income" />}
                  subtitle={limitTotalNum > 0 ? `Limite total: ${formatMoney(limitTotalNum, hideValues)}` : 'Limite total gerido pelo banco emissor'}
                />
                <KpiCard
                  title="Vencimento da Fatura"
                  valueFormat="text"
                  value={currentCard.due_day ? `Dia ${currentCard.due_day}` : '—'}
                  icon={<Calendar className="w-4 h-4 text-warning" />}
                  subtitle="Data de liquidação da fatura mensal"
                />
              </div>

              {/* Utilização do Limite / Resumo de Consumo */}
              <div className="bg-card border border-border rounded-card p-4 sm:p-5 shadow-card space-y-3">
                <div className="flex items-center justify-between text-xs">
                  <span className="font-bold text-text-primary">Consumo da Fatura Aberta</span>
                  <span className="font-bold tabular-nums text-text-primary">
                    {limitTotalNum > 0 ? `${limitPercent.toFixed(1)}% do limite total` : formatMoney(limitUsedNum, hideValues)}
                  </span>
                </div>

                {/* Barra de Progresso */}
                <div className="w-full h-3 bg-surface-2 rounded-full overflow-hidden border border-border">
                  <div
                    className={clsx(
                      'h-full transition-all duration-300 rounded-full',
                      limitTotalNum > 0
                        ? limitPercent > 80 ? 'bg-danger' : limitPercent > 50 ? 'bg-warning' : 'bg-primary'
                        : 'bg-primary'
                    )}
                    style={{ width: `${limitTotalNum > 0 ? Math.min(limitPercent, 100) : 100}%` }}
                  />
                </div>

                <div className="flex justify-between text-[11px] text-text-muted">
                  <span>Fatura Atual: {formatMoney(limitUsedNum, hideValues)}</span>
                  <span>{limitTotalNum > 0 ? `Disponível: ${formatMoney(availableLimitNum, hideValues)}` : `Status: Ativo`}</span>
                </div>
              </div>

              {/* Compras Recentes do Cartão e Parcelas (G-10) */}
              <div className="bg-card border border-border rounded-card p-4 sm:p-5 shadow-card">
                <div className="flex items-center justify-between pb-3 border-b border-border">
                  <div className="flex items-center gap-2">
                    <ShoppingBag className="w-4 h-4 text-primary" />
                    <h3 className="text-sm font-bold text-text-primary">Compras na Fatura Atual</h3>
                  </div>
                  <span className="text-xs text-text-muted">
                    {cardTransactions.length} lançamento{cardTransactions.length === 1 ? '' : 's'}
                  </span>
                </div>

                {cardTransactions.length === 0 ? (
                  <div className="py-6 text-center text-xs text-text-muted">
                    Nenhuma compra registrada nesta fatura.
                  </div>
                ) : (
                  <div className="divide-y divide-border/60 mt-2">
                    {cardTransactions.map((item: any) => (
                      <div key={item.id} className="flex items-center justify-between py-2.5 text-xs">
                        <div className="min-w-0">
                          <div className="flex items-center gap-2">
                            <span className="font-semibold text-text-primary truncate">{item.description}</span>
                            {item.installment_number && (
                              <span className="px-1.5 py-0.2 bg-primary-light text-primary text-[10px] font-bold rounded">
                                {item.installment_number}/{item.installment_total}
                              </span>
                            )}
                          </div>
                          <span className="text-[11px] text-text-muted">
                            {item.date?.split('T')[0] || ''} • {item.provider_category || 'Geral'}
                          </span>
                        </div>
                        <span className="font-bold tabular-nums text-text-primary whitespace-nowrap pl-3">
                          {formatMoney(item.amount, hideValues)}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            </div>
          )}
        </>
      )}
    </div>
  );
}
