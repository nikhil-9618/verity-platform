import type { SuspiciousWindow } from '../types';

export type { SuspiciousWindow };

/**
 * Read suspicious audio windows from an untrusted API payload.
 *
 * The audio pipeline returns objects with `start_seconds` and `end_seconds`.
 * Older response shapes used plain numbers. Both are accepted, and every
 * value is checked before it reaches the page.
 */
function toSeconds(value: unknown): number | null {
  if (typeof value === 'number') return Number.isFinite(value) ? value : null;
  if (typeof value === 'string' && value.trim() !== '') {
    const parsed = Number(value);
    return Number.isFinite(parsed) ? parsed : null;
  }
  return null;
}

export function parseSuspiciousWindows(raw: unknown): SuspiciousWindow[] {
  if (!Array.isArray(raw)) return [];
  const windows: SuspiciousWindow[] = [];
  for (const entry of raw) {
    const candidate = entry as { start_seconds?: unknown; end_seconds?: unknown } | null;
    if (candidate === null || typeof candidate !== 'object') continue;
    const start = toSeconds(candidate.start_seconds);
    const end = toSeconds(candidate.end_seconds);
    if (start === null || end === null) continue;
    if (start < 0 || end <= start) continue;
    windows.push({ start_seconds: start, end_seconds: end });
  }
  return windows;
}

export function formatSuspiciousWindow(window: SuspiciousWindow): string {
  return `${window.start_seconds.toFixed(2)} s – ${window.end_seconds.toFixed(2)} s`;
}
