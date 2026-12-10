import { useEffect, useMemo, useRef, useState } from 'react';
import type { Data, Layout } from 'plotly.js';
import { api } from '../api';
import { channelColors } from './StagePlotPanel';
import { useSession } from '../context/SessionContext';
import type { FeaturesResponse, PsdResponse, SignalResponse } from '../types';
import { ChannelMultiSelect } from './ChannelMultiSelect';
import { PlotChart } from './PlotChart';

const ROW_PX = 40;
const ROW_PX_MIN = 36;
const MARGIN_T = 8;
const MARGIN_B = 48;
const LEFT_MARGIN_MANY = 56;
const LEFT_MARGIN_FEW = 56;
const LABEL_FONT_MANY = 11;

function stackedTimeSeriesLayout(
  channels: string[],
  times: number[],
  dataUv: number[][],
): { data: Data[]; layout: Partial<Layout>; figureHeight: number; scaleNote: string } {
  const n = channels.length;
  if (n === 0) return { data: [], layout: {}, figureHeight: 300, scaleNote: '' };
  const colors = channelColors(n);
  const many = n > 10;
  const gap = Math.min(0.018, 8 / (n * ROW_PX));
  const rowH = (1 - gap * (n - 1)) / n;
  const rowPx = Math.max(ROW_PX_MIN, ROW_PX);
  const figureHeight = Math.max(300, n * rowPx) + MARGIN_T + MARGIN_B;
  const rowPeaks = dataUv.map((row) => Math.max(...row.map((v) => Math.abs(v)), 1e-9));
  const medianPeak = rowPeaks.slice().sort((a, b) => a - b)[Math.floor(n / 2)] ?? rowPeaks[0];

  const layout: Partial<Layout> & Record<string, unknown> = {
    height: figureHeight,
    showlegend: false,
    margin: { l: many ? LEFT_MARGIN_MANY : LEFT_MARGIN_FEW, r: 12, t: MARGIN_T, b: MARGIN_B },
    paper_bgcolor: '#fffdf8',
    plot_bgcolor: '#f8f4ea',
    annotations: [],
  };
  const traces: Data[] = [];
  const annotations: NonNullable<Layout['annotations']> = [];

  for (let i = 0; i < n; i++) {
    const y1 = 1 - i * (rowH + gap);
    const y0 = y1 - rowH;
    const yaKey = i === 0 ? 'yaxis' : `yaxis${i + 1}`;
    layout[yaKey] = {
      domain: [y0, y1],
      showticklabels: !many,
      showline: false,
      zeroline: true,
      zerolinecolor: '#d8cfc0',
      gridcolor: '#e5dcc8',
      tickfont: { size: 9 },
      ...(many
        ? {}
        : {
            title: { text: channels[i], font: { size: 10 } },
          }),
    };
    if (many) {
      const label = n > 24 ? channels[i] : `${channels[i]} ±${Math.round(rowPeaks[i])}µV`;
      annotations.push({
        xref: 'paper',
        yref: 'paper',
        x: 0.01,
        xanchor: 'right',
        y: (y0 + y1) / 2,
        yanchor: 'middle',
        text: label,
        showarrow: false,
        font: { size: LABEL_FONT_MANY, color: '#18233a' },
        align: 'right',
      });
    }
    traces.push({
      type: 'scatter',
      mode: 'lines',
      x: times,
      y: dataUv[i],
      line: { color: colors[i], width: 1 },
      xaxis: 'x',
      yaxis: i === 0 ? 'y' : (`y${i + 1}` as `y${number}`),
      showlegend: false,
      hovertemplate: `${channels[i]}<br>%{x:.3f} s<br>%{y:.2f} µV<extra></extra>`,
    } as Data);
  }
  layout.annotations = annotations;
  layout.xaxis = {
    domain: [0, 1],
    anchor: (n === 1 ? 'y' : `y${n}`) as 'y',
    title: { text: 'Time (s)', font: { size: 11 } },
    tickfont: { size: 10 },
    showgrid: true,
    gridcolor: '#e5dcc8',
  };
  const scaleNote = many
    ? `Per-row scale: full row height ≈ ±${Math.round(medianPeak)} µV typical (channel label shows ±peak; hover for exact µV).`
  : 'Per-row scale: y-axis ticks show µV for each channel.';

  return { data: traces, layout, figureHeight, scaleNote };
}

