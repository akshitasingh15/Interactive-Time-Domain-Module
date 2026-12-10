import { useEffect, useRef, type CSSProperties } from 'react';
import createPlotlyComponent from 'react-plotly.js/factory';
import Plotly from 'plotly.js-dist-min';
import type { Layout, Data } from 'plotly.js';

const Plot = createPlotlyComponent(Plotly);

const DEFAULT_LAYOUT: Partial<Layout> = {
  paper_bgcolor: '#fffdf8',
  plot_bgcolor: '#f8f4ea',
  font: { family: 'Inter, system-ui, sans-serif', color: '#18233a', size: 12 },
  margin: { l: 56, r: 24, t: 32, b: 48 },
  xaxis: { zeroline: false, gridcolor: '#e5dcc8' },
  yaxis: { zeroline: false, gridcolor: '#e5dcc8' },
};

interface PlotChartProps {
  data: Data[];
  layout?: Partial<Layout>;
  height?: number;
  config?: Record<string, unknown>;
  /** Omit default 280px min-height (ICA mini-plots, tall compare stacks). */
  compact?: boolean;
  className?: string;
  /** Force Plotly remount + resize when this changes (e.g. channel count). */
  plotKey?: string;
}

export function PlotChart({
  data,
  layout,
  height = 320,
  config,
  compact,
  className,
  plotKey,
}: PlotChartProps) {
  const wrapRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const id = window.requestAnimationFrame(() => {
      const root = wrapRef.current;
      const gd = root?.querySelector('.js-plotly-plot') as HTMLElement | null;
      if (gd) void Plotly.Plots.resize(gd);
    });
    return () => window.cancelAnimationFrame(id);
  }, [data, height, layout, plotKey]);

  const plotStyle: CSSProperties = {
    width: '100%',
    height: `${height}px`,
    minHeight: compact ? 0 : undefined,
  };

  return (
    <div
      ref={wrapRef}
      className={`plot-box${compact ? ' plot-box--compact' : ''}${className ? ` ${className}` : ''}`}
      style={compact ? { minHeight: 0 } : undefined}
    >
      <Plot
        key={plotKey}
        data={data}
        layout={{ ...DEFAULT_LAYOUT, ...layout, height }}
        config={{
          responsive: true,
          displayModeBar: true,
          modeBarButtonsToRemove: ['lasso2d', 'select2d'],
          toImageButtonOptions: { format: 'png', filename: 'eeg_plot' },
          ...config,
        }}
        useResizeHandler
        style={plotStyle}
      />
    </div>
  );
}