import { useCallback, useEffect, useMemo, useState } from 'react';
import type { Data, Layout } from 'plotly.js';
import { api, ApiClientError } from '../api';
import { ICA_CLASS_LABELS } from '../constants';
import type { IcaComponentsResponse, IcaTopography } from '../types';
import { PlotChart } from './PlotChart';

interface Props {
  sessionId: string;
  exclude: number[];
  onExcludeChange: (ex: number[]) => void;
}

function headOutlineTraces(): Data[] {
  const theta = Array.from({ length: 64 }, (_, i) => (i / 63) * 2 * Math.PI);
  const headX = theta.map((t) => Math.cos(t));
  const headY = theta.map((t) => Math.sin(t));
  const noseX = [0, 0.12, -0.12, 0];
  const noseY = [1.0, 0.88, 0.88, 1.0];
  const earL = { x: [-1.02, -1.05, -1.02], y: [0.12, 0, -0.12] };
  const earR = { x: [1.02, 1.05, 1.02], y: [0.12, 0, -0.12] };
  const line = (x: number[], y: number[]): Data => ({
    type: 'scatter',
    x,
    y,
    mode: 'lines',
    line: { color: '#18233a', width: 2 },
    hoverinfo: 'skip',
    showlegend: false,
  });
  return [line(headX, headY), line(noseX, noseY), line(earL.x, earL.y), line(earR.x, earR.y)];
}

function topoTraces(topo: IcaTopography, compIdx: number): Data[] {
  const grid = topo.grids?.find((g) => g.component_index === compIdx);
  const outlines = headOutlineTraces();
  if (grid) {
    const z = grid.z.map((row) => row.map((v) => (v == null ? null : v)));
    const heat: Data = {
      type: 'heatmap',
      x: grid.x,
      y: grid.y,
      z,
      zmin: -grid.vlim,
      zmax: grid.vlim,
      colorscale: 'RdBu',
      showscale: false,
      showlegend: false,
      hoverinfo: 'skip',
      name: '',
    };
    const dots: Data = {
      type: 'scatter',
      x: topo.positions.map((p) => p.x),
      y: topo.positions.map((p) => p.y),
      mode: 'markers',
      marker: { size: 4, color: '#18233a', line: { width: 0 } },
      hoverinfo: 'skip',
      showlegend: false,
    };
    return [heat, dots, ...outlines];
  }
  const wRow = topo.weights[compIdx];
  if (!wRow?.length) return outlines;
  const lim = Math.max(...wRow.map((w) => Math.abs(w)), 1e-9);
  const xs = topo.positions.map((p) => p.x);
  const ys = topo.positions.map((p) => p.y);
  return [
    {
      type: 'scatter',
      x: xs,
      y: ys,
      mode: 'markers',
      marker: { color: wRow, colorscale: 'RdBu', size: 11, cmin: -lim, cmax: lim, showscale: false },
      hoverinfo: 'skip',
      showlegend: false,
    },
    ...outlines,
  ];
}

const TOPO_LAYOUT: Partial<Layout> = {
  showlegend: false,
  xaxis: { visible: false, range: [-1.05, 1.05], fixedrange: true },
  yaxis: { visible: false, range: [-1.05, 1.05], scaleanchor: 'x', scaleratio: 1, fixedrange: true },
  margin: { l: 2, r: 2, t: 2, b: 2 },
};

function topClass(probs: number[] | null | undefined): { label: string; pct: number } | null {
  if (!probs?.length) return null;
  let bi = 0;
  for (let i = 1; i < probs.length; i++) if (probs[i] > probs[bi]) bi = i;
  return { label: ICA_CLASS_LABELS[bi] ?? 'Other', pct: Math.round(probs[bi] * 100) };
}

