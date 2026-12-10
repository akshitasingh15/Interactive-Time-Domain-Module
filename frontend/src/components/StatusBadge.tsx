import type { StepStatus } from '../types';

const LABELS: Record<StepStatus, string> = {
  not_run: 'Not run',
  done: 'Done',
  stale: 'Stale',
  skipped: 'Skipped',
};

export function StatusBadge({ status }: { status: StepStatus }) {
  return <span className={`badge badge-${status}`}>{LABELS[status]}</span>;
}