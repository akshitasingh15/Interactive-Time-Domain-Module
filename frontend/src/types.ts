export type PipelineStep =
  | 'channel_selection'
  | 'detrend'
  | 'notch'
  | 'bandpass'
  | 'rereference'
  | 'artifact_removal'
  | 'epoching'
  | 'baseline_correction'
  | 'resampling'
  | 'normalise';

export type StepStatus = 'not_run' | 'done' | 'stale' | 'skipped';

export interface ApiError {
  error: { code: string; message: string; field?: string | null };
}

export interface PreloadedDataset {
  id: string;
  name: string;
  short?: string;
  description: string;
  paradigm: string;
  subject?: number;
  run?: number;
  channel_count: number;
  sampling_rate_hz: number;
  duration_s?: number;
  duration_s_approx: number;
  line_freq?: number;
  contains?: string[];
  synthetic?: boolean;
}

export interface SessionMetadata {
  filename: string;
  format: string;
  sfreq: number;
  n_channels: number;
  duration_s: number;
  n_samples: number;
  channel_names: string[];
  channel_types: string[];
  units: string;
  non_eeg_channels?: string[];
  has_events?: boolean;
  bad_channels?: string[];
  csv_form_required?: boolean;
}

export interface StageSnapshot {
  name: string;
  parameters: Record<string, unknown>;
  sfreq: number;
  n_channels: number;
  epoch_count: number;
  created_at: string;
  extra?: Record<string, unknown>;
}

export interface StepInfo {
  step: PipelineStep;
  status: StepStatus;
  snapshot: StageSnapshot | null;
}

export interface SignalResponse {
  stage: string;
  channels: string[];
  times_s: number[];
  data_uv: number[][];
  decimation: string;
  sfreq: number;
  epoch_index?: number | null;
  epoch_meta?: {
    epoched?: boolean;
    equal_length?: boolean;
    epoch_count?: number;
    epochs?: { index: number; label: string }[];
    averaged?: boolean;
    epoch_label?: string;
  };
}

export interface PsdResponse {
  stage: string;
  channels: string[];
  freqs: number[];
  psd_uv2_hz: number[][];
}

export interface FilterResponse {
  freqs: number[];
  magnitude_db: number[];
  stable: boolean;
  stability_warning?: string;
  response_note?: string;
}

export interface EventsResponse {
  events: { time_s: number; label: string; sample?: number }[];
  summary?: { label: string; count: number; first_occurrence_s?: number }[];
  count: number;
  message?: string | null;
}

export interface JobStatus {
  job_id: string;
  status: string;
  progress: number;
  message: string;
  error?: string | null;
  result?: unknown;
}

export interface IcaTopographyGrid {
  component_index: number;
  z: (number | null)[][];
  x: number[];
  y: number[];
  vlim: number;
}

export interface IcaTopography {
  positions: { x: number; y: number }[];
  weights: number[][];
  grids?: IcaTopographyGrid[];
  grid_size?: number;
  note?: string;
}

export interface IcaComponentsResponse {
  components: {
    index: number;
    time_course: number[];
    times_s: number[];
    freqs: number[];
    psd: number[];
  }[];
  topography: IcaTopography | null;
  topography_available: boolean;
  iclabel_available: boolean;
  iclabel_class_names: string[] | null;
  iclabel_probabilities: number[][] | null;
  pre_exclude: number[];
  n_components: number;
}

export interface FeatureRow {
  epoch_id: number | null;
  label: string | null;
  epoch_start_s: number | null;
  epoch_duration_s: number | null;
  n_samples: number;
  channel: string;
  nan_flags?: Record<string, boolean>;
  [key: string]: unknown;
}

export interface FeaturesResponse {
  rows: FeatureRow[];
  features: string[];
  aggregates: Record<string, unknown>;
  warnings: string[];
  n_rows: number;
}

export interface ApplyStepResponse {
  step: string;
  status: string;
  snapshot: StageSnapshot;
  warning?: string | null;
}

export const PIPELINE_STEPS: PipelineStep[] = [
  'channel_selection',
  'detrend',
  'notch',
  'bandpass',
  'rereference',
  'artifact_removal',
  'epoching',
  'baseline_correction',
  'resampling',
  'normalise',
];

export const RAW_STAGE = 'raw';