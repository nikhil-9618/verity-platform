import { describe, expect, it } from 'vitest';
import { resolveMediaUrl } from './mediaUrl';

const API_ORIGIN = 'https://api.example.test';
const API_BASE = `${API_ORIGIN}/api/v1`;

describe('resolveMediaUrl', () => {
  it('keeps a relative backend path on the same origin for a proxy deployment', () => {
    expect(resolveMediaUrl('/api/v1/media/1/content?token=abc', '/api/v1')).toBe(
      '/api/v1/media/1/content?token=abc',
    );
  });

  it('joins a relative backend path to the API origin', () => {
    expect(resolveMediaUrl('/api/v1/media/1/content?token=abc', API_BASE)).toBe(
      `${API_ORIGIN}/api/v1/media/1/content?token=abc`,
    );
  });

  it('does not duplicate the API prefix', () => {
    expect(resolveMediaUrl('/api/v1/media/7/content?token=x', API_BASE)).toBe(
      `${API_ORIGIN}/api/v1/media/7/content?token=x`,
    );
    expect(resolveMediaUrl('media/7/content?token=x', `${API_BASE}/`)).toBe(
      `${API_ORIGIN}/api/v1/media/7/content?token=x`,
    );
  });

  it('preserves signed tokens and every query parameter exactly', () => {
    const signed = '/api/v1/evidence/3/content?token=eyJhbGciOi.eyJ0eXAi.sig_-1&download=1';
    const resolved = resolveMediaUrl(signed, API_BASE);
    expect(resolved).toBe(`${API_ORIGIN}${signed}`);
    expect(resolved?.endsWith('?token=eyJhbGciOi.eyJ0eXAi.sig_-1&download=1')).toBe(true);
  });

  it('keeps an absolute media URL unchanged', () => {
    const absolute = 'https://cdn.example.test/files/clip.wav?token=abc&v=2';
    expect(resolveMediaUrl(absolute, API_BASE)).toBe(absolute);
    expect(resolveMediaUrl(absolute, '/api/v1')).toBe(absolute);
  });

  it('resolves a different backend resource path to the same backend host', () => {
    const url = resolveMediaUrl('/api/v1/evidence/42/content?token=zzz', API_BASE);
    expect(new URL(url as string).host).toBe('api.example.test');
    expect(url).toBe(`${API_ORIGIN}/api/v1/evidence/42/content?token=zzz`);
  });

  it('returns null for missing or unusable values', () => {
    expect(resolveMediaUrl(undefined, API_BASE)).toBeNull();
    expect(resolveMediaUrl(null, API_BASE)).toBeNull();
    expect(resolveMediaUrl('', API_BASE)).toBeNull();
    expect(resolveMediaUrl('   ', API_BASE)).toBeNull();
    expect(resolveMediaUrl('javascript:alert(1)', API_BASE)).toBeNull();
    expect(resolveMediaUrl('file:///etc/passwd', API_BASE)).toBeNull();
    expect(resolveMediaUrl('//evil.example.test/api/v1/media/1/content', API_BASE)).toBeNull();
    expect(resolveMediaUrl('/api/v1\\media', API_BASE)).toBeNull();
  });

  it('returns null when an absolute-looking URL cannot be parsed', () => {
    expect(resolveMediaUrl('http://[bad/api', API_BASE)).toBeNull();
    expect(resolveMediaUrl('/api/v1/media/1/content', 'http://[bad')).toBeNull();
  });

  it('keeps a same-origin path when the API base is relative', () => {
    expect(resolveMediaUrl('/api/v1/media/1/content?token=abc', 'not a url')).toBe('/api/v1/media/1/content?token=abc');
  });

  it('always points media requests at the backend host, never the page host', () => {
    const url = resolveMediaUrl('/api/v1/media/1/content?token=abc', API_BASE) as string;
    expect(url.startsWith(API_ORIGIN)).toBe(true);
  });
});
