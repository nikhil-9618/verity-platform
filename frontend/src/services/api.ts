import type { AuthUser } from '../types';

export const API_BASE = (import.meta.env.VITE_API_BASE || '/api/v1').replace(/\/$/, '');

let accessToken: string | null = null;

export function setAccessToken(token: string | null): void {
  accessToken = token;
}

export function getAccessToken(): string | null {
  return accessToken;
}

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.message;
  if (error instanceof Error) return error.message;
  return 'An unexpected error occurred.';
}

function extractMessage(body: any, fallback: string): string {
  if (!body) return fallback;
  if (typeof body === 'string' && body.trim()) return body.slice(0, 400);
  const detail = body.detail ?? body.message;
  if (typeof detail === 'string') return detail;
  if (Array.isArray(detail)) {
    return detail
      .map((item: any) => {
        const loc = Array.isArray(item?.loc) ? item.loc.filter((v: any) => v !== 'body').join('.') : '';
        return loc ? `${loc}: ${item?.msg ?? 'invalid value'}` : item?.msg ?? 'invalid value';
      })
      .join(' · ');
  }
  return fallback || 'Request failed';
}

async function parseBody(response: Response): Promise<any> {
  if (response.status === 204) return undefined;
  const contentType = response.headers.get('content-type') || '';
  if (contentType.includes('application/json')) {
    try {
      return await response.json();
    } catch {
      return null;
    }
  }
  try {
    return await response.text();
  } catch {
    return null;
  }
}

/**
 * Local hint that this browser had a session. The refresh token itself is an
 * httpOnly cookie and cannot be read here. Without the hint, a first visit
 * would call /auth/refresh with no cookie and log an expected 401.
 */
export const SESSION_HINT_KEY = 'deepfake.session';

export function hasSessionHint(): boolean {
  try {
    return window.localStorage.getItem(SESSION_HINT_KEY) === '1';
  } catch {
    return false;
  }
}

export function setSessionHint(active: boolean): void {
  try {
    if (active) window.localStorage.setItem(SESSION_HINT_KEY, '1');
    else window.localStorage.removeItem(SESSION_HINT_KEY);
  } catch {
    // Private mode or a blocked storage API: the session still works in memory.
  }
}

let refreshPromise: Promise<AuthUser | null> | null = null;

export async function refreshSession(): Promise<AuthUser | null> {
  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        const response = await fetch(`${API_BASE}/auth/refresh`, {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          credentials: 'include',
          body: '{}',
        });
        if (response.status === 204) {
          // The server says there is no session cookie. This is not an error.
          setAccessToken(null);
          setSessionHint(false);
          return null;
        }
        if (!response.ok) {
          setAccessToken(null);
          if (response.status === 401 || response.status === 403) setSessionHint(false);
          return null;
        }
        const data = await response.json();
        setAccessToken(data.access_token ?? null);
        setSessionHint(Boolean(data.access_token));
        return (data.user as AuthUser) ?? null;
      } catch {
        // The server was unreachable; keep the hint so a later load can retry.
        setAccessToken(null);
        return null;
      } finally {
        refreshPromise = null;
      }
    })();
  }
  return refreshPromise;
}

interface RequestOptions {
  method?: string;
  body?: any;
  headers?: Record<string, string>;
  auth?: boolean;
}

async function request<T>(path: string, options: RequestOptions = {}, allowRetry = true): Promise<T> {
  const headers: Record<string, string> = { ...(options.headers || {}) };
  if (options.auth !== false && accessToken) headers.Authorization = `Bearer ${accessToken}`;
  let body: BodyInit | undefined;
  if (options.body instanceof FormData) {
    body = options.body;
  } else if (options.body !== undefined) {
    headers['Content-Type'] = 'application/json';
    body = JSON.stringify(options.body);
  }
  let response: Response;
  try {
    response = await fetch(`${API_BASE}${path}`, {
      method: options.method || 'GET',
      headers,
      body,
      credentials: 'include',
    });
  } catch {
    throw new ApiError('Cannot reach the API server. Check your connection and try again.', 0);
  }
  if (response.status === 401 && allowRetry && options.auth !== false && !path.startsWith('/auth/')) {
    const user = await refreshSession();
    if (user) return request<T>(path, options, false);
  }
  const parsed = await parseBody(response);
  if (!response.ok) {
    throw new ApiError(extractMessage(parsed, response.statusText || `Request failed (${response.status})`), response.status);
  }
  return parsed as T;
}

export const api = {
  get: <T>(path: string) => request<T>(path),
  post: <T>(path: string, body?: any, auth = true) => request<T>(path, { method: 'POST', body, auth }),
  patch: <T>(path: string, body?: any) => request<T>(path, { method: 'PATCH', body }),
  delete: <T>(path: string) => request<T>(path, { method: 'DELETE' }),
  upload: <T>(path: string, form: FormData) => request<T>(path, { method: 'POST', body: form }),
};

export async function downloadReportPdf(reportId: string): Promise<void> {
  const doFetch = () =>
    fetch(`${API_BASE}/reports/${encodeURIComponent(reportId)}/pdf`, {
      headers: accessToken ? { Authorization: `Bearer ${accessToken}` } : {},
      credentials: 'include',
    });
  let response = await doFetch();
  if (response.status === 401) {
    const user = await refreshSession();
    if (user) response = await doFetch();
  }
  if (!response.ok) {
    const parsed = await parseBody(response);
    throw new ApiError(extractMessage(parsed, 'PDF export failed'), response.status);
  }
  const blob = await response.blob();
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = `${reportId}_forensic_report.pdf`;
  document.body.appendChild(link);
  link.click();
  link.remove();
  window.setTimeout(() => URL.revokeObjectURL(url), 2000);
}

export function websocketUrl(path: string): string {
  const suffix = path.startsWith('/') ? path : `/${path}`;
  if (/^https?:\/\//i.test(API_BASE)) {
    const url = new URL(API_BASE);
    url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
    url.pathname = `${url.pathname.replace(/\/$/, '')}${suffix}`;
    url.search = '';
    return url.toString();
  }
  const proto = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
  return `${proto}//${window.location.host}${API_BASE}${suffix}`;
}
