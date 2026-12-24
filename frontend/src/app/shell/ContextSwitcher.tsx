/**
 * @file ContextSwitcher.tsx
 * @description Seletor segmentado de contexto financeiro (Casa, Pessoal, Investimentos, Trabalho/PJ e Consolidado para Admin) sincronizado via query param ?context=.
 */
import { useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
import { usePermissions, FinancialContext } from '@/lib/permissions';
import { Home, User, Layers, TrendingUp, Briefcase } from 'lucide-react';
import clsx from 'clsx';

/**
 * Permite alternar o contexto financeiro ativo na URL respeitando os contextos permitidos pelo papel RBAC.
 */
export function ContextSwitcher({ className }: { className?: string }) {
  const [searchParams, setSearchParams] = useSearchParams();
  const { allowedContexts } = usePermissions();

  // Assume o primeiro contexto permitido ('HOUSEHOLD') quando ausente na URL
  const rawContext = (searchParams.get('context') as FinancialContext) || 'HOUSEHOLD';
  const currentContext = allowedContexts.includes(rawContext) ? rawContext : (allowedContexts[0] || 'HOUSEHOLD');

  // Normaliza a URL caso um usuário MEMBER acesse manualmente um ?context= não permitido
  useEffect(() => {
    const urlCtx = searchParams.get('context') as FinancialContext | null;
    if (urlCtx && !allowedContexts.includes(urlCtx)) {
      const nextParams = new URLSearchParams(searchParams);
      nextParams.set('context', allowedContexts[0] || 'HOUSEHOLD');
      setSearchParams(nextParams, { replace: true });
    }
  }, [searchParams, setSearchParams, allowedContexts]);

  /** Atualiza o parâmetro ?context= substituindo a entrada atual do histórico. */
  const setContext = (ctx: FinancialContext) => {
    const nextParams = new URLSearchParams(searchParams);
    nextParams.set('context', ctx);
    setSearchParams(nextParams, { replace: true });
  };

  // Catálogo completo de contextos filtrados dinamicamente por `allowedContexts`
  const allOptions: Array<{ id: FinancialContext; label: string; icon: React.ReactNode }> = [
    { id: 'HOUSEHOLD', label: 'Casa', icon: <Home className="w-3.5 h-3.5" /> },
    { id: 'PERSONAL', label: 'Pessoal', icon: <User className="w-3.5 h-3.5" /> },
    { id: 'INVESTMENT', label: 'Investimentos', icon: <TrendingUp className="w-3.5 h-3.5" /> },
    { id: 'WORK', label: 'Trabalho / PJ', icon: <Briefcase className="w-3.5 h-3.5" /> },
    { id: 'CONSOLIDATED', label: 'Consolidado', icon: <Layers className="w-3.5 h-3.5" /> },
  ];

  const options = allOptions.filter((opt) => allowedContexts.includes(opt.id));

  return (
    <div
      role="group"
      aria-label="Selecionar contexto financeiro"
      className={clsx(
        'inline-flex items-center p-0.5 bg-surface-2 border border-border rounded-lg text-xs font-medium',
        className
      )}
    >
      {options.map((opt) => {
        const isActive = currentContext === opt.id;
        return (
          <button
            key={opt.id}
            type="button"
            onClick={() => setContext(opt.id)}
            className={clsx(
              'shrink-0 whitespace-nowrap flex items-center gap-1.5 px-2.5 py-1.5 rounded-md transition-all duration-150',
              isActive
                ? 'bg-surface text-primary shadow-subtle font-semibold'
                : 'text-text-secondary hover:text-text-primary'
            )}
            aria-pressed={isActive}
          >
            {opt.icon}
            <span>{opt.label}</span>
          </button>
        );
      })}
    </div>
  );
}
