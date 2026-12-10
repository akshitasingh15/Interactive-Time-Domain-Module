import { useEffect, useMemo, useRef, useState, type Dispatch, type SetStateAction } from 'react';
import { api, ApiClientError } from '../api';
import { FilterResponseTab, type BandpassParams } from '../components/FilterResponseTab';
import { IcaComponentGrid } from '../components/IcaPanel';
import { LearnMore } from '../components/LearnMore';
import { StagePlotPanel } from '../components/StagePlotPanel';
import { StatusBadge } from '../components/StatusBadge';
import { Tooltip } from '../components/Tooltip';
import { useSession } from '../context/SessionContext';
import { STEP_EDUCATION, STEP_LABELS } from '../stepContent';
import type { PipelineStep, StepInfo } from '../types';
import { PIPELINE_STEPS } from '../types';

type FieldErr = Partial<Record<string, string>>;

function NotchHarmonicField({
  metadata,
  notchFreq,
  checked,
  onChange,
  error,
}: {
  metadata: { sfreq: number } | null;
  notchFreq: number;
  checked: boolean;
  onChange: Dispatch<SetStateAction<boolean>>;
  error?: string;
}) {
  const nyquist = (metadata?.sfreq ?? 0) / 2;
  const harmonicHz = notchFreq * 2;
  const blocked = nyquist > 0 && harmonicHz >= nyquist;
  const tip = blocked
    ? `${harmonicHz} Hz is above the Nyquist frequency of ${nyquist} Hz`
    : 'Optional 2× line frequency (must stay below Nyquist)';
  return (
    <div className="field">
      <Tooltip title={tip}>
        <label style={{ display: 'flex', gap: 8, alignItems: 'center', opacity: blocked ? 0.55 : 1 }}>
          <input
            type="checkbox"
            disabled={blocked}
            checked={checked && !blocked}
            onChange={(e) => onChange(e.target.checked)}
          />
          Remove 2× harmonic ({harmonicHz} Hz)
        </label>
      </Tooltip>
      {error ? <div className="field-error">{error}</div> : null}
    </div>
  );
}

function Field({ label, hint, error, children }: { label: string; hint?: string; error?: string; children: React.ReactNode }) {
  return (
    <div className="field">
      <Tooltip title={hint ?? label}>
        <label>{label}</label>
      </Tooltip>
      {children}
      {error ? <div className="field-error">{error}</div> : null}
    </div>
  );
}

