import { useMemo, useState } from 'react';

interface Props {
  channels: string[];
  selected: string[];
  onChange: (ch: string[]) => void;
  badChannels?: string[];
}

export function ChannelMultiSelect({ channels, selected, onChange, badChannels = [] }: Props) {
  const [filter, setFilter] = useState('');
  const filtered = useMemo(() => {
    const q = filter.trim().toLowerCase();
    return q ? channels.filter((c) => c.toLowerCase().includes(q)) : channels;
  }, [channels, filter]);

  const toggle = (ch: string) => {
    if (selected.includes(ch)) onChange(selected.filter((c) => c !== ch));
    else onChange([...selected, ch]);
  };

  return (
    <div>
      <div style={{ display: 'flex', gap: '0.5rem', marginBottom: '0.5rem' }}>
        <input
          type="search"
          placeholder="Search channels…"
          value={filter}
          onChange={(e) => setFilter(e.target.value)}
          aria-label="Search channels"
        />
        <button type="button" className="btn" onClick={() => onChange([...channels])}>
          All
        </button>
        <button type="button" className="btn" onClick={() => onChange([])}>
          Clear
        </button>
      </div>
      <div className="channel-multi">
        {filtered.map((ch) => (
          <label key={ch}>
            <input type="checkbox" checked={selected.includes(ch)} onChange={() => toggle(ch)} />
            {ch}
            {badChannels.includes(ch) ? (
              <span className="badge badge-stale" style={{ marginLeft: 4 }}>
                flag
              </span>
            ) : null}
          </label>
        ))}
      </div>
    </div>
  );
}