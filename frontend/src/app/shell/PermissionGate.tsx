/**
 * @file PermissionGate.tsx
 * @description Componente declarativo de guarda RBAC para renderização condicional por papel de admin, contexto, conta ou feature.
 */
import React from 'react';
import { usePermissions, FinancialContext } from '@/lib/permissions';

/** Props de controle de acesso do PermissionGate. */
interface PermissionGateProps {
  children: React.ReactNode;
  fallback?: React.ReactNode;
  requireAdmin?: boolean;
  context?: FinancialContext;
  accountId?: string;
  feature?: string;
}

/**
 * Avalia todas as restrições declaradas e renderiza `children` apenas quando o usuário possui permissão;
 * caso contrário, exibe `fallback` (padrão null).
 */
export function PermissionGate({
  children,
  fallback = null,
  requireAdmin,
  context,
  accountId,
  feature,
}: PermissionGateProps) {
  const { isAdmin, canAccessContext, canViewAccount, canAccessFeature } = usePermissions();

  if (requireAdmin && !isAdmin) {
    return <>{fallback}</>;
  }

  if (context && !canAccessContext(context)) {
    return <>{fallback}</>;
  }

  if (accountId && !canViewAccount(accountId)) {
    return <>{fallback}</>;
  }

  if (feature && !canAccessFeature(feature)) {
    return <>{fallback}</>;
  }

  return <>{children}</>;
}
