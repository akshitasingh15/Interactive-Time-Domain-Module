import { useEffect, useState } from 'react';
import type { Data } from 'plotly.js';
import { api, ApiClientError } from '../api';
import { useDebouncedValue } from '../hooks/useDebouncedValue';
import { PlotChart } from './PlotChart';

export interface BandpassParams {
  high_pass: string;
  low_pass: string;
  filter_type: string;
  order: number;
  rp: number;
  rs: number;
  fir_window: string;
}

interface Props {
  sessionId: string;
  params: BandpassParams;
  compareAll?: boolean;
}

const FILTER_TYPES = ['butterworth', 'cheby1', 'cheby2', 'fir'] as const;
const TYPE_LABELS: Record<string, string> = {
  butterworth: 'Butterworth',
  cheby1: 'Chebyshev I',
  cheby2: 'Chebyshev II',
  fir: 'FIR',
};

export function FilterResponseTab({ sessionId, params, compareAll }: Props) {
  const debounced = useDebouncedValue(params, 400);
  const [traces, setTraces] = useState<Data[]>([]);
  const [warning, setWarning] = useState<string | null>(null);
  const [err, setErr] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [note, setNote] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true);
      setErr(null);
      try {
        const types = compareAll ? [...FILTER_TYPES] : [debounced.filter_type];
        const results = await Promise.all(
          types.map((type) =>
            api.filterResponse(sessionId, {
              type,
              high: debounced.high_pass || undefined,
              low: debounced.low_pass || undefined,
              order: debounced.order,
              rp: debounced.rp,
              rs: debounced.rs,
              window: debounced.fir_window,
            }),
          ),
        );
        if (cancelled) return;
        setTraces(
          results.map((r, i) => ({
            x: r.freqs,
            y: r.magnitude_db,
            name: TYPE_LABELS[types[i]] ?? types[i],
            type: 'scatter' as const,
          })),
        );
        const w = results.find((r) => r.stability_warning)?.stability_warning;
        setWarning(w ?? null);
        setNote(results[0]?.response_note ?? null);
      } catch (e) {
        if (!cancelled) setErr(e instanceof ApiClientError ? e.message : 'Filter response failed');
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [sessionId, debounced, compareAll]);

  return (
    <div>
      {note ? <p className="field-hint">{note}</p> : null}
      {err ? <div className="banner-error">{err}</div> : null}
      {warning ? <div className="banner-warn">{warning}</div> : null}
      {loading ? <p className="loading-state">Updating filter preview…</p> : null}
      {!loading && traces.length ? (
        <PlotChart
          data={traces}
          layout={{
            xaxis: { title: { text: 'Frequency (Hz)' } },
            yaxis: { title: { text: 'Effective magnitude (dB)' }, range: [-100, 5] },
            title: { text: 'Filter response (preview)' },
            legend: { orientation: 'h', y: -0.2, yanchor: 'top' },
            margin: { b: 72 },
          }}
        />
      ) : null}
      {!loading && !traces.length ? <p className="field-hint">Adjust cutoffs to preview response.</p> : null}
    </div>
  );
}