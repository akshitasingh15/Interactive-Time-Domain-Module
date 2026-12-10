import type { ReactNode } from 'react';

export function Tooltip({ title, children }: { title: string; children: ReactNode }) {
  return (
    <span className="tooltip-wrap" title={title}>
      {children}
      <span className="info-dot" aria-label={title}>
        ?
      </span>
    </span>
  );
}