import type {
  ApiError,
  ApplyStepResponse,
  EventsResponse,
  FeaturesResponse,
  FilterResponse,
  IcaComponentsResponse,
  JobStatus,
  PreloadedDataset,
  PsdResponse,
  SessionMetadata,
  SignalResponse,
  StepInfo,
} from './types';
import { RAW_STAGE } from './types';

const BASE = '/api';

export class ApiClientError extends Error {
  code: string;
  field?: string | null;

  constructor(body: ApiError['error']) {
    super(body.message);
    this.code = body.code;
    this.field = body.field;
  }
}

async function parseJson<T>(promise: Promise<Response>): Promise<T> {
  const res = await promise;
  const text = await res.text();
  const data = text ? (JSON.parse(text) as T | ApiError) : ({} as T);
  if (!res.ok) {
    const err = data as ApiError;
    if (err?.error?.message) {
      throw new ApiClientError(err.error);
    }
    throw new Error(res.statusText || 'Request failed');
  }
  return data as T;
}

export const api = {
  listDatasets: () => parseJson<{ datasets: PreloadedDataset[] }>(fetch(`${BASE}/datasets`)),

  uploadSession: async (file: File, onProgress?: (p: number) => void) => {
    const form = new FormData();
    form.append('file', file);
    const xhr = new XMLHttpRequest();
    return new Promise<{
      session_id: string;
      metadata: SessionMetadata;
      bad_channels?: string[];
      csv_form_required?: boolean;
    }>((resolve, reject) => {
      xhr.upload.onprogress = (e) => {
        if (e.lengthComputable && onProgress) onProgress(e.loaded / e.total);
      };
      xhr.onload = () => {
        try {
          const data = JSON.parse(xhr.responseText) as
            | { session_id: string; metadata: SessionMetadata; bad_channels?: string[]; csv_form_required?: boolean }
            | ApiError;
          if (xhr.status >= 400) {
            const err = data as ApiError;
            reject(new ApiClientError(err.error));
            return;
          }
          resolve(data as { session_id: string; metadata: SessionMetadata; bad_channels?: string[]; csv_form_required?: boolean });
        } catch (e) {
          reject(e);
        }
      };
      xhr.onerror = () => reject(new Error('Upload failed'));
      xhr.open('POST', `${BASE}/sessions`);
      xhr.send(form);
    });
  },

  createPreloaded: (dataset_id: string) =>
    parseJson<{ session_id: string; metadata: SessionMetadata }>(fetch(`${BASE}/sessions/preloaded`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ dataset_id }),
    })),

  submitCsvMetadata: (sessionId: string, body: Record<string, unknown>) =>
    parseJson<{ metadata: SessionMetadata }>(
      fetch(`${BASE}/sessions/${sessionId}/csv-metadata`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    ),

  sessionInfo: (sessionId: string) =>
    parseJson<SessionMetadata>(fetch(`${BASE}/sessions/${sessionId}/info`)),

  sessionEvents: (sessionId: string) =>
    parseJson<EventsResponse>(fetch(`${BASE}/sessions/${sessionId}/events`)),

  signal: (sessionId: string, q: Record<string, string | number | boolean | undefined>) => {
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(q)) {
      if (v !== undefined && v !== '') params.set(k, String(v));
    }
    return parseJson<SignalResponse>(fetch(`${BASE}/sessions/${sessionId}/signal?${params}`));
  },

  psd: (sessionId: string, stage = RAW_STAGE, channels = '') => {
    const params = new URLSearchParams({ stage, channels });
    return parseJson<PsdResponse>(fetch(`${BASE}/sessions/${sessionId}/psd?${params}`));
  },

  filterResponse: (sessionId: string, q: Record<string, string | number | undefined>) => {
    const params = new URLSearchParams();
    for (const [k, v] of Object.entries(q)) {
      if (v !== undefined && v !== '') params.set(k, String(v));
    }
    return parseJson<FilterResponse>(fetch(`${BASE}/sessions/${sessionId}/filter-response?${params}`));
  },

  steps: (sessionId: string) => parseJson<{ steps: StepInfo[] }>(fetch(`${BASE}/sessions/${sessionId}/steps`)),

  applyStep: (sessionId: string, step: string, body: Record<string, unknown>) =>
    parseJson<ApplyStepResponse>(
      fetch(`${BASE}/sessions/${sessionId}/steps/${step}`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    ),

  resetPipeline: (sessionId: string) =>
    parseJson<{ status: string }>(
      fetch(`${BASE}/sessions/${sessionId}/reset`, { method: 'POST' }),
    ),

  icaFit: (sessionId: string, body: Record<string, unknown>) =>
    parseJson<{ job_id: string; warnings: string[] }>(
      fetch(`${BASE}/sessions/${sessionId}/ica/fit`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    ),

  icaComponents: (sessionId: string) =>
    parseJson<IcaComponentsResponse>(fetch(`${BASE}/sessions/${sessionId}/ica/components`)),

  icaApply: (sessionId: string, exclude: number[]) =>
    parseJson<{ status: string; excluded: number[] }>(
      fetch(`${BASE}/sessions/${sessionId}/ica/apply`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ exclude }),
      }),
    ),

  jobStatus: (jobId: string) => parseJson<JobStatus>(fetch(`${BASE}/jobs/${jobId}`)),

  computeFeatures: (sessionId: string, body: Record<string, unknown>) =>
    parseJson<FeaturesResponse>(
      fetch(`${BASE}/sessions/${sessionId}/features`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body),
      }),
    ),

  deleteSession: (sessionId: string) =>
    parseJson<{ deleted: boolean }>(fetch(`${BASE}/sessions/${sessionId}`, { method: 'DELETE' })),

  exportFeaturesUrl: (sessionId: string, format: 'long' | 'wide') =>
    `${BASE}/sessions/${sessionId}/features/export?format=${format}`,

  exportStageUrl: (sessionId: string, stage: string, format: string) =>
    `${BASE}/sessions/${sessionId}/export/${stage}?format=${format}`,

  exportLogUrl: (sessionId: string) => `${BASE}/sessions/${sessionId}/log?download=true`,
};