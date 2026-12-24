/**
 * @file permissions.ts
 * @description Tipos, cálculo e contexto React de permissões RBAC para papéis ADMIN e MEMBER e contextos financeiros.
 */
import { createContext, useContext } from 'react';

/** Papéis de usuário reconhecidos pelo controle de acesso. */
export type UserRole = 'ADMIN' | 'MEMBER';

/** Contextos financeiros de segregação de contas e visão consolidada. */
export type FinancialContext = 'HOUSEHOLD' | 'PERSONAL' | 'INVESTMENT' | 'WORK' | 'CONSOLIDATED' | 'OTHER';

/** Representação do usuário autenticado retornada por /auth/me. */
export interface CurrentUser {
  id: string;
  name: string;
  email: string;
  role: UserRole;
  is_active: boolean;
}

/** Matriz de permissões calculada para o usuário corrente. */
export interface Permissions {
  isAdmin: boolean;
  isMember: boolean;
  canAccessPersonal: boolean;
  canManageConnections: boolean;
  allowedContexts: FinancialContext[];
  canAccessContext: (ctx: FinancialContext | string) => boolean;
  canViewAccount: (accContextOrId?: string) => boolean;
  canAccessFeature: (feature: string) => boolean;
}

/**
 * Deriva as permissões de acesso a contextos, contas e funcionalidades com base no papel do usuário.
 * Usuários não autenticados recebem apenas acesso restrito de fallback ao contexto HOUSEHOLD.
 */
export function computePermissions(user: CurrentUser | null): Permissions {
  if (!user) {
    return {
      isAdmin: false,
      isMember: false,
      canAccessPersonal: false,
      canManageConnections: false,
      allowedContexts: ['HOUSEHOLD'],
      canAccessContext: (ctx) => ctx === 'HOUSEHOLD',
      canViewAccount: () => false,
      canAccessFeature: () => false,
    };
  }

  const isAdmin = user.role === 'ADMIN';

  return {
    isAdmin,
    isMember: user.role === 'MEMBER',
    canAccessPersonal: isAdmin,
    canManageConnections: isAdmin,
    allowedContexts: isAdmin
      ? ['CONSOLIDATED', 'HOUSEHOLD', 'PERSONAL', 'INVESTMENT', 'WORK']
      : ['HOUSEHOLD'],
    canAccessContext: (ctx) => {
      if (isAdmin) return true;
      return ctx === 'HOUSEHOLD' || ctx === 'CONSOLIDATED';
    },
    canViewAccount: () => true,
    canAccessFeature: (feature) => {
      if (isAdmin) return true;
      if (feature === 'admin' || feature === 'connections' || feature === 'reset-data') return false;
      return true;
    },
  };
}

/** Contexto React que disponibiliza as permissões calculadas em toda a árvore da aplicação. */
export const PermissionsContext = createContext<Permissions>({
  isAdmin: false,
  isMember: false,
  canAccessPersonal: false,
  canManageConnections: false,
  allowedContexts: ['HOUSEHOLD'],
  canAccessContext: () => false,
  canViewAccount: () => false,
  canAccessFeature: () => false,
});

/** Hook utilitário para consultar as permissões RBAC atuais. */
export function usePermissions(): Permissions {
  return useContext(PermissionsContext);
}
