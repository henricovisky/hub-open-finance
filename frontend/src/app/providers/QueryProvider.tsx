/**
 * @file QueryProvider.tsx
 * @description Configuração e provedor do TanStack React Query com políticas padrão de cache e retentativa de requisições.
 */
import React from 'react';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';

// Instância global do QueryClient com staleTime de 1 min e sem retry em falhas de autenticação/autorização
const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 60 * 1000, // 1 minuto
      retry: (failureCount, error: any) => {
        // Não tentar novamente em erros 401 ou 403 para evitar loops de requisições inválidas
        if (error?.status === 401 || error?.status === 403) return false;
        return failureCount < 2;
      },
      refetchOnWindowFocus: false,
    },
  },
});

/**
 * Encapsula a árvore de componentes com o QueryClientProvider compartilhado.
 */
export function QueryProvider({ children }: { children: React.ReactNode }) {
  return <QueryClientProvider client={queryClient}>{children}</QueryClientProvider>;
}
