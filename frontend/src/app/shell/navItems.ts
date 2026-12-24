/**
 * @file navItems.ts
 * @description Catálogo central de itens de navegação (desktop, rail e barra inferior móvel) com agrupamento por prioridade e regras de permissão.
 */
import {
  LayoutDashboard,
  TrendingUp,
  ArrowLeftRight,
  CreditCard,
  PieChart,
  Target,
  Flag,
  CalendarDays,
  LineChart,
  Settings,
} from 'lucide-react';

/** Definição estruturada de uma entrada de navegação da plataforma. */
export interface NavItem {
  id: string;
  label: string;
  path: string;
  icon: any;
  group?: 'primary' | 'more';
  requireAdmin?: boolean;
  feature?: string;
  badge?: string;
}

/**
 * Navegação simplificada (regra dos 4 itens principais para baixa carga cognitiva).
 * Todas as telas avançadas continuam acessíveis sob "Mais ferramentas".
 */
export const MAIN_NAV_ITEMS: NavItem[] = [
  // 4 itens principais do dia a dia
  { id: 'overview', label: 'Resumo', path: '/', icon: LayoutDashboard, group: 'primary' },
  { id: 'transactions', label: 'Transações', path: '/transacoes', icon: ArrowLeftRight, group: 'primary' },
  { id: 'categories', label: 'Categorias', path: '/categorias', icon: PieChart, group: 'primary' },
  { id: 'cards', label: 'Cartões', path: '/cartoes', icon: CreditCard, group: 'primary' },

  // Ferramentas secundárias (divulgação progressiva)
  { id: 'cashflow', label: 'Fluxo de Caixa', path: '/fluxo', icon: TrendingUp, group: 'more' },
  { id: 'budgets', label: 'Orçamentos', path: '/orcamento', icon: Target, group: 'more' },
  { id: 'goals', label: 'Metas', path: '/metas', icon: Flag, group: 'more' },
  { id: 'agenda', label: 'Agenda & Projeção', path: '/agenda', icon: CalendarDays, group: 'more' },
  { id: 'portfolio', label: 'Patrimônio', path: '/patrimonio', icon: LineChart, feature: 'investments', group: 'more' },
  { id: 'admin', label: 'Conexões & Admin', path: '/admin', icon: Settings, requireAdmin: true, group: 'more' },
];

/** Itens fixos exibidos diretamente na barra inferior móvel (< 640px). */
export const BOTTOM_NAV_PRIMARY: NavItem[] = [
  { id: 'overview', label: 'Resumo', path: '/', icon: LayoutDashboard },
  { id: 'transactions', label: 'Extrato', path: '/transacoes', icon: ArrowLeftRight },
  { id: 'categories', label: 'Categorias', path: '/categorias', icon: PieChart },
  { id: 'cards', label: 'Cartões', path: '/cartoes', icon: CreditCard },
];
