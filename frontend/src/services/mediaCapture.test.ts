import { describe, expect, it } from 'vitest';
import { describeMediaError, downsampleTo16k, formatStreamTime, pcm16ToBase64 } from './mediaCapture';

describe('realtime media capture helpers', () => {
  it('downsamples from 48 kHz to 16 kHz by averaging input windows', () => {
    const input = new Float32Array(48000).fill(0.25);
    const output = downsampleTo16k(input, 48000);
    expect(output.length).toBe(16000);
    expect(output[0]).toBeCloseTo(0.25, 6);
    expect(output[output.length - 1]).toBeCloseTo(0.25, 6);
  });

  it('averages a varying waveform correctly for a 2x ratio', () => {
    const input = Float32Array.from([0, 1, 1, 0, 0.5, 0.5]);
    const output = downsampleTo16k(input, 32000);
    expect(Array.from(output)).toEqual([0.5, 0.5, 0.5]);
  });

  it('returns the same buffer for 16 kHz input and handles empty input', () => {
    const input = new Float32Array([0.1, 0.2, 0.3]);
    expect(downsampleTo16k(input, 16000)).toBe(input);
    const empty = new Float32Array(0);
    expect(downsampleTo16k(empty, 48000)).toBe(empty);
  });

  it('encodes signed 16-bit little-endian PCM as base64', () => {
    const encoded = pcm16ToBase64(Float32Array.from([-1, 0, 1]));
    const binary = atob(encoded);
    expect(binary.length).toBe(6);
    const bytes = Uint8Array.from(binary, (c) => c.charCodeAt(0));
    const view = new DataView(bytes.buffer);
    expect(view.getInt16(0, true)).toBe(-32768);
    expect(view.getInt16(2, true)).toBe(0);
    expect(view.getInt16(4, true)).toBe(32767);
    // Clamps values beyond [-1, 1] instead of wrapping.
    const clamped = atob(pcm16ToBase64(Float32Array.from([2.5, -3])));
    const clampedView = new DataView(Uint8Array.from(clamped, (c) => c.charCodeAt(0)).buffer);
    expect(clampedView.getInt16(0, true)).toBe(32767);
    expect(clampedView.getInt16(2, true)).toBe(-32768);
  });

  it('explains microphone and camera permission errors', () => {
    expect(describeMediaError({ name: 'NotAllowedError' }, 'audio')).toContain('Microphone permission was denied');
    expect(describeMediaError({ name: 'NotAllowedError' }, 'video')).toContain('Camera permission was denied');
    expect(describeMediaError({ name: 'NotFoundError' }, 'audio')).toContain('No microphone');
    expect(describeMediaError({ name: 'NotFoundError' }, 'video')).toContain('No camera');
    expect(describeMediaError({ name: 'NotReadableError' }, 'audio')).toContain('in use');
    expect(describeMediaError(new Error('custom failure'), 'video')).toBe('custom failure');
    expect(describeMediaError(null, 'audio')).toBe('Could not start microphone capture.');
  });

  it('formats stream elapsed time as mm:ss.s', () => {
    expect(formatStreamTime(0)).toBe('00:00.0');
    expect(formatStreamTime(61500)).toBe('01:01.5');
    expect(formatStreamTime(null)).toBe('—');
  });
});
