/**
 * @fileoverview Testes unitários e de integração da página OverviewPage (Modo Foco Visual).
 * Valida a renderização dos 3 atos narrativos, o teto semanal limitado pelo saldo
 * e o fluxo do modal rápido de visibilidade de contas com chamada PATCH.
 */
// @vitest-environment jsdom
import { describe, it, expect, vi, beforeEach } from 'vitest';
import { render, screen, waitFor, fireEvent, cleanup } from '@testing-library/react';
import { MemoryRouter } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { OverviewPage } from './OverviewPage';
import { api } from '@/lib/api/client';

// Mock do wrapper ECharts para execução determinística em ambiente jsdom (sem canvas real)
vi.mock('@/components/charts/BaseChart', () => ({
  BaseChart: ({ ariaLabel }: { ariaLabel?: string }) => (
    <div data-testid="mock-chart" aria-label={ariaLabel} />
  ),
}));

// Mock do cliente HTTP para simular respostas da API sem dependência de backend
vi.mock('@/lib/api/client', () => ({
  api: {
    get: vi.fn(),
    post: vi.fn(),
    patch: vi.fn(),
  },
}));

describe('OverviewPage (Modo Foco Visual v2.1)', () => {
  // Reinicia DOM e mocks antes de cada cenário e define respostas padrão da API
  beforeEach(() => {
    cleanup();
    vi.clearAllMocks();
    (api.get as any).mockImplementation(async (url: string) => {
      if (url === '/dashboard/weekly-pulse') {
        return {
          as_of: '2026-11-27T12:00:00Z',
          context_applied: 'HOUSEHOLD',
          scope: 'day_to_day',
          period: '2026-11',
          week_start: '2026-11-23',
          week_end: '2026-11-29',
          week_label: '23 nov – 29 nov',
          days_elapsed_in_week: 5,
          days_remaining_in_week: 2,
          spent_this_week: '240.00',
          weekly_target: '400.00',
          remaining_this_week: '160.00',
          pct_of_target: 60.0,
          target_source: 'budget',
          status: 'ON_TRACK',
          avg_previous_weeks: '320.00',
          variation_vs_prev_weeks_pct: -25.0,
          daily_breakdown: [
            { date: '2026-11-23', weekday: 'Seg', amount: '60.00', tx_count: 2, is_today: false, is_future: false },
            { date: '2026-11-27', weekday: 'Sex', amount: '80.00', tx_count: 1, is_today: true, is_future: false },
          ],
          recent_weeks: [
            { label: '02 nov', start_date: '2026-11-02', end_date: '2026-11-08', amount: '310.00', is_current: false },
            { label: 'Esta sem.', start_date: '2026-11-23', end_date: '2026-11-29', amount: '240.00', is_current: true },
          ],
          top_categories: [
            { name: '🛒 Alimentação', amount: '160.00', tx_count: 3, pct_of_week: 66.7 },
          ],
          top_transactions: [],
          story_headline: 'Semana no ritmo: você ainda tem R$ 160,00 livres de R$ 400,00 no dia a dia.',
        };
      }
      if (url === '/dashboard/overview') {
        return {
          as_of: '2026-11-27T12:00:00Z',
          context_applied: 'HOUSEHOLD',
          liquid_balance: '3200.00',
          monthly_income: '9000.00',
          monthly_expenses: '3100.00',
          monthly_net: '5900.00',
          pending_bills_amount: '450.00',
          three_month_avg_income: '8800.00',
          three_month_avg_expenses: '3600.00',
          net_worth: '25000.00',
          has_attention_connections: false,
          has_stale_connections: false,
          total_budget: '3542.00',
          month_elapsed_pct: 90.0,
          period: '2026-11',
        };
      }
      if (url === '/dashboard/cashflow') {
        return [
          { month: '2026-08', income: '8500.00', expenses: '3500.00', net: '5000.00' },
          { month: '2026-09', income: '8900.00', expenses: '3700.00', net: '5200.00' },
          { month: '2026-10', income: '9000.00', expenses: '3600.00', net: '5400.00' },
          { month: '2026-11', income: '9000.00', expenses: '3100.00', net: '5900.00' },
        ];
      }
      if (url === '/categories/summary') {
        return [
          {
            id: 'cat-1',
            name: '🛒 Alimentação',
            is_essential: true,
            budget_amount: '500.00',
            current_amount: '420.00',
            difference: '80.00',
            average_3m: '480.00',
            difference_percent: -12.5,
          },
        ];
      }
      return [];
    });
  });

  it('renderiza os 3 atos de storytelling (Pulso Semanal, Mês vs 3m e Categorias)', async () => {
    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <OverviewPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Semana no ritmo/i)).toBeDefined();
    });

    expect(screen.getByText(/1\. Esta Semana/i)).toBeDefined();
    expect(screen.getByText(/2\. Visão do Mês vs\. Últimos 3 Meses/i)).toBeDefined();
    expect(screen.getByText(/3\. Onde Foi o Dinheiro no Mês/i)).toBeDefined();
    expect(screen.getByText('No ritmo')).toBeDefined();
    expect(screen.getByText(/Mês mais leve/i)).toBeDefined();
  });

  it('renderiza indicativo de teto limitado pelo saldo quando is_balance_capped for true', async () => {
    (api.get as any).mockImplementation(async (url: string) => {
      if (url === '/dashboard/weekly-pulse') {
        return {
          as_of: '2026-11-27T12:00:00Z',
          context_applied: 'HOUSEHOLD',
          scope: 'day_to_day',
          period: '2026-11',
          week_start: '2026-11-23',
          week_end: '2026-11-29',
          week_label: '23 nov – 29 nov',
          days_elapsed_in_week: 5,
          days_remaining_in_week: 2,
          spent_this_week: '100.00',
          weekly_target: '157.51',
          planned_weekly_target: '300.00',
          remaining_this_week: '57.51',
          liquid_balance: '57.51',
          is_balance_capped: true,
          pct_of_target: 63.5,
          target_source: 'budget',
          status: 'ATTENTION',
          avg_previous_weeks: '300.00',
          variation_vs_prev_weeks_pct: null,
          daily_breakdown: [],
          recent_weeks: [],
          top_categories: [],
          top_transactions: [],
          story_headline: 'Limitado pelo saldo: você tem R$ 57,51 disponíveis até domingo (meta: R$ 300,00).',
        };
      }
      return [];
    });

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <OverviewPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    await waitFor(() => {
      expect(screen.getByText(/Limitado pelo saldo ·/i)).toBeDefined();
      expect(screen.getByText(/Teto ajustado:/i)).toBeDefined();
    });
  });

  it('exibe botão de Contas com contador de ocultas e permite alternar visibilidade', async () => {
    vi.mocked(api.get).mockImplementation(async (url: string) => {
      if (url.includes('/accounts')) {
        return [
          {
            id: 'acc-1',
            name: 'Nubank C/C',
            type: 'BANK',
            owner_context: 'HOUSEHOLD',
            is_hidden: false,
          },
          {
            id: 'acc-2',
            name: 'Nubank Cartão',
            type: 'CREDIT',
            owner_context: 'HOUSEHOLD',
            is_hidden: true,
          },
        ];
      }
      if (url.includes('/overview')) {
        return {
          total_balance: '1500.00',
          monthly_income: '5000.00',
          monthly_expenses: '3000.00',
          net_savings: '2000.00',
          three_month_avg_expenses: '2800.00',
          savings_rate_pct: 40.0,
          as_of: new Date().toISOString(),
          context_applied: 'HOUSEHOLD',
          has_stale_connections: false,
          has_attention_connections: false,
        };
      }
      if (url.includes('/weekly-pulse')) {
        return {
          week_label: '24 fev – 02 mar',
          spent_this_week: '100.00',
          weekly_target: '500.00',
          planned_weekly_target: '500.00',
          liquid_balance: '1500.00',
          is_balance_capped: false,
          remaining_this_week: '400.00',
          days_left: 6,
          daily_allowance: '66.67',
          pct_of_target: 20.0,
          status: 'ON_TRACK',
          variation_vs_prev_weeks_pct: null,
          daily_breakdown: [],
          recent_weeks: [],
          top_categories: [],
          top_transactions: [],
          story_headline: 'No ritmo esperado.',
        };
      }
      return [];
    });

    vi.mocked(api.patch).mockResolvedValue({ success: true });

    const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <OverviewPage />
        </MemoryRouter>
      </QueryClientProvider>
    );

    // Deve exibir o botão com badge de 1 oculta
    const contasBtn = await screen.findByTitle('Gerenciar visibilidade das contas');
    expect(contasBtn).toBeDefined();
    expect(await screen.findByText(/1 oculta/i)).toBeDefined();

    // Clica para abrir o modal
    fireEvent.click(contasBtn);

    // Modal deve estar visível
    expect(await screen.findByText('Gerenciar Visibilidade de Contas')).toBeDefined();
    expect(screen.getByText('Nubank C/C')).toBeDefined();
    expect(screen.getByText('Nubank Cartão')).toBeDefined();

    // Clica no botão de visibilidade da conta visível para ocultar
    const visivelBtn = screen.getByTitle('Clique para ocultar');
    fireEvent.click(visivelBtn);

    await waitFor(() => {
      expect(api.patch).toHaveBeenCalledWith('/accounts/acc-1', { is_hidden: true });
    });
  });
});
