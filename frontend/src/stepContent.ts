import type { PipelineStep } from './types';

export interface StepEducation {
  title: string;
  lead: string;
  problem: string;
  fix: string;
  result: string;
}

export const STEP_EDUCATION: Record<PipelineStep, StepEducation> = {
  channel_selection: {
    title: 'Channel selection',
    lead: 'Choose which electrodes to keep in the analysis.',
    problem: 'Recordings often include non-EEG channels (EOG, ECG) or bad electrodes.',
    fix: 'Exclude non-EEG types and any channels you do not need.',
    result: 'Only relevant EEG channels are passed to later steps.',
  },
  detrend: {
    title: 'Remove offset and drift',
    lead: 'Centre every channel on zero.',
    problem: 'Each electrode has its own offset and slow drift unrelated to brain activity.',
    fix: 'Subtract a linear trend or the mean from each channel.',
    result: 'Channels are centred around 0 µV with less slow wander.',
  },
  notch: {
    title: 'Notch filter',
    lead: 'Remove mains hum at the line frequency.',
    problem: 'Power wiring leaks a steady hum into the wires.',
    fix: 'A narrow notch removes 50/60 Hz (and optional harmonics).',
    result: 'The line spike disappears from the spectrum.',
  },
  bandpass: {
    title: 'Band-pass filter',
    lead: 'Keep the frequency band where brain rhythms live.',
    problem: 'Slow artifacts and fast muscle noise sit outside the band of interest.',
    fix: 'Band-pass filtering keeps your chosen low–high range.',
    result: 'A cleaner baseline with brain rhythms preserved.',
  },
  rereference: {
    title: 'Re-reference',
    lead: 'Choose what each channel is measured against.',
    problem: 'All channels share noise picked up at the reference electrode.',
    fix: 'Common average reference subtracts the mean across channels.',
    result: 'Shared noise cancels and local activity stands out.',
  },
  artifact_removal: {
    title: 'Artifact removal',
    lead: 'Find large non-brain events and remove or repair them.',
    problem: 'Blinks and muscle bursts are huge and cannot be filtered out.',
    fix: 'Threshold repair or ICA separates and removes artifact components.',
    result: 'Spikes and blinks are reduced in the cleaned trace.',
  },
  epoching: {
    title: 'Epoching',
    lead: 'Split the recording into segments for per-trial analysis.',
    problem: 'A single long trace hides time-varying effects.',
    fix: 'Cut sliding windows, event-locked epochs, or start–end segments.',
    result: 'Each epoch gets its own feature values later.',
  },
  baseline_correction: {
    title: 'Baseline correction',
    lead: 'Subtract pre-stimulus activity from each epoch.',
    problem: 'Slow drift makes epochs start at different levels.',
    fix: 'Subtract the mean voltage in a baseline window before time 0.',
    result: 'Epochs align at stimulus onset.',
  },
  resampling: {
    title: 'Resampling',
    lead: 'Change the sampling rate while avoiding aliasing.',
    problem: 'Different pipelines need different rates; downsampling needs anti-alias filtering.',
    fix: 'Resample to a target Hz at least 2.5× the low-pass cutoff.',
    result: 'Uniform sample rate for export or classifiers.',
  },
  normalise: {
    title: 'Normalise',
    lead: 'Put channels on a common scale (optional).',
    problem: 'Amplitude varies between people and electrodes.',
    fix: 'Z-score or min–max scaling per channel.',
    result: 'Comparable amplitudes — but amplitude features lose meaning.',
  },
};

export const STEP_LABELS: Record<PipelineStep, string> = {
  channel_selection: '1. Channels',
  detrend: '2. Detrend',
  notch: '3. Notch',
  bandpass: '4. Band-pass',
  rereference: '5. Re-reference',
  artifact_removal: '6. Artifacts',
  epoching: '7. Epoching',
  baseline_correction: '8. Baseline',
  resampling: '9. Resampling',
  normalise: '10. Normalise',
};