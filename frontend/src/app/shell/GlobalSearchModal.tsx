/**
 * @file GlobalSearchModal.tsx
 * @description Modal de busca global (Ctrl+K / Cmd+K) com filtro em tempo real sobre
 * atalhos de navegação, categorias e transações da API com navegação por teclado.
 */
import { useState, useEffect, useRef, useMemo } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import { Search, X, ArrowRight, CornerDownLeft, Tag, ArrowLeftRight } from 'lucide-react';
import { api } from '@/lib/api/client';
import { formatMoney } from '@/lib/format';
import { formatDate } from '@/lib/dates';
import { useTheme } from '@/app/providers/ThemeProvider';
import { usePermissions } from '@/lib/permissions';
import clsx from 'clsx';

/** Props do modal de busca global. */
interface GlobalSearchModalProps {
  isOpen: boolean;
  onClose: () => void;
}

interface SearchOption {
  key: string;
  label: string;
  subtitle?: string;
  kind: 'nav' | 'category' | 'transaction';
  path: string;
}

/**
 * Paleta de comandos e busca integrada sobre transações, categorias e rotas da plataforma.
 */
export function GlobalSearchModal({ isOpen, onClose }: GlobalSearchModalProps) {
  const [query, setQuery] = useState('');
  const [debouncedQuery, setDebouncedQuery] = useState('');
  const [activeIndex, setActiveIndex] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const navigate = useNavigate();
  const { hideValues } = useTheme();
  const { isAdmin } = usePermissions();

  // Debounce de 250ms para evitar chamadas excessivas a /transactions durante digitação
  useEffect(() => {
    const timer = setTimeout(() => setDebouncedQuery(query.trim()), 250);
    return () => clearTimeout(timer);
  }, [query]);

  // Foca automaticamente o campo ao abrir e limpa estado ao fechar
  useEffect(() => {
    if (isOpen) {
      setActiveIndex(0);
      setTimeout(() => inputRef.current?.focus(), 50);
    } else {
      setQuery('');
      setDebouncedQuery('');
      setActiveIndex(0);
    }
  }, [isOpen]);

  // Busca transações reais quando há ao menos 2 caracteres digitados
  const { data: txResults = [], isFetching: isSearchingTx } = useQuery({
    queryKey: ['global-search-tx', debouncedQuery],
    enabled: isOpen && debouncedQuery.length >= 2,
    queryFn: async () => {
      const res = await api.get<any>('/transactions', { search: debouncedQuery, page_size: 5 });
      return res?.results || res?.data || [];
    },
  });

  // Busca categorias para filtro local instantâneo
  const { data: categories = [] } = useQuery({
    queryKey: ['global-search-categories'],
    enabled: isOpen,
    staleTime: 60_000,
    queryFn: async () => {
      const res = await api.get<any>('/categories');
      return Array.isArray(res) ? res : (res?.data || []);
    },
  });

  const navShortcuts = useMemo(() => {
    const items = [
      { label: 'Ir para Visão Geral', path: '/' },
      { label: 'Ver Fluxo de Caixa', path: '/fluxo' },
      { label: 'Listar Movimentações Recentes', path: '/transacoes' },
      { label: 'Acessar Faturas e Limites de Cartão', path: '/cartoes' },
      { label: 'Gerenciar Categorias', path: '/categorias' },
      { label: 'Configurar Orçamentos', path: '/orcamento' },
      { label: 'Acompanhar Metas e Sonhos', path: '/metas' },
      { label: 'Ver Agenda de Vencimentos', path: '/agenda' },
      { label: 'Patrimônio & Planejador', path: '/patrimonio' },
    ];
    if (isAdmin) {
      items.push({ label: 'Conexões & Administração', path: '/admin' });
    }
    return items;
  }, [isAdmin]);

  // Agrega e filtra resultados por texto digitado
  const options = useMemo<SearchOption[]>(() => {
    const q = query.trim().toLowerCase();
    const list: SearchOption[] = [];

    if (q.length >= 2) {
      for (const tx of txResults) {
        list.push({
          key: `tx-${tx.id}`,
          kind: 'transaction',
          label: tx.description,
          subtitle: `${formatDate(tx.date, 'short')} · ${formatMoney(tx.amount, hideValues)}`,
          path: `/transacoes?search=${encodeURIComponent(tx.description)}`,
        });
      }
      for (const cat of categories) {
        if ((cat.name || '').toLowerCase().includes(q)) {
          list.push({
            key: `cat-${cat.id}`,
            kind: 'category',
            label: cat.name,
            subtitle: 'Categoria',
            path: '/categorias',
          });
        }
      }
    }

    const filteredNav = q
      ? navShortcuts.filter((n) => n.label.toLowerCase().includes(q))
      : navShortcuts;
    for (const item of filteredNav) {
      list.push({ key: `nav-${item.path}`, kind: 'nav', label: item.label, path: item.path });
    }

    return list;
  }, [query, txResults, categories, navShortcuts, hideValues]);

  // Listener global de teclado para Ctrl/Cmd+K, Escape, setas e Enter
  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key === 'k') {
        e.preventDefault();
        if (isOpen) onClose();
        else window.dispatchEvent(new CustomEvent('open:search'));
        return;
      }
      if (!isOpen) return;
      if (e.key === 'Escape') {
        onClose();
      } else if (e.key === 'ArrowDown' && options.length > 0) {
        e.preventDefault();
        setActiveIndex((prev) => (prev + 1) % options.length);
      } else if (e.key === 'ArrowUp' && options.length > 0) {
        e.preventDefault();
        setActiveIndex((prev) => (prev - 1 + options.length) % options.length);
      } else if (e.key === 'Enter' && options[activeIndex]) {
        e.preventDefault();
        navigate(options[activeIndex].path);
        onClose();
      }
    };

    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose, options, activeIndex, navigate]);

  if (!isOpen) return null;

  const handleSelect = (path: string) => {
    navigate(path);
    onClose();
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-start justify-center pt-16 sm:pt-24 px-4 bg-black/60 backdrop-blur-xs"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label="Busca global"
        className="w-full max-w-lg bg-surface border border-border rounded-2xl shadow-elevated overflow-hidden animate-in fade-in zoom-in-95 duration-150"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Barra de entrada de busca */}
        <div className="flex items-center px-4 py-3 border-b border-border gap-3">
          <Search className="w-5 h-5 text-text-muted shrink-0" />
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => {
              setQuery(e.target.value);
              setActiveIndex(0);
            }}
            placeholder="Buscar por transação, categoria ou atalho..."
            className="flex-1 bg-transparent text-sm text-text-primary placeholder:text-text-muted focus:outline-hidden"
          />
          {query && (
            <button
              type="button"
              onClick={() => setQuery('')}
              aria-label="Limpar busca"
              className="p-1 text-text-muted hover:text-text-primary rounded"
            >
              <X className="w-4 h-4" />
            </button>
          )}
          <kbd className="hidden sm:inline text-[10px] text-text-muted bg-surface-2 px-1.5 py-0.5 rounded border border-border">
            ESC
          </kbd>
        </div>

        {/* Lista de resultados */}
        <div className="p-3 max-h-80 overflow-y-auto">
          {isSearchingTx && debouncedQuery.length >= 2 && (
            <div className="px-3 py-2 text-[11px] text-text-muted">Buscando transações...</div>
          )}

          {options.length === 0 ? (
            <div className="px-3 py-6 text-center text-xs text-text-muted">
              Nenhum resultado encontrado para "{query}".
            </div>
          ) : (
            <div className="space-y-1">
              {options.map((item, idx) => (
                <button
                  key={item.key}
                  type="button"
                  onMouseEnter={() => setActiveIndex(idx)}
                  onClick={() => handleSelect(item.path)}
                  className={clsx(
                    'w-full flex items-center justify-between gap-2 px-3 py-2 text-xs rounded-lg transition-colors text-left',
                    idx === activeIndex
                      ? 'bg-primary-light text-primary font-semibold'
                      : 'text-text-secondary hover:text-text-primary hover:bg-surface-2'
                  )}
                >
                  <div className="flex items-center gap-2 min-w-0">
                    {item.kind === 'transaction' && <ArrowLeftRight className="w-3.5 h-3.5 shrink-0" />}
                    {item.kind === 'category' && <Tag className="w-3.5 h-3.5 shrink-0" />}
                    <div className="min-w-0">
                      <div className="truncate">{item.label}</div>
                      {item.subtitle && (
                        <div className="text-[10px] opacity-75 truncate">{item.subtitle}</div>
                      )}
                    </div>
                  </div>
                  <ArrowRight className="w-3.5 h-3.5 shrink-0 opacity-70" />
                </button>
              ))}
            </div>
          )}
        </div>

        {/* Rodapé informativo */}
        <div className="px-4 py-2.5 bg-surface-2 border-t border-border flex items-center justify-between text-[11px] text-text-muted">
          <span>Use ↑↓ para navegar</span>
          <span className="flex items-center gap-1">
            <CornerDownLeft className="w-3 h-3" /> Selecionar
          </span>
        </div>
      </div>
    </div>
  );
}
