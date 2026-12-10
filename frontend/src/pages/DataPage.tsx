import { useCallback, useEffect, useState } from 'react';
import type { Data } from 'plotly.js';
import { api, ApiClientError } from '../api';
import { ChannelMultiSelect } from '../components/ChannelMultiSelect';
import { PlotChart } from '../components/PlotChart';
import { dataViewerPsdLayout, dataViewerSignalLayout } from '../utils/plotLayout';
import { channelColors } from '../components/StagePlotPanel';
import { useSession } from '../context/SessionContext';
import type { EventsResponse, PreloadedDataset, PsdResponse, SignalResponse } from '../types';
import { RAW_STAGE } from '../types';

export function DataPage() {
  const {
    sessionId,
    metadata,
    setSession,
    badChannels,
    selectedChannels,
    setSelectedChannels,
    signalStart,
    setSignalStart,
    signalDuration,
    setSignalDuration,
    sessionRestoreError,
    restoring,
  } = useSession();
  const [datasets, setDatasets] = useState<PreloadedDataset[]>([]);
  const [loadingDs, setLoadingDs] = useState(true);
  const [loadErr, setLoadErr] = useState<string | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [uploadPct, setUploadPct] = useState(0);
  const [csvRequired, setCsvRequired] = useState(false);
  const [csvForm, setCsvForm] = useState({
    sfreq: 250,
    orientation: 'channels_x_samples',
    header: false,
    units: 'uV',
  });
  const [events, setEvents] = useState<EventsResponse | null>(null);
  const [signal, setSignal] = useState<SignalResponse | null>(null);
  const [psd, setPsd] = useState<PsdResponse | null>(null);
  const [viewTab, setViewTab] = useState<'signal' | 'psd'>('signal');

  useEffect(() => {
    api
      .listDatasets()
      .then((r) => setDatasets(r.datasets))
      .catch(() => setLoadErr('Could not load preloaded datasets'))
      .finally(() => setLoadingDs(false));
  }, []);

  const refreshViews = useCallback(async (sid: string) => {
    if (!selectedChannels.length) return;
    const ch = selectedChannels.join(',');
    const [ev, sig, p] = await Promise.all([
      api.sessionEvents(sid),
      api.signal(sid, { stage: RAW_STAGE, channels: ch, start: signalStart, duration: signalDuration, max_points: 5000 }),
      api.psd(sid, RAW_STAGE, ch),
    ]);
    setEvents(ev);
    setSignal(sig);
    setPsd(p);
  }, [selectedChannels, signalStart, signalDuration]);

  useEffect(() => {
    if (sessionId) void refreshViews(sessionId);
  }, [sessionId, refreshViews]);

  const pickPreloaded = async (id: string) => {
    setBusy(id);
    setLoadErr(null);
    try {
      const res = await api.createPreloaded(id);
      setSession(res.session_id, res.metadata);
      setCsvRequired(false);
    } catch (e) {
      setLoadErr(e instanceof ApiClientError ? e.message : 'Failed to load dataset');
    } finally {
      setBusy(null);
    }
  };

  const onFile = async (file: File) => {
    setBusy('upload');
    setLoadErr(null);
    setUploadPct(0);
    try {
      const res = await api.uploadSession(file, setUploadPct);
      setSession(res.session_id, res.metadata, res.bad_channels);
      setCsvRequired(Boolean(res.csv_form_required));
    } catch (e) {
      setLoadErr(e instanceof ApiClientError ? e.message : 'Upload failed');
    } finally {
      setBusy(null);
    }
  };

  const submitCsv = async () => {
    if (!sessionId) return;
    setBusy('csv');
    try {
      const { metadata: meta } = await api.submitCsvMetadata(sessionId, csvForm);
      setSession(sessionId, meta);
      setCsvRequired(false);
    } catch (e) {
      setLoadErr(e instanceof ApiClientError ? e.message : 'CSV metadata failed');
    } finally {
      setBusy(null);
    }
  };

  const onDrop = (e: React.DragEvent) => {
    e.preventDefault();
    const f = e.dataTransfer.files[0];
    if (f) void onFile(f);
  };

  const signalTraces: Data[] = signal
    ? signal.channels.map((ch, i) => ({
        x: signal.times_s,
        y: signal.data_uv[i],
        name: ch,
        line: { color: channelColors(signal.channels.length)[i] },
      }))
    : [];

  const psdTraces: Data[] = psd
    ? psd.channels.map((ch, i) => ({
        x: psd.freqs,
        y: psd.psd_uv2_hz[i],
        name: ch,
        line: { color: channelColors(psd.channels.length)[i] },
      }))
    : [];

  if (restoring) {
    return <p className="loading-state">Restoring session…</p>;
  }

  return (
    <div>
      {sessionRestoreError ? <div className="banner-warn">{sessionRestoreError}</div> : null}
      {!sessionId ? (
        <div className="grid-2">
          <section className="card">
            <h2>Preloaded dataset</h2>
            {loadingDs ? <p>Loading list…</p> : null}
            {datasets.map((d) => {
              const dur = d.duration_s ?? d.duration_s_approx;
              return (
                <article
                  key={d.id}
                  className="dataset-card"
                  style={{ marginBottom: '1rem', paddingBottom: '1rem', borderBottom: '1px solid var(--line)' }}
                >
                  <div style={{ display: 'flex', alignItems: 'baseline', gap: '0.5rem', flexWrap: 'wrap', marginBottom: '0.25rem' }}>
                    <h3 style={{ margin: 0, fontSize: '0.95rem' }}>{d.short ?? d.name}</h3>
                    {d.synthetic ? (
                      <span className="badge badge-done" style={{ fontSize: '0.7rem' }}>
                        Synthetic
                      </span>
                    ) : null}
                  </div>
                  <p className="field-hint dataset-blurb">{d.description}</p>
                  <p className="field-hint" style={{ margin: '0.35rem 0' }}>
                    {d.channel_count} ch · {d.sampling_rate_hz} Hz · {dur}s
                  </p>
                  {d.contains?.length ? (
                    <div className="tag-row" style={{ display: 'flex', flexWrap: 'wrap', gap: '0.35rem', marginBottom: '0.6rem' }}>
                      {d.contains.map((tag) => (
                        <span key={tag} className="badge badge-not_run" style={{ fontSize: '0.68rem', fontWeight: 400 }}>
                          {tag}
                        </span>
                      ))}
                    </div>
                  ) : null}
                  <button type="button" className="btn btn-primary" disabled={busy !== null} onClick={() => void pickPreloaded(d.id)}>
                    {busy === d.id ? 'Loading…' : 'Load dataset'}
                  </button>
                </article>
              );
            })}
            <p className="field-hint" style={{ marginTop: '0.5rem' }}>
              Synthetic recordings are built from known parts, so you know exactly what each step should remove.
            </p>
          </section>
          <section className="card">
            <h2>Upload file</h2>
            <div
              className="dropzone"
              onDragOver={(e) => e.preventDefault()}
              onDrop={onDrop}
              onClick={() => document.getElementById('file-input')?.click()}
            >
              Drag & drop or click to choose (.edf, .csv, …)
            </div>
            <input
              id="file-input"
              type="file"
              hidden
              accept=".edf,.csv,.bdf,.fif,.set,.gdf"
              onChange={(e) => {
                const f = e.target.files?.[0];
                if (f) void onFile(f);
              }}
            />
            {busy === 'upload' ? (
              <div className="progress-bar">
                <span style={{ width: `${uploadPct * 100}%` }} />
              </div>
            ) : null}
          </section>
        </div>
      ) : null}

      {loadErr ? <div className="banner-error">{loadErr}</div> : null}

      {csvRequired ? (
        <section className="card" style={{ marginTop: '1rem' }}>
          <h2>CSV settings</h2>
          <p className="field-hint">Sampling rate is required before continuing.</p>
          <div className="grid-2">
            <div className="field">
              <label>Sampling rate (Hz)</label>
              <input
                type="number"
                value={csvForm.sfreq}
                onChange={(e) => setCsvForm({ ...csvForm, sfreq: Number(e.target.value) })}
              />
            </div>
            <div className="field">
              <label>Orientation</label>
              <select
                value={csvForm.orientation}
                onChange={(e) => setCsvForm({ ...csvForm, orientation: e.target.value })}
              >
                <option value="channels_x_samples">Channels × samples</option>
                <option value="samples_x_channels">Samples × channels</option>
              </select>
            </div>
            <div className="field">
              <label>Units</label>
              <select value={csvForm.units} onChange={(e) => setCsvForm({ ...csvForm, units: e.target.value })}>
                <option value="uV">µV</option>
                <option value="V">V</option>
              </select>
            </div>
          </div>
          <button type="button" className="btn btn-primary" onClick={() => void submitCsv()}>
            Apply CSV metadata
          </button>
        </section>
      ) : null}

      {metadata && !csvRequired ? (
        <>
          <section className="card" style={{ marginTop: '1rem' }}>
            <h2>Recording metadata</h2>
            <div className="stat-row">
              <div className="stat-card">
                <span className="label">File</span>
                <div className="value">{metadata.filename}</div>
              </div>
              <div className="stat-card">
                <span className="label">Sampling rate</span>
                <div className="value">{metadata.sfreq} Hz</div>
              </div>
              <div className="stat-card">
                <span className="label">Duration</span>
                <div className="value">{metadata.duration_s.toFixed(2)} s</div>
              </div>
            </div>
            {badChannels.length ? (
              <p>
                Flagged channels:{' '}
                {badChannels.map((c) => (
                  <span key={c} className="badge badge-stale">
                    {c}
                  </span>
                ))}
              </p>
            ) : null}
          </section>

          <section className="card">
            <h2>Events</h2>
            {events?.count === 0 ? <p>{events.message ?? 'No events found.'}</p> : null}
            {events && events.count > 0 ? (
              <table className="data-table">
                <thead>
                  <tr>
                    <th>Label</th>
                    <th>Count</th>
                    <th>First (s)</th>
                  </tr>
                </thead>
                <tbody>
                  {(events.summary ?? []).map((row) => (
                    <tr key={row.label}>
                      <td>{row.label}</td>
                      <td>{row.count}</td>
                      <td>{row.first_occurrence_s?.toFixed(3) ?? '—'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            ) : null}
          </section>

          <section className="card">
            <h2>Raw signal viewer</h2>
            <ChannelMultiSelect
              channels={metadata.channel_names}
              selected={selectedChannels}
              onChange={setSelectedChannels}
              badChannels={badChannels}
            />
            <div className="grid-2" style={{ marginTop: '0.75rem' }}>
              <div className="field">
                <label>Start time (s)</label>
                <input type="number" min={0} step={0.5} value={signalStart} onChange={(e) => setSignalStart(Number(e.target.value))} />
              </div>
              <div className="field">
                <label>Window (s)</label>
                <input
                  type="number"
                  min={0.5}
                  step={0.5}
                  max={metadata.duration_s}
                  value={signalDuration}
                  onChange={(e) => setSignalDuration(Number(e.target.value))}
                />
              </div>
            </div>
            <button type="button" className="btn" style={{ marginBottom: '0.75rem' }} onClick={() => sessionId && void refreshViews(sessionId)}>
              Refresh view
            </button>
            <div className="tabs">
              <button type="button" className={`tab ${viewTab === 'signal' ? 'active' : ''}`} onClick={() => setViewTab('signal')}>
                Time series
              </button>
              <button type="button" className={`tab ${viewTab === 'psd' ? 'active' : ''}`} onClick={() => setViewTab('psd')}>
                PSD
              </button>
            </div>
            {viewTab === 'signal' && signalTraces.length ? (
              <PlotChart data={signalTraces} layout={dataViewerSignalLayout(signalTraces.length)} />
            ) : null}
            {viewTab === 'psd' && psdTraces.length ? (
              <PlotChart data={psdTraces} layout={dataViewerPsdLayout(psdTraces.length)} />
            ) : null}
          </section>
        </>
      ) : null}
    </div>
  );
}