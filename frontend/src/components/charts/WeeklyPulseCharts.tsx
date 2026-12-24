/**
 * @file WeeklyPulseCharts.tsx
 * @description Trio de gráficos do pulso semanal e comparativo mensal (Modo Foco v2.2), aplicando destaque seletivo de cor e linhas de referência (teto/média).
 */
import { useMemo } from 'react';
import { BaseChart } from './BaseChart';
import { formatCompactMoney, formatMoney } from '@/lib/format';
import { useTheme } from '@/app/providers/ThemeProvider';

/** Ponto diário da semana corrente (Seg–Dom). */
export interface WeeklyDayPoint {
  date: string;
  weekday: string;
  amount: string | number;
  tx_count: number;
  is_today: boolean;
  is_future: boolean;
}

/** Ponto agregado semanal para a tendência de 4 semanas. */
export interface WeeklyTrendPoint {
  label: string;
  start_date: string;
  end_date: string;
  amount: string | number;
  is_current: boolean;
}

/** Ponto mensal para comparativo de despesas contra a média trimestral. */
export interface MonthlyComparePoint {
  month: string; // YYYY-MM
  income: string | number;
  expenses: string | number;
  net: string | number;
}

const MONTH_NAMES_PT = ['Jan', 'Fev', 'Mar', 'Abr', 'Mai', 'Jun', 'Jul', 'Ago', 'Set', 'Out', 'Nov', 'Dez'];

/** Converte "YYYY-MM" na abreviação do mês em português. */
function formatMonthLabel(ym: string): string {
  const parts = ym.split('-');
  if (parts.length !== 2) return ym;
  const mIdx = parseInt(parts[1], 10) - 1;
  return MONTH_NAMES_PT[mIdx] || ym;
}

/**
 * Gráfico 1: Ritmo Diário da Semana (Seg–Dom)
 * Princípio Storytelling with Data: cinza neutro nos dias comuns, cor de destaque apenas em Hoje.
 */
export function WeeklyDailyBars({
  days,
  dailyAllowance,
  height = '180px',
}: {
  days: WeeklyDayPoint[];
  dailyAllowance?: number;
  height?: string | number;
}) {
  const { resolvedTheme, hideValues } = useTheme();

  // Monta opções ECharts com destaque visual exclusivo para o dia atual e markLine opcional da cota diária
  const options = useMemo(() => {
    const isDark = resolvedTheme === 'dark';
    const textColor = isDark ? '#94a3b8' : '#64748b';
    const mutedBar = isDark ? '#334155' : '#cbd5e1';
    const todayBar = isDark ? '#60a5fa' : '#2563eb';
    const futureBar = isDark ? '#1e293b' : '#f1f5f9';
    const splitLineColor = isDark ? '#1f293d' : '#f1f5f9';

    const labels = days.map((d) => (d.is_today ? `${d.weekday}•` : d.weekday));
    const values = days.map((d) => {
      const val = typeof d.amount === 'string' ? parseFloat(d.amount) : d.amount;
      return {
        value: Number.isFinite(val) ? val : 0,
        itemStyle: {
          color: d.is_today ? todayBar : d.is_future ? futureBar : mutedBar,
          borderRadius: [6, 6, 0, 0],
        },
      };
    });

    return {
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        formatter: (params: any) => {
          const item = Array.isArray(params) ? params[0] : params;
          if (!item) return '';
          const d = days[item.dataIndex];
          const val = formatMoney(item.value, hideValues);
          const countTxt = d.tx_count === 1 ? '1 gasto' : `${d.tx_count} gastos`;
          return `<div style="font-size:12px;">
            <strong>${d.weekday} (${d.date.slice(8, 10)}/${d.date.slice(5, 7)})</strong><br/>
            <span>${val}</span> · <span style="opacity:0.75">${countTxt}</span>
          </div>`;
        },
      },
      grid: { top: 22, left: 8, right: 8, bottom: 24, containLabel: false },
      xAxis: {
        type: 'category',
        data: labels,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: {
          color: textColor,
          fontSize: 11,
          fontWeight: 600,
        },
      },
      yAxis: {
        type: 'value',
        show: false,
        splitLine: { lineStyle: { color: splitLineColor } },
      },
      series: [
        {
          type: 'bar',
          data: values,
          barMaxWidth: 28,
          label: {
            show: true,
            position: 'top',
            color: textColor,
            fontSize: 10,
            fontWeight: 600,
            formatter: (p: any) => (p.value > 0 ? formatCompactMoney(p.value, hideValues) : ''),
          },
          markLine:
            dailyAllowance && dailyAllowance > 0
              ? {
                  silent: true,
                  symbol: 'none',
                  lineStyle: { color: '#f59e0b', type: 'dashed', width: 1.5 },
                  label: { show: false },
                  data: [{ yAxis: dailyAllowance }],
                }
              : undefined,
        },
      ],
    };
  }, [days, dailyAllowance, resolvedTheme, hideValues]);

  return <BaseChart options={options} height={height} ariaLabel="Gastos diários da semana atual" />;
}