export function CompareDrawer() {
  const {
    compareOpen,
    setCompareOpen,
    sessionId,
    metadata,
    viewStage,
    availableStages,
    signalStart,
    setSignalStart,
    signalDuration,
    setSignalDuration,
    epochedStageIds,
  } = useSession();
  const [stage, setStage] = useState(viewStage);
  const [channels, setChannels] = useState<string[]>([]);
  const [tab, setTab] = useState<'stack' | 'psd' | 'features'>('stack');
  const [signal, setSignal] = useState<SignalResponse | null>(null);
  const [psd, setPsd] = useState<PsdResponse | null>(null);
  const [features, setFeatures] = useState<FeaturesResponse | null>(null);
  const [featurePick, setFeaturePick] = useState('rms');
  const [loading, setLoading] = useState(false);
  const [psdHighlight, setPsdHighlight] = useState<string>('');
  const defaultChannelsApplied = useRef(false);

  useEffect(() => {
    if (!compareOpen) {
      defaultChannelsApplied.current = false;
      return;
    }
    setStage(viewStage);
    if (metadata && !defaultChannelsApplied.current) {
      setChannels(metadata.channel_names.slice(0, 8));
      defaultChannelsApplied.current = true;
    }
  }, [compareOpen, metadata, viewStage]);

  useEffect(() => {
    if (!compareOpen || !sessionId || channels.length === 0) {
      setSignal(null);
      return;
    }
    let cancelled = false;
    (async () => {
      setLoading(true);
      try {
        const ch = channels.join(',');
        const epoched = epochedStageIds.has(stage);
        const sigParams = epoched
          ? { stage, channels: ch, max_points: 2500, epoch_index: 0 }
          : { stage, channels: ch, start: signalStart, duration: signalDuration, max_points: 2500 };
        const [sig, ps, feat] = await Promise.all([
          api.signal(sessionId, sigParams),
          api.psd(sessionId, stage, ch),
          api.computeFeatures(sessionId, {
            stage,
            channels,
            features: [featurePick, 'mean', 'std'],
          }),
        ]);
        if (!cancelled) {
          setSignal(sig);
          setPsd(ps);
          setFeatures(feat);
          if (!psdHighlight && ch) setPsdHighlight(channels[0] ?? '');
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [compareOpen, sessionId, channels, stage, signalStart, signalDuration, featurePick, epochedStageIds]);

  const stacked = useMemo(() => {
    if (!signal) return null;
    return stackedTimeSeriesLayout(signal.channels, signal.times_s, signal.data_uv);
  }, [signal]);

  const psdTraces: Data[] = useMemo(() => {
    if (!psd) return [];
    const many = psd.channels.length > 10;
    return psd.channels.map((ch, i) => {
      const active = !many || ch === psdHighlight;
      return {
        x: psd.freqs,
        y: psd.psd_uv2_hz[i],
        name: ch,
        line: { color: active ? channelColors(psd.channels.length)[i] : '#c8c4b8', width: active ? 1.5 : 1 },
        opacity: active ? 1 : 0.35,
        visible: active ? true : ('legendonly' as const),
        hovertemplate: `${ch}<br>%{x} Hz<br>%{y}<extra></extra>`,
      };
    });
  }, [psd, psdHighlight]);

  const barLayout = useMemo(() => {
    const horiz = channels.length > 16;
    return { horizontal: horiz };
  }, [channels.length]);

  const barTraces: Data[] = useMemo(() => {
    if (!features) return [];
    const byCh = new Map<string, number[]>();
    for (const row of features.rows) {
      const v = row[featurePick];
      if (typeof v !== 'number' || Number.isNaN(v)) continue;
      const arr = byCh.get(row.channel) ?? [];
      arr.push(v);
      byCh.set(row.channel, arr);
    }
    const chs = channels.filter((c) => byCh.has(c));
    const means = chs.map((c) => {
      const a = byCh.get(c)!;
      return a.reduce((s, x) => s + x, 0) / a.length;
    });
    const errs = chs.map((c) => {
      const a = byCh.get(c)!;
      if (a.length < 2) return 0;
      const m = means[chs.indexOf(c)];
      return Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0) / (a.length - 1));
    });
    if (barLayout.horizontal) {
      const order = chs
        .map((c, i) => ({ c, m: means[i] }))
        .sort((a, b) => b.m - a.m)
        .map((x) => x.c);
      const mi = order.map((c) => means[chs.indexOf(c)]);
      const ei = order.map((c) => errs[chs.indexOf(c)]);
      return [
        {
          type: 'bar' as const,
          orientation: 'h' as const,
          y: order,
          x: mi,
          error_x: { type: 'data' as const, array: ei, visible: true },
          marker: { color: '#2b5ba8' },
        },
      ];
    }
    return [
      {
        type: 'bar' as const,
        x: chs,
        y: means,
        error_y: { type: 'data' as const, array: errs, visible: true },
        marker: { color: '#2b5ba8' },
      },
    ];
  }, [features, channels, featurePick, barLayout.horizontal]);

  if (!compareOpen) return null;

  const showTimeControls = !epochedStageIds.has(stage);

  return (
    <>
      <div className="drawer-backdrop" onClick={() => setCompareOpen(false)} aria-hidden />
      <aside className="drawer drawer-wide" role="dialog" aria-label="Compare electrodes">
        <div className="drawer-header">
          <h2 style={{ margin: 0, flex: 1 }}>Compare electrodes</h2>
          <button type="button" className="btn" onClick={() => setCompareOpen(false)}>
            Close
          </button>
        </div>
        <div className="drawer-body">
          {!sessionId || !metadata ? (
            <p>Load a dataset first.</p>
          ) : (
            <>
              <div className="field">
                <label>Stage</label>
                <select value={stage} onChange={(e) => setStage(e.target.value)}>
                  {availableStages.map((s) => (
                    <option key={s.id} value={s.id}>
                      {s.label}
                    </option>
                  ))}
                </select>
              </div>
              <div className="compare-channel-picker">
                <ChannelMultiSelect channels={metadata.channel_names} selected={channels} onChange={setChannels} />
              </div>
              {showTimeControls ? (
                <div className="grid-2 compare-time-row">
                  <div className="field">
                    <label>Start (s)</label>
                    <input
                      type="number"
                      min={0}
                      step={0.5}
                      value={signalStart}
                      onChange={(e) => setSignalStart(Number(e.target.value))}
                    />
                  </div>
                  <div className="field">
                    <label>Window (s)</label>
                    <input
                      type="number"
                      min={0.5}
                      step={0.5}
                      value={signalDuration}
                      onChange={(e) => setSignalDuration(Number(e.target.value))}
                    />
                  </div>
                </div>
              ) : null}
              <div className="tabs">
                {(['stack', 'psd', 'features'] as const).map((id) => (
                  <button key={id} type="button" className={`tab ${tab === id ? 'active' : ''}`} onClick={() => setTab(id)}>
                    {id === 'stack' ? 'Time series' : id === 'psd' ? 'PSD' : 'Features'}
                  </button>
                ))}
              </div>
              {loading ? <p>Loading…</p> : null}
              {tab === 'stack' && channels.length === 0 ? (
                <p className="empty-state">Select electrodes to compare</p>
              ) : null}
              {tab === 'stack' && channels.length > 0 ? (
                <>
                  {stacked ? (
                    <p className="field-hint" style={{ marginBottom: '0.35rem' }}>
                      {stacked.scaleNote}
                    </p>
                  ) : null}
                  <div className="stacked-ts-scroll" style={{ minHeight: stacked?.figureHeight ?? 300 }}>
                    {loading && !stacked ? <p className="loading-state">Loading traces…</p> : null}
                    {stacked ? (
                      <PlotChart
                        compact
                        className="compare-stacked-plot"
                        plotKey={`${channels.length}-${signal?.channels.length ?? 0}-${stage}`}
                        data={stacked.data}
                        layout={stacked.layout}
                        height={stacked.figureHeight}
                        config={{ displayModeBar: false, responsive: true }}
                      />
                    ) : null}
                  </div>
                </>
              ) : null}
              {tab === 'psd' && psd && psdTraces.length ? (
                <>
                  {psd.channels.length > 10 ? (
                    <div className="field">
                      <label>Highlight channel</label>
                      <select value={psdHighlight} onChange={(e) => setPsdHighlight(e.target.value)}>
                        {psd.channels.map((c) => (
                          <option key={c} value={c}>
                            {c}
                          </option>
                        ))}
                      </select>
                    </div>
                  ) : null}
                  <PlotChart
                    data={psdTraces}
                    layout={{
                      xaxis: { title: { text: 'Frequency (Hz)' } },
                      yaxis: { title: { text: 'PSD (µV²/Hz)' }, type: 'log' },
                      showlegend: psd.channels.length <= 10,
                      ...({ legend: { orientation: 'h', y: -0.2, yanchor: 'top' }, margin: { b: 72 } } as Partial<Layout>),
                    }}
                  />
                </>
              ) : null}
              {tab === 'features' ? (
                <>
                  <div className="field">
                    <label>Feature</label>
                    <select value={featurePick} onChange={(e) => setFeaturePick(e.target.value)}>
                      {['mean', 'std', 'rms', 'peak_to_peak', 'zero_crossings', 'hjorth_activity'].map((f) => (
                        <option key={f} value={f}>
                          {f}
                        </option>
                      ))}
                    </select>
                  </div>
                  {barTraces.length ? (
                    <PlotChart
                      data={barTraces}
                      layout={
                        barLayout.horizontal
                          ? { xaxis: { title: { text: featurePick } }, yaxis: { automargin: true } }
                          : { xaxis: { title: { text: 'Channel' } }, yaxis: { title: { text: featurePick } } }
                      }
                      height={Math.min(520, Math.max(280, channels.length * 18))}
                    />
                  ) : (
                    <p className="field-hint">No numeric values for this feature.</p>
                  )}
                </>
              ) : null}
            </>
          )}
        </div>
      </aside>
    </>
  );
}