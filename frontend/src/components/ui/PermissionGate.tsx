/**
 * @file PermissionGate.tsx
 * @description Guarda de rota baseado em RBAC que bloqueia acesso a telas administrativas ou restritas para perfis sem permissão.
 */
import React from 'react';
import { Link } from 'react-router-dom';
import { ShieldAlert, ArrowLeft } from 'lucide-react';
import { usePermissions } from '@/lib/permissions';

/** Props do componente PermissionGate. */
interface PermissionGateProps {
  requireAdmin?: boolean;
  feature?: string;
  children: React.ReactNode;
}

/**
 * Renderiza os filhos somente se o usuário possuir a permissão exigida;
 * caso contrário exibe uma tela amigável de acesso restrito sem disparar chamadas HTTP 403.
 */
export function PermissionGate({ requireAdmin = false, feature, children }: PermissionGateProps) {
  const { isAdmin, canAccessFeature } = usePermissions();

  const blockedByAdmin = requireAdmin && !isAdmin;
  const blockedByFeature = !!feature && !canAccessFeature(feature);

  if (blockedByAdmin || blockedByFeature) {
    return (
      <div className="max-w-lg mx-auto my-12 bg-card border border-border rounded-card p-8 text-center shadow-card space-y-4">
        <div className="w-12 h-12 rounded-2xl bg-danger-bg text-danger flex items-center justify-center mx-auto">
          <ShieldAlert className="w-6 h-6" />
        </div>
        <div className="space-y-1">
          <h1 className="text-base font-bold text-text-primary">Acesso restrito ao Administrador</h1>
          <p className="text-xs text-text-secondary">
            Seu perfil atual não possui permissão para visualizar ou gerenciar esta área.
          </p>
        </div>
        <Link
          to="/"
          className="inline-flex items-center gap-1.5 px-4 py-2 rounded-xl bg-primary text-white text-xs font-semibold hover:bg-primary-hover transition-colors shadow-subtle"
        >
          <ArrowLeft className="w-3.5 h-3.5" />
          <span>Voltar para o Resumo</span>
        </Link>
      </div>
    );
  }

  return <>{children}</>;
}