/**
 * Gráfico 2: Tendência das Últimas 4 Semanas + Linha de Teto Semanal
 */
export function WeeklyFourWeekTrend({
  weeks,
  weeklyTarget,
  status = 'ON_TRACK',
  height = '180px',
}: {
  weeks: WeeklyTrendPoint[];
  weeklyTarget?: number;
  status?: 'ON_TRACK' | 'ATTENTION' | 'OVER' | string;
  height?: string | number;
}) {
  const { resolvedTheme, hideValues } = useTheme();

  // Garante escala Y suficiente para não cortar a linha de teto semanal acima das barras
  const options = useMemo(() => {
    const isDark = resolvedTheme === 'dark';
    const textColor = isDark ? '#94a3b8' : '#64748b';
    const mutedBar = isDark ? '#334155' : '#cbd5e1';
    const accentColor =
      status === 'OVER' ? '#e11d48' : status === 'ATTENTION' ? '#f59e0b' : '#16a34a';

    const labels = weeks.map((w) => w.label);
    const values = weeks.map((w) => {
      const val = typeof w.amount === 'string' ? parseFloat(w.amount) : w.amount;
      return {
        value: Number.isFinite(val) ? val : 0,
        itemStyle: {
          color: w.is_current ? accentColor : mutedBar,
          borderRadius: [6, 6, 0, 0],
        },
      };
    });

    const maxBarValue = values.reduce((acc, curr) => Math.max(acc, curr.value), 0);
    const referenceLineValue = weeklyTarget && weeklyTarget > 0 ? weeklyTarget : 0;
    const computedMax = Math.max(maxBarValue, referenceLineValue);
    const yAxisMax = computedMax > 0 ? Math.ceil(computedMax * 1.18) : undefined;

    return {
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        formatter: (params: any) => {
          const item = Array.isArray(params) ? params[0] : params;
          if (!item) return '';
          const w = weeks[item.dataIndex];
          return `<div style="font-size:12px;">
            <strong>${w.label}</strong> (${w.start_date.slice(8, 10)}/${w.start_date.slice(5, 7)} a ${w.end_date.slice(8, 10)}/${w.end_date.slice(5, 7)})<br/>
            <span>${formatMoney(item.value, hideValues)}</span>
          </div>`;
        },
      },
      grid: { top: 24, left: 8, right: 8, bottom: 24, containLabel: false },
      xAxis: {
        type: 'category',
        data: labels,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: textColor, fontSize: 11, fontWeight: 600 },
      },
      yAxis: { type: 'value', show: false, max: yAxisMax },
      series: [
        {
          type: 'bar',
          data: values,
          barMaxWidth: 36,
          label: {
            show: true,
            position: 'top',
            color: textColor,
            fontSize: 10,
            fontWeight: 600,
            formatter: (p: any) => (p.value > 0 ? formatCompactMoney(p.value, hideValues) : ''),
          },
          markLine:
            weeklyTarget && weeklyTarget > 0
              ? {
                  silent: true,
                  symbol: 'none',
                  lineStyle: { color: '#3b82f6', type: 'dashed', width: 1.5 },
                  label: {
                    show: true,
                    position: 'insideEndTop',
                    formatter: () => `Teto ${formatCompactMoney(weeklyTarget, hideValues)}`,
                    color: isDark ? '#93c5fd' : '#2563eb',
                    fontSize: 10,
                    fontWeight: 600,
                  },
                  data: [{ yAxis: weeklyTarget }],
                }
              : undefined,
        },
      ],
    };
  }, [weeks, weeklyTarget, status, resolvedTheme, hideValues]);

  return <BaseChart options={options} height={height} ariaLabel="Tendência das últimas 4 semanas" />;
}

