export function formatDateTime(value?: string | null): string {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleString(undefined, {
    year: 'numeric',
    month: 'short',
    day: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatTime(value?: string | null): string {
  if (!value) return '—';
  const d = new Date(value);
  if (Number.isNaN(d.getTime())) return '—';
  return d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit', second: '2-digit' });
}

export function formatBytes(bytes?: number | null): string {
  if (bytes == null) return '—';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(2)} MB`;
}

export function formatMs(ms?: number | null): string {
  if (ms == null) return '—';
  if (ms < 1000) return `${Math.round(ms)} ms`;
  return `${(ms / 1000).toFixed(2)} s`;
}

export function formatSeconds(seconds?: number | null, digits = 2): string {
  if (seconds == null || Number.isNaN(Number(seconds))) return '—';
  return `${Number(seconds).toFixed(digits)} s`;
}

export function formatClock(seconds?: number | null): string {
  if (seconds == null || Number.isNaN(Number(seconds))) return '—';
  const total = Math.max(0, Number(seconds));
  const m = Math.floor(total / 60);
  const s = total - m * 60;
  return `${String(m).padStart(2, '0')}:${s.toFixed(1).padStart(4, '0')}`;
}

export function formatScore(score?: number | null): string {
  if (score == null || Number.isNaN(Number(score))) return '—';
  return Number(score).toFixed(4);
}

export function formatPercent(value?: number | null, digits = 1): string {
  if (value == null || Number.isNaN(Number(value))) return '—';
  return `${(Number(value) * 100).toFixed(digits)}%`;
}

export function prettyLabel(value?: string | null): string {
  if (!value) return '—';
  return value
    .replace(/^PRETRAINED_/, '')
    .split('_')
    .map((part) => (part.length <= 3 ? part.toUpperCase() : part.charAt(0) + part.slice(1).toLowerCase()))
    .join(' ');
}
