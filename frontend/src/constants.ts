export const FEATURE_CATALOG: { id: string; label: string; group: string }[] = [
  { id: 'mean', label: 'Mean', group: 'Basic' },
  { id: 'std', label: 'Standard deviation', group: 'Basic' },
  { id: 'skewness', label: 'Skewness', group: 'Shape' },
  { id: 'kurtosis', label: 'Kurtosis (excess)', group: 'Shape' },
  { id: 'zero_crossings', label: 'Zero crossings', group: 'Dynamics' },
  { id: 'hjorth_activity', label: 'Hjorth activity', group: 'Hjorth' },
  { id: 'hjorth_mobility', label: 'Hjorth mobility', group: 'Hjorth' },
  { id: 'hjorth_complexity', label: 'Hjorth complexity', group: 'Hjorth' },
  { id: 'fractal_dimension', label: 'Fractal dimension', group: 'Dynamics' },
  { id: 'rms', label: 'RMS', group: 'Basic' },
  { id: 'peak_to_peak', label: 'Peak-to-peak', group: 'Basic' },
  { id: 'auc', label: 'Area under curve', group: 'Basic' },
  { id: 'line_length', label: 'Line length', group: 'Dynamics' },
];

export const ICA_CLASS_LABELS = [
  'Brain',
  'Muscle',
  'Eye',
  'Heart',
  'Line noise',
  'Channel noise',
  'Other',
];