export function IcaComponentGrid({ sessionId, exclude, onExcludeChange }: Props) {
  const [data, setData] = useState<IcaComponentsResponse | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const preExclude = useMemo(() => new Set(data?.pre_exclude ?? []), [data?.pre_exclude]);

  const load = useCallback(async () => {
    try {
      const d = await api.icaComponents(sessionId);
      setData(d);
      if (!exclude.length && d.pre_exclude.length) onExcludeChange(d.pre_exclude);
    } catch (e) {
      setErr(e instanceof ApiClientError ? e.message : 'Load components failed');
    }
  }, [sessionId, exclude.length, onExcludeChange]);

  useEffect(() => {
    void load();
  }, [load]);

  if (err) return <div className="banner-error">{err}</div>;
  if (!data) return <p className="loading-state">Loading ICA components…</p>;

  return (
    <div className="ica-panel">
      {!data.iclabel_available ? (
        <div className="banner-warn">ICLabel unavailable — select components manually.</div>
      ) : null}
      <div className="ica-grid-open">
        {data.components.map((comp) => {
          const probs = data.iclabel_probabilities?.[comp.index];
          const checked = exclude.includes(comp.index);
          const pre = preExclude.has(comp.index);
          const tc = topClass(probs);
          return (
            <div key={comp.index} className={`ica-card ${checked ? 'selected' : ''} ${pre ? 'pre-excluded' : ''}`}>
              <label className="ica-card-head">
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => {
                    if (checked) onExcludeChange(exclude.filter((i) => i !== comp.index));
                    else onExcludeChange([...exclude, comp.index]);
                  }}
                />
                <span>
                  IC {comp.index}
                  {pre ? <span className="badge badge-stale">suggested</span> : null}
                  {tc ? (
                    <span className="ica-top-class-inline">
                      {tc.label} {tc.pct}%
                    </span>
                  ) : null}
                </span>
              </label>
              {data.topography ? (
                <div className="ica-topo-wrap">
                  <PlotChart
                    compact
                    data={topoTraces(data.topography, comp.index)}
                    height={140}
                    layout={TOPO_LAYOUT}
                    config={{ displayModeBar: false, staticPlot: true }}
                  />
                </div>
              ) : (
                <p className="field-hint">No topography</p>
              )}
              {probs ? (
                <div className="ica-bars">
                  {probs.map((p, i) => (
                    <div key={ICA_CLASS_LABELS[i]} className="ica-bar-row">
                      <span>{ICA_CLASS_LABELS[i]}</span>
                      <span className="ica-bar-track">
                        <span className="ica-bar-fill" style={{ width: `${p * 100}%` }} />
                      </span>
                    </div>
                  ))}
                </div>
              ) : null}
              <PlotChart
                compact
                data={[
                  {
                    x: comp.times_s,
                    y: comp.time_course,
                    line: { width: 1, color: '#2b5ba8' },
                    showlegend: false,
                    hoverinfo: 'x+y',
                  },
                ]}
                height={52}
                layout={{
                  showlegend: false,
                  margin: { l: 28, r: 4, t: 2, b: 14 },
                  xaxis: { title: { text: 's', font: { size: 9 } }, tickfont: { size: 8 } },
                  yaxis: { tickfont: { size: 8 } },
                }}
                config={{ displayModeBar: false }}
              />
              <PlotChart
                compact
                data={[
                  {
                    x: comp.freqs,
                    y: comp.psd,
                    type: 'scatter',
                    fill: 'tozeroy',
                    line: { width: 1, color: '#48546c' },
                    showlegend: false,
                    hoverinfo: 'skip',
                  },
                ]}
                height={44}
                layout={{
                  showlegend: false,
                  margin: { l: 28, r: 4, t: 0, b: 14 },
                  xaxis: { title: { text: 'Hz', font: { size: 8 } }, tickfont: { size: 7 } },
                  yaxis: { visible: false },
                }}
                config={{ displayModeBar: false }}
              />
            </div>
          );
        })}
      </div>
    </div>
  );
}