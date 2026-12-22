import { API_BASE } from './api';

/**
 * Turn a backend-issued resource path into a URL the browser can fetch.
 *
 * The API returns private links as paths such as
 * `/api/v1/media/1/content?token=...`. On a deployment where the frontend and
 * the API use different hosts, a bare path asks the frontend host for the
 * file. The static host answers with the app HTML, so audio, video and
 * evidence images never load.
 *
 * Rules:
 * - Absolute http(s) links pass through unchanged.
 * - Signed query strings are kept exactly as the backend built them.
 * - A path that already contains the API prefix is joined to the API origin
 *   once, never twice.
 * - Unsafe or unusable values return null.
 */
export function resolveMediaUrl(path: string | null | undefined, apiBase: string = API_BASE): string | null {
  if (typeof path !== 'string') return null;
  const raw = path.trim();
  if (!raw) return null;
  // Inline and object URLs are already usable in the browser.
  if (/^(data|blob):/i.test(raw)) return raw;
  if (/^https?:\/\//i.test(raw)) {
    try {
      return new URL(raw).toString();
    } catch {
      return null;
    }
  }
  // Protocol-relative links would follow the frontend scheme; reject them.
  if (raw.startsWith('//') || raw.includes('\\')) return null;
  if (/^[a-z][a-z0-9+.-]*:/i.test(raw)) return null; // javascript:, file: and similar

  const base = (apiBase || '').trim();
  if (!/^https?:\/\//i.test(base)) {
    // Same-origin deployment: the frontend or proxy forwards /api to the API.
    if (raw.startsWith('/')) return raw;
    const prefix = base.replace(/\/+$/, '');
    return prefix ? `${prefix}/${raw}` : `/${raw}`;
  }

  let origin: string;
  let basePath: string;
  try {
    const parsed = new URL(base);
    origin = parsed.origin;
    basePath = parsed.pathname.replace(/\/+$/, '');
  } catch {
    return null;
  }

  if (!raw.startsWith('/')) return `${origin}${basePath}/${raw}`;
  if (basePath && (raw === basePath || raw.startsWith(`${basePath}/`))) return `${origin}${raw}`;
  return `${origin}${basePath}${raw}`;
}
