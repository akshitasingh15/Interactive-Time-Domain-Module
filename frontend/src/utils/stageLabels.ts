import { PIPELINE_STEPS, RAW_STAGE } from '../types';

export const STAGE_LABELS: Record<string, string> = {
  [RAW_STAGE]: 'Raw',
  channel_selection: 'After channels',
  detrend: 'After detrend',
  notch: 'After notch',
  bandpass: 'After band-pass',
  rereference: 'After re-reference',
  artifact_removal: 'After artifacts',
  epoching: 'After epoching',
  baseline_correction: 'After baseline',
  resampling: 'After resample',
  normalise: 'After normalise',
};

export function stageDisplayName(stage: string): string {
  return STAGE_LABELS[stage] ?? stage;
}

export function upstreamStageId(stage: string): string {
  if (stage === RAW_STAGE) return RAW_STAGE;
  const i = PIPELINE_STEPS.indexOf(stage as (typeof PIPELINE_STEPS)[number]);
  if (i <= 0) return RAW_STAGE;
  return PIPELINE_STEPS[i - 1];
}