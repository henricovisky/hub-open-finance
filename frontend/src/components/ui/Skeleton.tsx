/**
 * @file Skeleton.tsx
 * @description Placeholder visual pulsante utilizado durante o carregamento de cartões, gráficos e listas.
 */
import clsx from 'clsx';

/** Bloco retangular com animação pulse ajustável via className. */
export function Skeleton({ className }: { className?: string }) {
  return <div className={clsx('animate-pulse bg-surface-2 rounded-md', className)} />;
}
