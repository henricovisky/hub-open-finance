/**
 * @file Sidebar.tsx
 * @description Barra lateral completa para telas desktop (>= 1024px) com divulgação progressiva entre rotas essenciais e ferramentas avançadas.
 */
import { useState } from 'react';
import { NavLink, useLocation } from 'react-router-dom';
import { MAIN_NAV_ITEMS } from './navItems';
import { usePermissions } from '@/lib/permissions';
import { ShieldCheck, Wallet, ChevronDown, ChevronRight } from 'lucide-react';
import clsx from 'clsx';

/**
 * Renderiza o menu lateral fixo em viewports >= lg, preservando contexto e período na troca de páginas.
 */
export function Sidebar() {
  const { isAdmin, canAccessFeature } = usePermissions();
  const location = useLocation();

  // Preserva os query params (context e period) ao navegar entre abas
  const preserveParams = (path: string) => {
    return `${path}${location.search}`;
  };

  // Filtra itens conforme restrições de admin e flags de funcionalidade
  const visibleItems = MAIN_NAV_ITEMS.filter((item) => {
    if (item.requireAdmin && !isAdmin) return false;
    if (item.feature && !canAccessFeature(item.feature)) return false;
    return true;
  });

  const primaryItems = visibleItems.filter((item) => item.group !== 'more');
  const moreItems = visibleItems.filter((item) => item.group === 'more');

  // Abre automaticamente a gaveta secundária se o usuário estiver em uma rota secundária
  const isMoreRouteActive = moreItems.some((item) => location.pathname === item.path);
  const [showMore, setShowMore] = useState(isMoreRouteActive);

  return (
    <aside className="hidden lg:flex flex-col w-60 h-screen sticky top-0 bg-surface border-r border-border shrink-0 select-none">
      {/* Cabeçalho da marca */}
      <div className="h-14 flex items-center gap-2.5 px-5 border-b border-border">
        <div className="w-8 h-8 rounded-lg bg-primary flex items-center justify-center text-white shadow-subtle">
          <Wallet className="w-4 h-4" />
        </div>
        <div className="flex flex-col">
          <span className="text-sm font-bold text-text-primary tracking-tight">Hub Financeiro</span>
          <span className="text-[10px] text-text-muted font-medium">Modo Foco • v2.2</span>
        </div>
      </div>

      {/* Lista de navegação */}
      <nav className="flex-1 overflow-y-auto px-3 py-4 space-y-4" aria-label="Navegação principal">
        {/* 4 Itens Essenciais */}
        <div className="space-y-1">
          <p className="px-3 text-[10px] font-semibold uppercase tracking-wider text-text-muted mb-1.5">
            Essencial
          </p>
          {primaryItems.map((item) => {
            const Icon = item.icon;
            return (
              <NavLink
                key={item.id}
                to={preserveParams(item.path)}
                end={item.path === '/'}
                className={({ isActive }) =>
                  clsx(
                    'flex items-center gap-3 px-3 py-2.5 rounded-xl text-xs font-medium transition-colors',
                    isActive
                      ? 'bg-primary-light text-primary font-semibold'
                      : 'text-text-secondary hover:text-text-primary hover:bg-surface-2'
                  )
                }
              >
                <Icon className="w-4 h-4 shrink-0" />
                <span className="truncate">{item.label}</span>
              </NavLink>
            );
          })}
        </div>

        {/* Ferramentas Secundárias (Divulgação Progressiva) */}
        {moreItems.length > 0 && (
          <div className="pt-2 border-t border-border/60 space-y-1">
            <button
              type="button"
              onClick={() => setShowMore((prev) => !prev)}
              className="w-full flex items-center justify-between px-3 py-1.5 text-[11px] font-semibold text-text-muted hover:text-text-primary rounded-lg transition-colors"
            >
              <span>Mais ferramentas</span>
              {showMore || isMoreRouteActive ? (
                <ChevronDown className="w-3.5 h-3.5" />
              ) : (
                <ChevronRight className="w-3.5 h-3.5" />
              )}
            </button>

            {(showMore || isMoreRouteActive) && (
              <div className="space-y-1 pt-0.5">
                {moreItems.map((item) => {
                  const Icon = item.icon;
                  return (
                    <NavLink
                      key={item.id}
                      to={preserveParams(item.path)}
                      className={({ isActive }) =>
                        clsx(
                          'flex items-center gap-3 px-3 py-2 rounded-lg text-xs font-medium transition-colors',
                          isActive
                            ? 'bg-primary-light text-primary font-semibold'
                            : 'text-text-secondary hover:text-text-primary hover:bg-surface-2'
                        )
                      }
                    >
                      <Icon className="w-4 h-4 shrink-0" />
                      <span className="truncate">{item.label}</span>
                      {item.requireAdmin && (
                        <span title="Apenas Admin">
                          <ShieldCheck className="w-3.5 h-3.5 ml-auto text-primary opacity-70" />
                        </span>
                      )}
                    </NavLink>
                  );
                })}
              </div>
            )}
          </div>
        )}
      </nav>

      {/* Rodapé com indicador de status e versão */}
      <div className="p-3 border-t border-border">
        <div className="flex items-center justify-between text-[11px] text-text-muted px-2 py-1 bg-surface-2 rounded-md">
          <span className="flex items-center gap-1.5">
            <span className="w-2 h-2 rounded-full bg-income inline-block" />
            <span>Open Finance Ativo</span>
          </span>
          <span className="tabular-nums">v2.2</span>
        </div>
      </div>
    </aside>
  );
}
