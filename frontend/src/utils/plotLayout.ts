import type { Layout } from 'plotly.js';

/** Before/after overlay: legend on the right so it never covers the x-axis title. */
export function overlayTimeSeriesLayout(channelCount: number, afterEpoched: boolean): Partial<Layout> {
  const legendW = channelCount > 6 ? 110 : 120;
  return {
    title: { text: 'Before / after overlay (µV)', x: 0, xanchor: 'left', y: 0.98, yanchor: 'top' },
    xaxis: { title: { text: afterEpoched ? 'Time (s, rel. epoch)' : 'Time (s)' }, automargin: true },
    yaxis: { title: { text: 'Amplitude (µV)' } },
    legend: {
      orientation: 'v',
      x: 1.02,
      xanchor: 'left',
      y: 1,
      yanchor: 'top',
    },
    margin: { l: 56, r: legendW, t: 48, b: 56 },
  };
}

export function dataViewerSignalLayout(channelCount: number): Partial<Layout> {
  const many = channelCount > 8;
  return {
    xaxis: { title: { text: 'Time (s)' } },
    yaxis: { title: { text: 'Amplitude (µV)' } },
    showlegend: !many,
    legend: many
      ? undefined
      : {
          orientation: 'v',
          x: 1.02,
          xanchor: 'left',
          y: 1,
          yanchor: 'top',
        },
    margin: { l: 56, r: many ? 24 : 120, t: 32, b: 56 },
  };
}

export function dataViewerPsdLayout(channelCount: number): Partial<Layout> {
  const many = channelCount > 8;
  return {
    xaxis: { title: { text: 'Frequency (Hz)' } },
    yaxis: { title: { text: 'PSD (µV²/Hz)' }, type: 'log' },
    showlegend: !many,
    legend: many
      ? undefined
      : {
          orientation: 'v',
          x: 1.02,
          xanchor: 'left',
          y: 1,
          yanchor: 'top',
        },
    margin: { l: 56, r: many ? 24 : 120, t: 32, b: 56 },
  };
}