/**
 * Gráfico 3: Mês Atual vs Últimos 3 Meses (Storytelling limpo com linha da média 3m)
 */
export function MonthlyThreeMonthComparison({
  items,
  threeMonthAvg,
  height = '210px',
}: {
  items: MonthlyComparePoint[];
  threeMonthAvg?: number;
  height?: string | number;
}) {
  const { resolvedTheme, hideValues } = useTheme();

  // Destaca a barra do mês atual em vermelho se superar a média 3m em mais de 10%
  const options = useMemo(() => {
    const isDark = resolvedTheme === 'dark';
    const textColor = isDark ? '#94a3b8' : '#64748b';
    const mutedBar = isDark ? '#334155' : '#cbd5e1';
    const lastIdx = items.length - 1;

    const currentExpense =
      lastIdx >= 0
        ? typeof items[lastIdx].expenses === 'string'
          ? parseFloat(items[lastIdx].expenses)
          : items[lastIdx].expenses
        : 0;
    const isAboveAvg = threeMonthAvg && threeMonthAvg > 0 && currentExpense > threeMonthAvg * 1.1;
    const currentBarColor = isAboveAvg ? '#e11d48' : isDark ? '#60a5fa' : '#2563eb';

    const labels = items.map((m, idx) =>
      idx === lastIdx ? `${formatMonthLabel(m.month)} (Atual)` : formatMonthLabel(m.month)
    );

    const data = items.map((m, idx) => {
      const exp = typeof m.expenses === 'string' ? parseFloat(m.expenses) : m.expenses;
      return {
        value: Number.isFinite(exp) ? exp : 0,
        itemStyle: {
          color: idx === lastIdx ? currentBarColor : mutedBar,
          borderRadius: [8, 8, 0, 0],
        },
      };
    });

    const maxBarValue = data.reduce((acc, curr) => Math.max(acc, curr.value), 0);
    const referenceLineValue = threeMonthAvg && threeMonthAvg > 0 ? threeMonthAvg : 0;
    const computedMax = Math.max(maxBarValue, referenceLineValue);
    const yAxisMax = computedMax > 0 ? Math.ceil(computedMax * 1.18) : undefined;

    return {
      backgroundColor: 'transparent',
      tooltip: {
        trigger: 'axis',
        axisPointer: { type: 'shadow' },
        formatter: (params: any) => {
          const p = Array.isArray(params) ? params[0] : params;
          if (!p) return '';
          const m = items[p.dataIndex];
          return `<div style="font-size:12px;">
            <strong>${formatMonthLabel(m.month)}</strong><br/>
            Saídas: <strong>${formatMoney(m.expenses, hideValues)}</strong><br/>
            Entradas: ${formatMoney(m.income, hideValues)}<br/>
            Resultado: ${formatMoney(m.net, hideValues)}
          </div>`;
        },
      },
      grid: { top: 28, left: 10, right: 10, bottom: 26, containLabel: false },
      xAxis: {
        type: 'category',
        data: labels,
        axisLine: { show: false },
        axisTick: { show: false },
        axisLabel: { color: textColor, fontSize: 11, fontWeight: 600 },
      },
      yAxis: { type: 'value', show: false, max: yAxisMax },
      series: [
        {
          name: 'Saídas',
          type: 'bar',
          data,
          barMaxWidth: 46,
          label: {
            show: true,
            position: 'top',
            color: isDark ? '#e2e8f0' : '#0f172a',
            fontSize: 11,
            fontWeight: 700,
            formatter: (p: any) => (p.value > 0 ? formatCompactMoney(p.value, hideValues) : 'R$ 0'),
          },
          markLine:
            threeMonthAvg && threeMonthAvg > 0
              ? {
                  silent: true,
                  symbol: 'none',
                  lineStyle: { color: '#f59e0b', type: 'dashed', width: 2 },
                  label: {
                    show: true,
                    position: 'insideEndTop',
                    formatter: () => `Média 3m: ${formatCompactMoney(threeMonthAvg, hideValues)}`,
                    color: isDark ? '#fcd34d' : '#d97706',
                    fontSize: 10,
                    fontWeight: 700,
                  },
                  data: [{ yAxis: threeMonthAvg }],
                }
              : undefined,
        },
      ],
    };
  }, [items, threeMonthAvg, resolvedTheme, hideValues]);

  return <BaseChart options={options} height={height} ariaLabel="Comparativo mensal contra a média dos últimos 3 meses" />;
}
