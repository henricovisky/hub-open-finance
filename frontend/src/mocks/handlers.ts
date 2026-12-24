/**
 * @file handlers.ts
 * @description Handlers HTTP do Mock Service Worker (MSW) simulando endpoints de autenticação e série de fluxo de caixa.
 */
import { http, HttpResponse } from 'msw';
import { mockAdminUser } from './fixtures/auth';
import { mockCashflowSeries } from './fixtures/cashflow';

/** Lista de interceptadores MSW para uso em testes ou desenvolvimento isolado. */
export const handlers = [
  // Retorna o perfil mockado do usuário administrador autenticado
  http.get('/api/v1/auth/me', () => {
    return HttpResponse.json({
      status: 'success',
      data: mockAdminUser,
    });
  }),

  // Retorna a série temporal simulada de fluxo de caixa (G-01) respeitando ?context=
  http.get('/api/v1/cashflow/series', ({ request }) => {
    const url = new URL(request.url);
    const context = url.searchParams.get('context') || 'HOUSEHOLD';
    return HttpResponse.json({
      ...mockCashflowSeries,
      context,
    });
  }),
];
