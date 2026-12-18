export function downsampleTo16k(input: Float32Array, inputRate: number): Float32Array {
  if (!input.length) return input;
  if (Math.abs(inputRate - 16000) < 1) return input;
  const ratio = inputRate / 16000;
  const length = Math.max(1, Math.floor(input.length / ratio));
  const output = new Float32Array(length);
  let offset = 0;
  let position = 0;
  while (offset < length) {
    const next = Math.min(input.length, Math.floor((offset + 1) * ratio));
    let sum = 0;
    let count = 0;
    for (let i = position; i < next; i += 1) {
      sum += input[i];
      count += 1;
    }
    output[offset] = count > 0 ? sum / count : 0;
    offset += 1;
    position = next;
  }
  return output;
}

export function pcm16ToBase64(samples: Float32Array): string {
  const buffer = new ArrayBuffer(samples.length * 2);
  const view = new DataView(buffer);
  for (let i = 0; i < samples.length; i += 1) {
    const clamped = Math.max(-1, Math.min(1, samples[i]));
    view.setInt16(i * 2, clamped < 0 ? clamped * 0x8000 : clamped * 0x7fff, true);
  }
  const bytes = new Uint8Array(buffer);
  let binary = '';
  const chunk = 0x8000;
  for (let i = 0; i < bytes.length; i += chunk) {
    binary += String.fromCharCode(...Array.from(bytes.subarray(i, i + chunk)));
  }
  return btoa(binary);
}

export function describeMediaError(error: unknown, mode: 'audio' | 'video'): string {
  const name = (error as { name?: string } | null)?.name;
  if (name === 'NotAllowedError' || name === 'SecurityError') {
    return mode === 'audio'
      ? 'Microphone permission was denied. Allow microphone access in your browser and try again.'
      : 'Camera permission was denied. Allow camera access in your browser and try again.';
  }
  if (name === 'NotFoundError' || name === 'DevicesNotFoundError') {
    return mode === 'audio' ? 'No microphone was found on this device.' : 'No camera was found on this device.';
  }
  if (name === 'NotReadableError') {
    return mode === 'audio' ? 'The microphone is in use by another application.' : 'The camera is in use by another application.';
  }
  if (error instanceof Error && error.message) return error.message;
  return mode === 'audio' ? 'Could not start microphone capture.' : 'Could not start camera capture.';
}

export function formatStreamTime(ms?: number | null): string {
  if (ms == null || Number.isNaN(Number(ms))) return '—';
  const total = Math.max(0, Number(ms) / 1000);
  const m = Math.floor(total / 60);
  const s = total - m * 60;
  return `${String(m).padStart(2, '0')}:${s.toFixed(1).padStart(4, '0')}`;
}
