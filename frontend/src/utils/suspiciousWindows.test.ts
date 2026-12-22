import { describe, expect, it } from 'vitest';
import { formatSuspiciousWindow, parseSuspiciousWindows } from './suspiciousWindows';

describe('parseSuspiciousWindows', () => {
  it('reads backend window objects', () => {
    expect(parseSuspiciousWindows([{ start_seconds: 4.25, end_seconds: 8.75, score: 0.71 }])).toEqual([
      { start_seconds: 4.25, end_seconds: 8.75 },
    ]);
  });

  it('keeps each valid window in order', () => {
    const windows = parseSuspiciousWindows([
      { start_seconds: 0, end_seconds: 2 },
      { start_seconds: 6.5, end_seconds: 8.5, score: 0.9 },
    ]);
    expect(windows).toHaveLength(2);
    expect(windows.map(formatSuspiciousWindow)).toEqual(['0.00 s – 2.00 s', '6.50 s – 8.50 s']);
  });

  it('returns an empty list for missing, null or non-array data', () => {
    expect(parseSuspiciousWindows(undefined)).toEqual([]);
    expect(parseSuspiciousWindows(null)).toEqual([]);
    expect(parseSuspiciousWindows({})).toEqual([]);
    expect(parseSuspiciousWindows([])).toEqual([]);
  });

  it('drops entries with missing, non-numeric or non-finite values', () => {
    expect(parseSuspiciousWindows([{ end_seconds: 2 }])).toEqual([]);
    expect(parseSuspiciousWindows([{ start_seconds: null, end_seconds: 2 }])).toEqual([]);
    expect(parseSuspiciousWindows([{ start_seconds: 'abc', end_seconds: 2 }])).toEqual([]);
    expect(parseSuspiciousWindows([{ start_seconds: Number.NaN, end_seconds: 2 }])).toEqual([]);
    expect(parseSuspiciousWindows([{ start_seconds: 0, end_seconds: Number.POSITIVE_INFINITY }])).toEqual([]);
    expect(parseSuspiciousWindows([null, 4, 'window'])).toEqual([]);
  });

  it('rejects negative timestamps and reversed windows', () => {
    expect(parseSuspiciousWindows([{ start_seconds: -1, end_seconds: 2 }])).toEqual([]);
    expect(parseSuspiciousWindows([{ start_seconds: 5, end_seconds: 2 }])).toEqual([]);
    expect(parseSuspiciousWindows([{ start_seconds: 2, end_seconds: 2 }])).toEqual([]);
  });

  it('formats timestamps to two decimal places', () => {
    expect(formatSuspiciousWindow({ start_seconds: 1.23456, end_seconds: 3.5 })).toBe('1.23 s – 3.50 s');
  });
});
