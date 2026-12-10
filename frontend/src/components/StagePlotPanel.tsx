import { useEffect, useMemo, useState } from 'react';
import type { Data } from 'plotly.js';
import { api, ApiClientError } from '../api';
import { AFTER_COLOR, BEFORE_COLOR } from '../colors';
import { useSession } from '../context/SessionContext';
import type { PipelineStep, PsdResponse, SignalResponse } from '../types';
import { RAW_STAGE } from '../types';
import { stageDisplayName, upstreamStageId } from '../utils/stageLabels';
import { PlotChart } from './PlotChart';
import { overlayTimeSeriesLayout } from '../utils/plotLayout';

interface Props {
  activeStep?: PipelineStep | null;
  extraTab?: { id: string; label: string; content: React.ReactNode } | null;
}

export function StagePlotPanel({ activeStep = null, extraTab = null }: Props) {
  const {
    sessionId,
    viewStage,
    setViewStage,
    selectedChannels,
    signalStart,
    signalDuration,
    availableStages,
    steps,
    refreshSteps,
    epochedStageIds,
  } = useSession();
  const [tab, setTab] = useState<'time' | 'psd' | string>('time');
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [before, setBefore] = useState<SignalResponse | null>(null);
  const [after, setAfter] = useState<SignalResponse | null>(null);
  const [psdBefore, setPsdBefore] = useState<PsdResponse | null>(null);
  const [psdAfter, setPsdAfter] = useState<PsdResponse | null>(null);
  const [epochIndex, setEpochIndex] = useState(0);
  const [averageEpochs, setAverageEpochs] = useState(false);

  const compareStep = useMemo(() => {
    if (activeStep) return activeStep;
    if (epochedStageIds.has(viewStage)) return viewStage as PipelineStep;
    return null;
  }, [activeStep, viewStage, epochedStageIds]);

  const beforeStage = compareStep ? upstreamStageId(compareStep) : RAW_STAGE;
  const afterStage = availableStages.some((s) => s.id === viewStage) ? viewStage : RAW_STAGE;
  const afterEpoched = epochedStageIds.has(afterStage);
  const beforeEpoched = epochedStageIds.has(beforeStage);
  const alignBeforeToEpoch = afterEpoched && !beforeEpoched;
  const equalLength =
    afterEpoched &&
    steps.find((s) => s.step === afterStage)?.snapshot?.extra?.equal_length === true;

  useEffect(() => {
    if (extraTab && tab !== extraTab.id && tab !== 'time' && tab !== 'psd') {
      setTab(extraTab.id);
    }
  }, [extraTab, tab]);

  useEffect(() => {
    if (!sessionId || selectedChannels.length === 0) return;
    let cancelled = false;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const ch = selectedChannels.join(',');
        const epochSlice = {
          channels: ch,
          max_points: 5000,
          epoch_index: epochIndex,
          average_epochs: averageEpochs,
        };
        const beforeParams = beforeEpoched
          ? { ...epochSlice, stage: beforeStage }
          : alignBeforeToEpoch
            ? { ...epochSlice, stage: beforeStage, match_epoch_from: afterStage }
            : {
                channels: ch,
                start: signalStart,
                duration: signalDuration,
                max_points: 5000,
                stage: beforeStage,
              };
        const afterParams = { ...epochSlice, stage: afterStage };
        const [b, a, pb, pa] = await Promise.all([
          api.signal(sessionId, beforeParams),
          api.signal(sessionId, afterEpoched ? afterParams : { ...beforeParams, stage: afterStage }),
          api.psd(sessionId, beforeStage, ch),
          api.psd(sessionId, afterStage, ch),
        ]);
        if (!cancelled) {
          setBefore(b);
          setAfter(a);
          setPsdBefore(pb);
          setPsdAfter(pa);
        }
      } catch (e) {
        if (!cancelled) {
          setError(e instanceof ApiClientError ? e.message : 'Failed to load plots');
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [
    sessionId,
    selectedChannels,
    signalStart,
    signalDuration,
    beforeStage,
    afterStage,
    epochIndex,
    averageEpochs,
    beforeEpoched,
    afterEpoched,
    alignBeforeToEpoch,
  ]);

  const epochOptions = after?.epoch_meta?.epochs ?? [];

  const timeTraces = useMemo(() => {
    if (!before || !after) return [] as Data[];
    const traces: Data[] = [];
    const shared = [...new Set(before.channels.filter((c) => after.channels.includes(c)))];
    const many = shared.length > 6;
    let showBeforeLeg = true;
    let showAfterLeg = true;
    for (const ch of shared) {
      const bi = before.channels.indexOf(ch);
      const ai = after.channels.indexOf(ch);
      traces.push({
        x: before.times_s,
        y: before.data_uv[bi],
        name: many && showBeforeLeg ? `Before (${shared.length} ch)` : `${ch} (before)`,
        line: { color: BEFORE_COLOR, width: 1 },
        opacity: 0.75,
        legendgroup: ch,
        showlegend: showBeforeLeg,
      });
      showBeforeLeg = false;
      traces.push({
        x: after.times_s,
        y: after.data_uv[ai],
        name: many && showAfterLeg ? `After (${shared.length} ch)` : `${ch} (after)`,
        line: { color: AFTER_COLOR, width: 1.5 },
        legendgroup: ch,
        showlegend: showAfterLeg,
      });
      showAfterLeg = false;
    }
    return traces;
  }, [before, after]);

  const overlayChannelCount = useMemo(() => {
    if (!before || !after) return 0;
    return before.channels.filter((c) => after.channels.includes(c)).length;
  }, [before, after]);

  const psdTraces = useMemo(() => {
    if (!psdBefore || !psdAfter) return [] as Data[];
    const traces: Data[] = [];
    const shared = psdBefore.channels.filter((c) => psdAfter.channels.includes(c));
    for (const ch of shared) {
      const bi = psdBefore.channels.indexOf(ch);
      const ai = psdAfter.channels.indexOf(ch);
      traces.push({
        x: psdBefore.freqs,
        y: psdBefore.psd_uv2_hz[bi],
        name: `${ch} before`,
        line: { color: BEFORE_COLOR },
        type: 'scatter',
      });
      traces.push({
        x: psdAfter.freqs,
        y: psdAfter.psd_uv2_hz[ai],
        name: `${ch} after`,
        line: { color: AFTER_COLOR },
        type: 'scatter',
      });
    }
    return traces;
  }, [psdBefore, psdAfter]);

  const compareLabel = `Before: ${stageDisplayName(beforeStage)} · After: ${stageDisplayName(afterStage)}`;

  const reset = async () => {
    if (!sessionId) return;
    await api.resetPipeline(sessionId);
    await refreshSteps();
    setViewStage(RAW_STAGE);
  };

  const tabs = [
    { id: 'time', label: 'Time series' },
    { id: 'psd', label: 'PSD' },
    ...(extraTab ? [{ id: extraTab.id, label: extraTab.label }] : []),
  ];

  return (
    <div className="card plot-panel">
      <div className="plot-panel-toolbar">
        <div className="field" style={{ margin: 0, minWidth: 180 }}>
          <label htmlFor="stage-select">Stage (after)</label>
          <select id="stage-select" value={afterStage} onChange={(e) => setViewStage(e.target.value)}>
            {availableStages.map((s) => (
              <option key={s.id} value={s.id}>
                {s.label}
              </option>
            ))}
          </select>
        </div>
        <button type="button" className="btn btn-danger" onClick={() => void reset()}>
          Reset pipeline
        </button>
        <span className="compare-caption">{compareLabel}</span>
      </div>

      {afterEpoched && tab === 'time' ? (
        <div className="epoch-controls">
          {!averageEpochs ? (
            <div className="field" style={{ margin: 0 }}>
              <label>Epoch</label>
              <select value={epochIndex} onChange={(e) => setEpochIndex(Number(e.target.value))}>
                {epochOptions.map((ep) => (
                  <option key={ep.index} value={ep.index}>
                    #{ep.index} — {ep.label || 'window'}
                  </option>
                ))}
              </select>
            </div>
          ) : null}
          {equalLength ? (
            <label className="epoch-avg-toggle">
              <input
                type="checkbox"
                checked={averageEpochs}
                onChange={(e) => setAverageEpochs(e.target.checked)}
              />
              Show average across epochs
            </label>
          ) : null}
        </div>
      ) : null}

      <div className="tabs">
        {tabs.map((t) => (
          <button key={t.id} type="button" className={`tab ${tab === t.id ? 'active' : ''}`} onClick={() => setTab(t.id)}>
            {t.label}
          </button>
        ))}
      </div>

      {error ? <div className="banner-error">{error}</div> : null}
      {loading ? <p className="loading-state">Loading plots…</p> : null}

      {!loading && tab === 'time' && timeTraces.length > 0 ? (
        <PlotChart data={timeTraces} layout={overlayTimeSeriesLayout(overlayChannelCount, afterEpoched)} />
      ) : null}

      {!loading && tab === 'psd' && psdTraces.length > 0 ? (
        <PlotChart
          data={psdTraces}
          layout={{
            title: { text: 'Power spectral density', x: 0, xanchor: 'left' },
            xaxis: { title: { text: 'Frequency (Hz)' } },
            yaxis: { title: { text: 'PSD (µV²/Hz)' }, type: 'log' },
            legend: {
              orientation: 'v',
              x: 1.02,
              xanchor: 'left',
              y: 1,
              yanchor: 'top',
            },
            margin: { r: 120, b: 56 },
            showlegend: overlayChannelCount <= 12,
          }}
        />
      ) : null}

      {extraTab && tab === extraTab.id ? extraTab.content : null}

      {steps.some((s) => s.status === 'stale') ? (
        <div className="banner-warn">Some downstream steps are stale — re-apply or reset.</div>
      ) : null}
    </div>
  );
}

export function channelColors(n: number): string[] {
  const palette = ['#000000', '#E69F00', '#56B4E9', '#009E73', '#F0E442', '#0072B2', '#D55E00', '#CC79A7'];
  return Array.from({ length: n }, (_, i) => palette[i % palette.length]);
}