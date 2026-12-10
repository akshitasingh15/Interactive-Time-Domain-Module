import { useEffect, useMemo, useState } from 'react';
import type { Data } from 'plotly.js';
import { api, ApiClientError } from '../api';
import { ChannelMultiSelect } from '../components/ChannelMultiSelect';
import { PlotChart } from '../components/PlotChart';
import { FEATURE_CATALOG } from '../constants';
import { useSession } from '../context/SessionContext';
import type { FeatureRow, FeaturesResponse } from '../types';
import { RAW_STAGE } from '../types';

type Tab = 'table' | 'bar' | 'heatmap' | 'labels';

export function FeaturesPage() {
  const { sessionId, metadata, availableStages, viewStage } = useSession();
  const [channels, setChannels] = useState<string[]>([]);
  const [features, setFeatures] = useState<string[]>(['mean', 'std', 'rms', 'peak_to_peak', 'hjorth_activity']);
  const [fractalMethod, setFractalMethod] = useState('higuchi');
  const [kmax, setKmax] = useState(10);
  const [zcThreshold, setZcThreshold] = useState(0);
  const [ddof, setDdof] = useState(1);
  const [stage, setStage] = useState(viewStage);
  const [result, setResult] = useState<FeaturesResponse | null>(null);
  const [tab, setTab] = useState<Tab>('table');
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const [filter, setFilter] = useState('');
  const [sortCol, setSortCol] = useState('channel');
  const [sortAsc, setSortAsc] = useState(true);
  const [page, setPage] = useState(0);
  const [barFeature, setBarFeature] = useState('rms');
  const pageSize = 25;

  useEffect(() => {
    if (metadata && !channels.length) {
      setChannels(metadata.channel_names.filter((c) => !(metadata.non_eeg_channels ?? []).includes(c)).slice(0, 8));
    }
  }, [metadata, channels.length]);

  const compute = async () => {
    if (!sessionId) return;
    setBusy(true);
    setErr(null);
    try {
      const res = await api.computeFeatures(sessionId, {
        stage,
        channels,
        features,
        fractal_method: fractalMethod,
        kmax,
        zc_threshold: zcThreshold,
        ddof,
      });
      setResult(res);
      setPage(0);
    } catch (e) {
      setErr(e instanceof ApiClientError ? e.message : 'Feature computation failed');
    } finally {
      setBusy(false);
    }
  };

  const rows = useMemo(() => {
    if (!result) return [] as FeatureRow[];
    let list = result.rows;
    const q = filter.trim().toLowerCase();
    if (q) list = list.filter((r) => r.channel.toLowerCase().includes(q) || String(r.label ?? '').toLowerCase().includes(q));
    list = [...list].sort((a, b) => {
      const av = a[sortCol];
      const bv = b[sortCol];
      if (typeof av === 'number' && typeof bv === 'number') return sortAsc ? av - bv : bv - av;
      return sortAsc ? String(av).localeCompare(String(bv)) : String(bv).localeCompare(String(av));
    });
    return list;
  }, [result, filter, sortCol, sortAsc]);

  const pageRows = rows.slice(page * pageSize, (page + 1) * pageSize);

  const barTraces: Data[] = useMemo(() => {
    if (!result) return [];
    const byCh = new Map<string, number[]>();
    for (const row of result.rows) {
      const v = row[barFeature];
      if (typeof v !== 'number' || Number.isNaN(v)) continue;
      const a = byCh.get(row.channel) ?? [];
      a.push(v);
      byCh.set(row.channel, a);
    }
    const chs = channels.filter((c) => byCh.has(c));
    return [
      {
        type: 'bar',
        x: chs,
        y: chs.map((c) => {
          const a = byCh.get(c)!;
          return a.reduce((s, x) => s + x, 0) / a.length;
        }),
        error_y: {
          type: 'data',
          array: chs.map((c) => {
            const a = byCh.get(c)!;
            if (a.length < 2) return 0;
            const m = a.reduce((s, x) => s + x, 0) / a.length;
            return Math.sqrt(a.reduce((s, x) => s + (x - m) ** 2, 0) / (a.length - 1));
          }),
          visible: true,
        },
        marker: { color: '#2b5ba8' },
      },
    ];
  }, [result, channels, barFeature]);

  const heatmap = useMemo(() => {
    if (!result) return null;
    const chs = [...new Set(result.rows.map((r) => r.channel))];
    const feats = result.features;
    const z: number[][] = [];
    for (const f of feats) {
      const vals = chs.map((ch) => {
        const xs = result.rows.filter((r) => r.channel === ch).map((r) => r[f]).filter((v): v is number => typeof v === 'number');
        if (!xs.length) return 0;
        return xs.reduce((s, x) => s + x, 0) / xs.length;
      });
      const m = vals.reduce((s, x) => s + x, 0) / vals.length;
      const sd = Math.sqrt(vals.reduce((s, x) => s + (x - m) ** 2, 0) / Math.max(1, vals.length - 1)) || 1;
      z.push(vals.map((v) => (v - m) / sd));
    }
    return { chs, feats, z };
  }, [result]);

  const labelCompare = useMemo(() => {
    if (!result) return [] as Data[];
    const labels = [...new Set(result.rows.map((r) => r.label).filter(Boolean))] as string[];
    const f = barFeature;
    return labels.map((lbl) => ({
      type: 'bar' as const,
      name: lbl,
      x: channels,
      y: channels.map((ch) => {
        const xs = result.rows.filter((r) => r.channel === ch && r.label === lbl).map((r) => r[f]).filter((v): v is number => typeof v === 'number');
        return xs.length ? xs.reduce((s, x) => s + x, 0) / xs.length : 0;
      }),
    }));
  }, [result, channels, barFeature]);

  if (!sessionId || !metadata) return <div className="empty-state">Load data to extract features.</div>;

  return (
    <div className="split-layout">
      <section className="card">
        <h2>Feature extraction</h2>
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
        <ChannelMultiSelect channels={metadata.channel_names} selected={channels} onChange={setChannels} />
        <div className="field" style={{ marginTop: '0.75rem' }}>
          <label>Features</label>
          <div className="channel-multi" style={{ maxHeight: 200 }}>
            {FEATURE_CATALOG.map((f) => (
              <label key={f.id} style={{ display: 'flex', gap: 6, fontSize: '0.85rem' }}>
                <input
                  type="checkbox"
                  checked={features.includes(f.id)}
                  onChange={(e) => {
                    if (e.target.checked) setFeatures([...features, f.id]);
                    else setFeatures(features.filter((x) => x !== f.id));
                  }}
                />
                {f.label}
              </label>
            ))}
          </div>
        </div>
        <div className="grid-2">
          <div className="field">
            <label>Fractal method</label>
            <select value={fractalMethod} onChange={(e) => setFractalMethod(e.target.value)}>
              <option value="higuchi">Higuchi</option>
              <option value="petrosian">Petrosian</option>
              <option value="katz">Katz</option>
            </select>
          </div>
          <div className="field">
            <label>kmax</label>
            <input type="number" value={kmax} onChange={(e) => setKmax(Number(e.target.value))} />
          </div>
          <div className="field">
            <label>Zero-crossing threshold</label>
            <input type="number" step={0.01} value={zcThreshold} onChange={(e) => setZcThreshold(Number(e.target.value))} />
          </div>
          <div className="field">
            <label>Std ddof</label>
            <input type="number" min={0} max={1} value={ddof} onChange={(e) => setDdof(Number(e.target.value))} />
          </div>
        </div>
        <button type="button" className="btn btn-primary" disabled={busy} onClick={() => void compute()}>
          {busy ? 'Computing…' : 'Compute features'}
        </button>
        {result?.warnings.length ? <div className="banner-warn">{result.warnings.join(' ')}</div> : null}
        {err ? <div className="banner-error">{err}</div> : null}

        <div style={{ marginTop: '1rem', display: 'flex', flexWrap: 'wrap', gap: '0.5rem' }}>
          <a className="btn" href={api.exportFeaturesUrl(sessionId, 'long')} download>
            Export CSV (long)
          </a>
          <a className="btn" href={api.exportFeaturesUrl(sessionId, 'wide')} download>
            Export CSV (wide)
          </a>
          <a className="btn" href={api.exportStageUrl(sessionId, stage === RAW_STAGE ? 'raw' : stage, 'fif')} download>
            Export stage FIF
          </a>
          <a className="btn" href={api.exportStageUrl(sessionId, stage === RAW_STAGE ? 'raw' : stage, 'csv')} download>
            Export stage CSV
          </a>
          <a className="btn" href={api.exportLogUrl(sessionId)} download>
            Pipeline log JSON
          </a>
        </div>
      </section>

      <section className="card">
        {!result ? (
          <p className="empty-state">Run feature extraction to see results.</p>
        ) : (
          <>
            <div className="tabs">
              {(
                [
                  ['table', 'Table'],
                  ['bar', 'Bar chart'],
                  ['heatmap', 'Heatmap'],
                  ['labels', 'Per-label'],
                ] as [Tab, string][]
              ).map(([id, label]) => (
                <button key={id} type="button" className={`tab ${tab === id ? 'active' : ''}`} onClick={() => setTab(id)}>
                  {label}
                </button>
              ))}
            </div>
            {tab === 'table' ? (
              <>
                <input placeholder="Search channel…" value={filter} onChange={(e) => setFilter(e.target.value)} style={{ width: '100%', marginBottom: 8 }} />
                <div className="table-wrap">
                  <table className="data-table">
                    <thead>
                      <tr>
                        {['channel', 'label', 'epoch_id', ...result.features].map((col) => (
                          <th
                            key={col}
                            onClick={() => {
                              if (sortCol === col) setSortAsc(!sortAsc);
                              else {
                                setSortCol(col);
                                setSortAsc(true);
                              }
                            }}
                          >
                            {col}
                          </th>
                        ))}
                      </tr>
                    </thead>
                    <tbody>
                      {pageRows.map((row, i) => (
                        <tr key={`${row.channel}-${row.epoch_id}-${i}`}>
                          <td>{row.channel}</td>
                          <td>{row.label ?? '—'}</td>
                          <td>{row.epoch_id ?? '—'}</td>
                          {result.features.map((f) => {
                            const v = row[f];
                            const nan = row.nan_flags && typeof row.nan_flags === 'object' && (row.nan_flags as Record<string, boolean>)[f];
                            return (
                              <td key={f}>
                                {typeof v === 'number' ? (Number.isNaN(v) ? <span className="nan-flag">NaN</span> : v.toFixed(4)) : '—'}
                                {nan ? <span className="nan-flag"> !</span> : null}
                              </td>
                            );
                          })}
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
                <div style={{ display: 'flex', gap: 8, marginTop: 8 }}>
                  <button type="button" className="btn" disabled={page === 0} onClick={() => setPage(page - 1)}>
                    Prev
                  </button>
                  <span className="field-hint">
                    Page {page + 1} / {Math.max(1, Math.ceil(rows.length / pageSize))}
                  </span>
                  <button
                    type="button"
                    className="btn"
                    disabled={(page + 1) * pageSize >= rows.length}
                    onClick={() => setPage(page + 1)}
                  >
                    Next
                  </button>
                </div>
              </>
            ) : null}
            {tab === 'bar' ? (
              <>
                <select value={barFeature} onChange={(e) => setBarFeature(e.target.value)}>
                  {result.features.map((f) => (
                    <option key={f} value={f}>
                      {f}
                    </option>
                  ))}
                </select>
                <PlotChart data={barTraces} layout={{ yaxis: { title: { text: barFeature } } }} />
              </>
            ) : null}
            {tab === 'heatmap' && heatmap ? (
              <PlotChart
                data={[
                  {
                    type: 'heatmap',
                    z: heatmap.z,
                    x: heatmap.chs,
                    y: heatmap.feats,
                    colorscale: 'RdBu',
                    zmid: 0,
                  },
                ]}
                layout={{ xaxis: { title: { text: 'Channel' } }, yaxis: { title: { text: 'Feature' } } }}
                height={400}
              />
            ) : null}
            {tab === 'labels' ? (
              <>
                <select value={barFeature} onChange={(e) => setBarFeature(e.target.value)}>
                  {result.features.map((f) => (
                    <option key={f} value={f}>
                      {f}
                    </option>
                  ))}
                </select>
                {labelCompare.length ? (
                  <PlotChart data={labelCompare} layout={{ barmode: 'group' }} />
                ) : (
                  <p className="field-hint">No epoch labels in this stage.</p>
                )}
              </>
            ) : null}
          </>
        )}
      </section>
    </div>
  );
}