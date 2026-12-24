/**
 * @file BaseChart.tsx
 * @description Wrapper reutilizável do Apache ECharts com registro modular de componentes, adaptação automática a tema e redimensionamento via ResizeObserver.
 */
import { useEffect, useRef } from 'react';
import * as echarts from 'echarts/core';
import { BarChart, LineChart, PieChart } from 'echarts/charts';
import {
  TitleComponent,
  TooltipComponent,
  GridComponent,
  DatasetComponent,
  TransformComponent,
  LegendComponent,
} from 'echarts/components';
import { CanvasRenderer } from 'echarts/renderers';
import { useTheme } from '@/app/providers/ThemeProvider';

// Registra módulos mínimos do ECharts (tree-shaking para respeitar o orçamento de bundle)
echarts.use([
  TitleComponent,
  TooltipComponent,
  GridComponent,
  DatasetComponent,
  TransformComponent,
  LegendComponent,
  BarChart,
  LineChart,
  PieChart,
  CanvasRenderer,
]);

/** Props aceitas pelo componente BaseChart. */
export interface BaseChartProps {
  options: echarts.EChartsCoreOption;
  height?: string | number;
  className?: string;
  ariaLabel?: string;
}

/**
 * Inicializa e gerencia o ciclo de vida de uma instância ECharts em Canvas,
 * recriando-a ao alternar tema claro/escuro e atualizando opções de forma reativa.
 */
export function BaseChart({ options, height = '260px', className, ariaLabel }: BaseChartProps) {
  const chartRef = useRef<HTMLDivElement>(null);
  const chartInstance = useRef<echarts.ECharts | null>(null);
  const { resolvedTheme } = useTheme();

  // Instancia o gráfico ECharts e conecta o ResizeObserver para responsividade fluida
  useEffect(() => {
    if (!chartRef.current) return;

    // Inicializa ECharts com tema escuro nativo quando ativo
    const chart = echarts.init(chartRef.current, resolvedTheme === 'dark' ? 'dark' : undefined, {
      renderer: 'canvas',
    });
    chartInstance.current = chart;

    // Listener de Resize com ResizeObserver nativo para adaptar o canvas ao contêiner
    const resizeObserver = new ResizeObserver(() => {
      chart.resize();
    });
    resizeObserver.observe(chartRef.current);

    return () => {
      resizeObserver.disconnect();
      chart.dispose();
      chartInstance.current = null;
    };
  }, [resolvedTheme]);

  // Aplica novas opções sempre que os dados ou configuração mudam (notMerge = true)
  useEffect(() => {
    if (chartInstance.current && options) {
      chartInstance.current.setOption(options, true);
    }
  }, [options]);

  return (
    <div
      ref={chartRef}
      role="img"
      aria-label={ariaLabel || 'Gráfico financeiro'}
      style={{ width: '100%', height }}
      className={className}
    />
  );
}
