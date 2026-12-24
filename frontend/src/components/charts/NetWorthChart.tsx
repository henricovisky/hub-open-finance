/**
 * @file NetWorthChart.tsx
 * @description Gráfico ECharts responsivo de evolução do patrimônio líquido mensal
 * (ativos, passivos e patrimônio líquido) com suporte a tema claro/escuro e modo privacidade.
 */
import { useMemo } from 'react';
import { BaseChart } from './BaseChart';
import { formatCompactMoney, formatMoney } from '@/lib/format';
import { useTheme } from '@/app/providers/ThemeProvider';

/** Ponto mensal retornado por `/api/v1/analysis/net-worth`. */
export interface NetWorthPoint {
  month: string;
  net_worth: string | number;
  cash_balance?: string | number;
  investment_balance?: string | number;
  credit_card_debt?: string | number;
}

/** Props do gráfico de evolução patrimonial. */
interface NetWorthChartProps {
  series: NetWorthPoint[];
  height?: string | number;
}

/**
 * Renderiza uma curva com preenchimento suave da evolução mensal do patrimônio líquido.
 */
export function NetWorthChart({ series, height = '260px' }: NetWorthChartProps) {
  const { resolvedTheme, hideValues } = useTheme();

  const option = useMemo(() => {
    const isDark = resolvedTheme === 'dark';
    const textColor = isDark ? '#94a3b8' : '#64748b';
    const gridColor = isDark ? 'rgba(148, 163, 184, 0.12)' : 'rgba(100, 116, 139, 0.12)';
    const primary = isDark ? '#60a5fa' : '#2563eb';

    const labels = series.map((pt) => {
      const [y, m] = pt.month.split('-');
      return `${m}/${y.slice(2)}`;
    });
    const values = series.map((pt) => parseFloat(String(pt.net_worth || 0)) || 0);

    return {
      tooltip: {
        trigger: 'axis',
        backgroundColor: isDark ? '#0f172a' : '#ffffff',
        borderColor: isDark ? '#1e293b' : '#e2e8f0',
        textStyle: { color: isDark ? '#f8fafc' : '#0f172a', fontSize: 12 },
        formatter: (params: any[]) => {
          const item = params?.[0];
          if (!item) return '';
          return `<div style="font-weight:700;margin-bottom:4px;">${item.axisValue}</div><div>Patrimônio: <strong>${formatMoney(item.data, hideValues)}</strong></div>`;
        },
      },
      grid: { top: 20, right: 16, bottom: 28, left: 64 },
      xAxis: {
        type: 'category',
        data: labels,
        axisLine: { lineStyle: { color: gridColor } },
        axisLabel: { color: textColor, fontSize: 11 },
      },
      yAxis: {
        type: 'value',
        splitLine: { lineStyle: { color: gridColor } },
        axisLabel: {
          color: textColor,
          fontSize: 11,
          formatter: (val: number) => formatCompactMoney(val, hideValues),
        },
      },
      series: [
        {
          name: 'Patrimônio Líquido',
          type: 'line',
          smooth: true,
          symbolSize: 6,
          data: values,
          lineStyle: { color: primary, width: 2.5 },
          itemStyle: { color: primary },
          areaStyle: {
            color: isDark ? 'rgba(96, 165, 250, 0.14)' : 'rgba(37, 99, 235, 0.10)',
          },
        },
      ],
    };
  }, [series, resolvedTheme, hideValues]);

  return <BaseChart options={option} height={height} />;
}