export function PreprocessPage() {
  const { sessionId, metadata, steps, refreshSteps, setViewStage } = useSession();
  const [open, setOpen] = useState<PipelineStep | null>('channel_selection');
  const [running, setRunning] = useState<PipelineStep | null>(null);
  const [fieldErr, setFieldErr] = useState<FieldErr>({});
  const [stepWarn, setStepWarn] = useState<string | null>(null);

  // Step param state
  const [excludeNonEeg, setExcludeNonEeg] = useState(true);
  const [detrend, setDetrend] = useState('linear');
  const [notchFreq, setNotchFreq] = useState(50);
  const [notchHarmonics, setNotchHarmonics] = useState(false);
  const [bandpass, setBandpass] = useState<BandpassParams>({
    high_pass: '1',
    low_pass: '40',
    filter_type: 'fir',
    order: 4,
    rp: 0.5,
    rs: 40,
    fir_window: 'hamming',
  });
  const [compareFilters, setCompareFilters] = useState(false);
  const [reref, setReref] = useState('original');
  const [artifactMethod, setArtifactMethod] = useState('none');
  const [thresholdUv, setThresholdUv] = useState(100);
  const [marginMs, setMarginMs] = useState(50);
  const [icaMethod, setIcaMethod] = useState('infomax');
  const [icaN, setIcaN] = useState<number | ''>(20);
  const [icaJob, setIcaJob] = useState<string | null>(null);
  const [icaProgress, setIcaProgress] = useState(0);
  const [icaExclude, setIcaExclude] = useState<number[]>([]);
  const [epochMode, setEpochMode] = useState('sliding');
  const [epochLen, setEpochLen] = useState(2);
  const [epochOverlap, setEpochOverlap] = useState(0);
  const [epochLabels, setEpochLabels] = useState<string[]>([]);
  const [tmin, setTmin] = useState(-0.2);
  const [tmax, setTmax] = useState(0.8);
  const [startLabel, setStartLabel] = useState('');
  const [endLabel, setEndLabel] = useState('');
  const [baselineStart, setBaselineStart] = useState(-0.2);
  const [baselineEnd, setBaselineEnd] = useState(0);
  const [targetSfreq, setTargetSfreq] = useState<number | ''>('');
  const [normMethod, setNormMethod] = useState('none');
  const [eventLabels, setEventLabels] = useState<string[]>([]);

  const formsHydrated = useRef(false);

  useEffect(() => {
    formsHydrated.current = false;
  }, [sessionId]);

  useEffect(() => {
    if (!sessionId) return;
    void refreshSteps();
  }, [sessionId, refreshSteps]);

  useEffect(() => {
    if (formsHydrated.current || !steps.length) return;
    const done = (step: PipelineStep) => steps.find((s) => s.step === step && s.status === 'done')?.snapshot?.parameters;
    const p = done('channel_selection');
    if (p && typeof p.exclude_non_eeg === 'boolean') setExcludeNonEeg(p.exclude_non_eeg as boolean);
    const det = done('detrend');
    if (det?.method) setDetrend(String(det.method));
    const notch = done('notch');
    if (notch?.frequency != null) setNotchFreq(Number(notch.frequency));
    if (notch && Array.isArray(notch.harmonics) && notch.harmonics.length) setNotchHarmonics(true);
    const bp = done('bandpass');
    if (bp) {
      setBandpass((prev) => ({
        ...prev,
        high_pass: bp.high_pass != null ? String(bp.high_pass) : prev.high_pass,
        low_pass: bp.low_pass != null ? String(bp.low_pass) : prev.low_pass,
        filter_type: String(bp.filter_type ?? prev.filter_type),
        order: Number(bp.order ?? prev.order),
        rp: Number(bp.rp ?? prev.rp),
        rs: Number(bp.rs ?? prev.rs),
        fir_window: String(bp.fir_window ?? prev.fir_window),
      }));
    }
    const ref = done('rereference');
    if (ref?.method) setReref(String(ref.method));
    const art = done('artifact_removal');
    if (art?.method) setArtifactMethod(String(art.method));
    if (art?.threshold_uv != null) setThresholdUv(Number(art.threshold_uv));
    if (art?.margin_ms != null) setMarginMs(Number(art.margin_ms));
    const ep = done('epoching');
    if (ep?.mode) {
      setEpochMode(String(ep.mode));
      if (ep.mode === 'sliding') {
        if (ep.length_s != null) setEpochLen(Number(ep.length_s));
        if (ep.overlap != null) setEpochOverlap(Number(ep.overlap));
      }
      if (ep.mode === 'event_locked') {
        if (Array.isArray(ep.labels)) setEpochLabels(ep.labels.map(String));
        if (ep.tmin != null) setTmin(Number(ep.tmin));
        if (ep.tmax != null) setTmax(Number(ep.tmax));
      }
      if (ep.mode === 'start_end') {
        if (ep.start_label) setStartLabel(String(ep.start_label));
        if (ep.end_label) setEndLabel(String(ep.end_label));
      }
    }
    const bl = done('baseline_correction');
    if (bl?.start != null) setBaselineStart(Number(bl.start));
    if (bl?.end != null) setBaselineEnd(Number(bl.end));
    const rs = done('resampling');
    if (rs?.target_sfreq != null) setTargetSfreq(Number(rs.target_sfreq));
    const nm = done('normalise');
    if (nm?.method) setNormMethod(String(nm.method));
  formsHydrated.current = true;
  }, [steps]);

  useEffect(() => {
    if (!sessionId) return;
    api.sessionEvents(sessionId).then((ev) => {
      const labels = [...new Set((ev.summary ?? []).map((s) => s.label))];
      setEventLabels(labels);
      if (!epochLabels.length && labels.length) setEpochLabels(labels.slice(0, 2));
    });
  }, [sessionId, epochLabels.length]);

  useEffect(() => {
    if (!icaJob) return;
    const iv = window.setInterval(async () => {
      const j = await api.jobStatus(icaJob);
      setIcaProgress(j.progress);
      if (j.status === 'done' || j.status === 'completed' || j.status === 'failed') {
        window.clearInterval(iv);
        setIcaJob(null);
        if (j.status === 'failed') setStepWarn(j.error ?? 'ICA failed');
      }
    }, 800);
    return () => window.clearInterval(iv);
  }, [icaJob]);

  const stepMap = useMemo(() => {
    const m = new Map<PipelineStep, StepInfo>();
    steps.forEach((s) => m.set(s.step, s));
    return m;
  }, [steps]);

  const apply = async (step: PipelineStep, body: Record<string, unknown>) => {
    if (!sessionId) return;
    setRunning(step);
    setFieldErr({});
    setStepWarn(null);
    try {
      const res = await api.applyStep(sessionId, step, body);
      await refreshSteps();
      setViewStage(step);
      if (res.warning) setStepWarn(res.warning);
    } catch (e) {
      if (e instanceof ApiClientError && e.field) {
        const key = e.field.replace(/\[\d+\]/, '');
        setFieldErr({ [key]: e.message });
      } else setStepWarn(e instanceof ApiClientError ? e.message : 'Step failed');
    } finally {
      setRunning(null);
    }
  };

  const fitIca = async () => {
    if (!sessionId) return;
    setStepWarn(null);
    try {
      const res = await api.icaFit(sessionId, { method: icaMethod, n_components: icaN === '' ? undefined : icaN });
      setIcaJob(res.job_id);
      if (res.warnings.length) setStepWarn(res.warnings.join(' '));
    } catch (e) {
      setStepWarn(e instanceof ApiClientError ? e.message : 'ICA fit failed');
    }
  };

  const extraTab = useMemo(() => {
    if (open === 'bandpass' && sessionId) {
      return {
        id: 'filter',
        label: 'Filter response',
        content: (
          <FilterResponseTab sessionId={sessionId} params={bandpass} compareAll={compareFilters} />
        ),
      };
    }
    if (open === 'artifact_removal' && artifactMethod !== 'threshold' && sessionId && icaJob === null) {
      return {
        id: 'components',
        label: 'Components',
        content: <IcaComponentGrid sessionId={sessionId} exclude={icaExclude} onExcludeChange={setIcaExclude} />,
      };
    }
    return null;
  }, [open, sessionId, bandpass, compareFilters, artifactMethod, icaExclude, icaJob]);

  const toggle = (step: PipelineStep) => setOpen((prev) => (prev === step ? null : step));

  const renderStep = (step: PipelineStep) => {
    const info = stepMap.get(step);
    const edu = STEP_EDUCATION[step];
    const snap = info?.snapshot;

    const stats = snap
      ? [
          { label: 'Channels', value: String(snap.n_channels) },
          { label: 'Rate', value: `${snap.sfreq} Hz` },
          snap.epoch_count
            ? { label: 'Epochs', value: String(snap.epoch_count) }
            : { label: 'Status', value: info?.status ?? '—' },
        ].slice(0, 3)
      : [];

    return (
      <div key={step} className="accordion-item">
        <button type="button" className="accordion-head" onClick={() => toggle(step)}>
          <span className="title">{STEP_LABELS[step]}</span>
          <StatusBadge status={info?.status ?? 'not_run'} />
        </button>
        {open === step ? (
          <div className="accordion-body">
            <p>{edu.lead}</p>
            <LearnMore problem={edu.problem} fix={edu.fix} result={edu.result} />

            {step === 'channel_selection' ? (
              <label style={{ display: 'flex', gap: 8, margin: '0.5rem 0' }}>
                <input type="checkbox" checked={excludeNonEeg} onChange={(e) => setExcludeNonEeg(e.target.checked)} />
                Exclude non-EEG channels by default
              </label>
            ) : null}

            {step === 'detrend' ? (
              <Field label="Method" hint="Remove DC offset and slow drift before filtering">
                <select value={detrend} onChange={(e) => setDetrend(e.target.value)}>
                  <option value="linear">Linear detrend</option>
                  <option value="mean">Mean removal</option>
                  <option value="none">None (skip)</option>
                </select>
              </Field>
            ) : null}

            {step === 'notch' ? (
              <>
                <Field label="Mains frequency (Hz)" hint="Line noise: 50 Hz (EU) or 60 Hz (US) — must be below Nyquist">
                  <select value={notchFreq} onChange={(e) => setNotchFreq(Number(e.target.value))}>
                    <option value={50}>50 Hz</option>
                    <option value={60}>60 Hz</option>
                  </select>
                </Field>
                <NotchHarmonicField
                  metadata={metadata}
                  notchFreq={notchFreq}
                  checked={notchHarmonics}
                  onChange={setNotchHarmonics}
                  error={fieldErr.harmonics}
                />
              </>
            ) : null}

            {step === 'bandpass' ? (
              <>
                <div className="grid-2">
                  <Field label="High-pass (Hz)" hint="High-pass: attenuates slow drift below cutoff" error={fieldErr.high_pass}>
                    <input value={bandpass.high_pass} onChange={(e) => setBandpass({ ...bandpass, high_pass: e.target.value })} />
                  </Field>
                  <Field label="Low-pass (Hz)" hint="Low-pass: limits band before resampling (Nyquist rule)" error={fieldErr.low_pass}>
                    <input value={bandpass.low_pass} onChange={(e) => setBandpass({ ...bandpass, low_pass: e.target.value })} />
                  </Field>
                </div>
                <Field label="Filter type" hint="IIR Butterworth vs FIR linear-phase windows">
                  <select value={bandpass.filter_type} onChange={(e) => setBandpass({ ...bandpass, filter_type: e.target.value })}>
                    <option value="butterworth">Butterworth</option>
                    <option value="cheby1">Chebyshev I</option>
                    <option value="cheby2">Chebyshev II</option>
                    <option value="fir">FIR</option>
                  </select>
                </Field>
                {(bandpass.filter_type === 'butterworth' || bandpass.filter_type === 'cheby1' || bandpass.filter_type === 'cheby2') && (
                  <Field label="Order" hint="Filter order — sharper cutoff, more ringing">
                    <input type="number" min={1} max={12} value={bandpass.order} onChange={(e) => setBandpass({ ...bandpass, order: Number(e.target.value) })} />
                  </Field>
                )}
                {bandpass.filter_type === 'cheby1' ? (
                  <Field label="Passband ripple (dB)" hint="Chebyshev I passband ripple">
                    <input type="number" step={0.1} value={bandpass.rp} onChange={(e) => setBandpass({ ...bandpass, rp: Number(e.target.value) })} />
                  </Field>
                ) : null}
                {bandpass.filter_type === 'cheby2' ? (
                  <Field label="Stopband attenuation (dB)" hint="Chebyshev II stopband attenuation">
                    <input type="number" value={bandpass.rs} onChange={(e) => setBandpass({ ...bandpass, rs: Number(e.target.value) })} />
                  </Field>
                ) : null}
                {bandpass.filter_type === 'fir' ? (
                  <Field label="Window" hint="FIR window shapes the transition band">
                    <select value={bandpass.fir_window} onChange={(e) => setBandpass({ ...bandpass, fir_window: e.target.value })}>
                      <option value="hamming">Hamming</option>
                      <option value="hann">Hann</option>
                      <option value="blackman">Blackman</option>
                    </select>
                  </Field>
                ) : null}
                <label style={{ display: 'flex', gap: 8, margin: '0.5rem 0' }}>
                  <input type="checkbox" checked={compareFilters} onChange={(e) => setCompareFilters(e.target.checked)} />
                  Overlay all four filter types (preview tab)
                </label>
              </>
            ) : null}

            {step === 'rereference' ? (
              <Field label="Reference" hint="Average reference helps ICA / ICLabel (RF-02)">
                <select value={reref} onChange={(e) => setReref(e.target.value)}>
                  <option value="original">Original</option>
                  <option value="average">Common average</option>
                  <option value="linked_mastoids">Linked mastoids</option>
                </select>
              </Field>
            ) : null}

            {step === 'artifact_removal' ? (
              <>
                <Field label="Method" hint="ICA separates sources; threshold repairs amplitude spikes">
                  <select value={artifactMethod} onChange={(e) => setArtifactMethod(e.target.value)}>
                    <option value="none">None</option>
                    <option value="threshold">Threshold only</option>
                    <option value="ica">ICA only</option>
                    <option value="both">Both (ICA then threshold)</option>
                  </select>
                </Field>
                {artifactMethod === 'both' ? (
                  <p className="field-hint">Both runs ICA first, then threshold cleaning on the ICA output.</p>
                ) : null}
                {(artifactMethod === 'threshold' || artifactMethod === 'both') && (
                  <>
                    <Field label="Threshold (µV)" hint="Peak-to-peak limit for artifact marking">
                      <input type="number" value={thresholdUv} onChange={(e) => setThresholdUv(Number(e.target.value))} />
                    </Field>
                    <Field label="Margin (ms)" hint="Pad artifact segments in time">
                      <input type="number" value={marginMs} onChange={(e) => setMarginMs(Number(e.target.value))} />
                    </Field>
                  </>
                )}
                {(artifactMethod === 'ica' || artifactMethod === 'both') && (
                  <>
                    <Field label="ICA method" hint="Extended Infomax default for EEG">
                      <select value={icaMethod} onChange={(e) => setIcaMethod(e.target.value)}>
                        <option value="infomax">Extended Infomax</option>
                        <option value="fastica">FastICA</option>
                      </select>
                    </Field>
                    <Field label="Components" hint="At most channels − 1 (V-08)">
                      <input type="number" value={icaN} onChange={(e) => setIcaN(e.target.value === '' ? '' : Number(e.target.value))} />
                    </Field>
                    <button type="button" className="btn" disabled={icaJob !== null} onClick={() => void fitIca()}>
                      Fit ICA
                    </button>
                    {icaJob ? (
                      <div className="progress-bar">
                        <span style={{ width: `${icaProgress * 100}%` }} />
                      </div>
                    ) : null}
                  </>
                )}
              </>
            ) : null}

            {step === 'epoching' ? (
              <>
                <Field label="Mode" hint="Sliding windows vs event-locked vs start/end markers">
                  <select value={epochMode} onChange={(e) => setEpochMode(e.target.value)}>
                    <option value="sliding">Sliding window</option>
                    <option value="event_locked">Event-locked</option>
                    <option value="start_end">Start–end</option>
                    <option value="continuous">Skip</option>
                  </select>
                </Field>
                {epochMode === 'sliding' ? (
                  <div className="grid-2">
                    <Field label="Length (s)" hint="Epoch duration — overlap controls stride">
                      <input type="number" step={0.25} value={epochLen} onChange={(e) => setEpochLen(Number(e.target.value))} />
                    </Field>
                    <Field label="Overlap (0–1)" hint="Fraction overlap between windows">
                      <input type="number" step={0.05} min={0} max={0.95} value={epochOverlap} onChange={(e) => setEpochOverlap(Number(e.target.value))} />
                    </Field>
                  </div>
                ) : null}
                {epochMode === 'event_locked' ? (
                  <>
                    <Field label="Labels">
                      <select
                        multiple
                        value={epochLabels}
                        onChange={(e) => setEpochLabels([...e.target.selectedOptions].map((o) => o.value))}
                        style={{ height: 80 }}
                      >
                        {eventLabels.map((l) => (
                          <option key={l} value={l}>
                            {l}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <button type="button" className="btn" onClick={() => setEpochLabels([...eventLabels])}>
                      Select all labels
                    </button>
                    <div className="grid-2">
                      <Field label="tmin (s)" hint="Epoch start relative to event">
                        <input type="number" step={0.05} value={tmin} onChange={(e) => setTmin(Number(e.target.value))} />
                      </Field>
                      <Field label="tmax (s)" hint="Epoch end relative to event">
                        <input type="number" step={0.05} value={tmax} onChange={(e) => setTmax(Number(e.target.value))} />
                      </Field>
                    </div>
                  </>
                ) : null}
                {epochMode === 'start_end' ? (
                  <div className="grid-2">
                    <Field label="Start label">
                      <select value={startLabel} onChange={(e) => setStartLabel(e.target.value)}>
                        <option value="">—</option>
                        {eventLabels.map((l) => (
                          <option key={l} value={l}>
                            {l}
                          </option>
                        ))}
                      </select>
                    </Field>
                    <Field label="End label">
                      <select value={endLabel} onChange={(e) => setEndLabel(e.target.value)}>
                        <option value="">—</option>
                        {eventLabels.map((l) => (
                          <option key={l} value={l}>
                            {l}
                          </option>
                        ))}
                      </select>
                    </Field>
                  </div>
                ) : null}
              </>
            ) : null}

            {step === 'baseline_correction' ? (
              <>
                {stepMap.get('epoching')?.snapshot?.extra?.equal_length === false ? (
                  <p className="field-hint" title="Baseline needs equal-length event-locked epochs">
                    Disabled: only equal-length event-locked epochs support baseline correction.
                  </p>
                ) : (
                  <div className="grid-2">
                    <Field label="Baseline start (s)" hint="Pre-stimulus baseline window start">
                      <input type="number" step={0.05} value={baselineStart} onChange={(e) => setBaselineStart(Number(e.target.value))} />
                    </Field>
                    <Field label="Baseline end (s)" hint="Usually 0 s at stimulus onset">
                      <input type="number" step={0.05} value={baselineEnd} onChange={(e) => setBaselineEnd(Number(e.target.value))} />
                    </Field>
                  </div>
                )}
              </>
            ) : null}

            {step === 'resampling' ? (
              <Field
                label="Target rate (Hz)"
                hint="Must be ≥ 2.5× low-pass cutoff to avoid aliasing (RS-01)"
                error={fieldErr.target_sfreq}
              >
                <input
                  type="number"
                  placeholder="Leave blank to skip"
                  value={targetSfreq}
                  onChange={(e) => setTargetSfreq(e.target.value === '' ? '' : Number(e.target.value))}
                />
              </Field>
            ) : null}

            {step === 'normalise' ? (
              <Field label="Method" hint="Normalising removes meaningful amplitude for features">
                <select value={normMethod} onChange={(e) => setNormMethod(e.target.value)}>
                  <option value="none">None (default)</option>
                  <option value="zscore">Z-score</option>
                  <option value="minmax">Min–max</option>
                </select>
              </Field>
            ) : null}

            {stats.length ? (
              <div className="stat-row">
                {stats.map((s) => (
                  <div key={s.label} className="stat-card">
                    <span className="label">{s.label}</span>
                    <div className="value">{s.value}</div>
                  </div>
                ))}
              </div>
            ) : null}

            {stepWarn ? <div className="banner-warn">{stepWarn}</div> : null}

            <button
              type="button"
              className="btn btn-primary"
              disabled={running !== null}
              onClick={() => void onApplyStep(step)}
            >
              {running === step ? 'Running…' : 'Apply step'}
            </button>
          </div>
        ) : null}
      </div>
    );
  };

  async function onApplyStep(step: PipelineStep) {
    if (!sessionId) return;
    if (step === 'channel_selection') return apply(step, { exclude_non_eeg: excludeNonEeg });
    if (step === 'detrend') return apply(step, { method: detrend });
    if (step === 'notch')
      return apply(step, {
        frequency: notchFreq,
        harmonics: notchHarmonics ? [notchFreq * 2] : undefined,
      });
    if (step === 'bandpass')
      return apply(step, {
        high_pass: bandpass.high_pass ? Number(bandpass.high_pass) : null,
        low_pass: bandpass.low_pass ? Number(bandpass.low_pass) : null,
        filter_type: bandpass.filter_type,
        order: bandpass.order,
        rp: bandpass.rp,
        rs: bandpass.rs,
        fir_window: bandpass.fir_window,
      });
    if (step === 'rereference') return apply(step, { method: reref });
    if (step === 'artifact_removal') {
      if (artifactMethod === 'ica') {
        try {
          await api.icaApply(sessionId, icaExclude);
          await refreshSteps();
          setViewStage('artifact_removal');
        } catch (e) {
          setStepWarn(e instanceof ApiClientError ? e.message : 'ICA apply failed');
        }
        return;
      }
      return apply(step, {
        method: artifactMethod,
        threshold_uv: thresholdUv,
        margin_ms: marginMs,
        exclude: icaExclude,
      });
    }
    if (step === 'epoching') {
      if (epochMode === 'continuous') return apply(step, { mode: 'continuous', skipped: true });
      if (epochMode === 'sliding') return apply(step, { mode: 'sliding', length_s: epochLen, overlap: epochOverlap });
      if (epochMode === 'event_locked') return apply(step, { mode: 'event_locked', labels: epochLabels, tmin, tmax });
      return apply(step, { mode: 'start_end', start_label: startLabel, end_label: endLabel });
    }
    if (step === 'baseline_correction') return apply(step, { start: baselineStart, end: baselineEnd });
    if (step === 'resampling') {
      if (targetSfreq === '') return;
      return apply(step, { target_sfreq: targetSfreq });
    }
    if (step === 'normalise') return apply(step, { method: normMethod });
  }

  if (!sessionId || !metadata) return <div className="empty-state">No session — load data first.</div>;

  return (
    <div className="split-layout">
      <div>
        <h2 style={{ marginTop: 0 }}>Pipeline steps</h2>
        {PIPELINE_STEPS.map(renderStep)}
      </div>
      <StagePlotPanel activeStep={open} extraTab={extraTab} />
    </div>
  );
}