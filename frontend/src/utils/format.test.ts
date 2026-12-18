import { describe, expect, it } from 'vitest';
import {
  formatBytes,
  formatClock,
  formatDateTime,
  formatMs,
  formatPercent,
  formatScore,
  formatSeconds,
  formatTime,
  prettyLabel,
} from './format';

describe('format helpers', () => {
  it('formats sizes and durations', () => {
    expect(formatBytes(null)).toBe('—');
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(2048)).toBe('2.0 KB');
    expect(formatBytes(5 * 1024 * 1024)).toBe('5.00 MB');
    expect(formatMs(250)).toBe('250 ms');
    expect(formatMs(1500)).toBe('1.50 s');
    expect(formatMs(null)).toBe('—');
    expect(formatSeconds(1.234)).toBe('1.23 s');
    expect(formatSeconds(undefined)).toBe('—');
    expect(formatClock(75.25)).toBe('01:15.3');
    expect(formatClock(0)).toBe('00:00.0');
  });

  it('formats scores and percentages without inventing values', () => {
    expect(formatScore(0.912345)).toBe('0.9123');
    expect(formatScore(0)).toBe('0.0000');
    expect(formatScore(null)).toBe('—');
    expect(formatScore(Number.NaN)).toBe('—');
    expect(formatPercent(0.8734)).toBe('87.3%');
    expect(formatPercent(0.8734, 2)).toBe('87.34%');
    expect(formatPercent(undefined)).toBe('—');
  });

  it('formats dates and returns a dash for missing or invalid input', () => {
    expect(formatDateTime(null)).toBe('—');
    expect(formatDateTime('not-a-date')).toBe('—');
    expect(formatDateTime('2026-12-17T10:00:00Z')).not.toBe('—');
    expect(formatTime('not-a-date')).toBe('—');
    expect(formatTime('2026-12-17T10:00:00Z')).not.toBe('—');
  });

  it('produces readable labels for model status and classification values', () => {
    expect(prettyLabel('PRETRAINED_ASVSPOOF2019_LA_LOCAL_CALIBRATION')).toBe('Asvspoof2019 LA Local Calibration');
    expect(prettyLabel('DEVELOPMENT_CALIBRATION_ONLY')).toBe('Development Calibration Only');
    expect(prettyLabel('NOT_AVAILABLE')).toBe('NOT Available');
    expect(prettyLabel(null)).toBe('—');
  });
});
