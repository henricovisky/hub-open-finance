/**
 * @file Modal.tsx
 * @description Componente de diálogo acessível reutilizável com `role="dialog"`, `aria-modal`,
 * fechamento via tecla Escape, clique no backdrop e botão fechar com `aria-label`.
 */
import React, { useEffect } from 'react';
import { X } from 'lucide-react';
import clsx from 'clsx';

/** Props do componente Modal. */
interface ModalProps {
  isOpen: boolean;
  onClose: () => void;
  title: string;
  subtitle?: string;
  icon?: React.ReactNode;
  maxWidthClass?: string;
  children: React.ReactNode;
}

/**
 * Renderiza um modal centralizado com backdrop escuro e suporte completo a teclado (`Escape`).
 */
export function Modal({
  isOpen,
  onClose,
  title,
  subtitle,
  icon,
  maxWidthClass = 'max-w-md',
  children,
}: ModalProps) {
  // Permite fechar qualquer modal pressionando Escape
  useEffect(() => {
    if (!isOpen) return;
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [isOpen, onClose]);

  if (!isOpen) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-xs animate-fade-in"
      onClick={onClose}
    >
      <div
        role="dialog"
        aria-modal="true"
        aria-label={title}
        className={clsx(
          'w-full bg-surface border border-border rounded-2xl p-5 shadow-elevated space-y-4 max-h-[85vh] flex flex-col',
          maxWidthClass
        )}
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex items-start justify-between gap-2 pb-2.5 border-b border-border">
          <div className="space-y-0.5 min-w-0">
            <h3 className="text-sm font-bold text-text-primary flex items-center gap-1.5">
              {icon}
              <span className="truncate">{title}</span>
            </h3>
            {subtitle && <p className="text-[11px] text-text-muted">{subtitle}</p>}
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Fechar"
            className="p-1 rounded-lg text-text-muted hover:text-text-primary hover:bg-surface-2 transition-colors shrink-0"
          >
            <X className="w-4 h-4" />
          </button>
        </div>

        <div className="overflow-y-auto flex-1">{children}</div>
      </div>
    </div>
  );
}
