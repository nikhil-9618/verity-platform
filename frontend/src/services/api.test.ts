import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import {
  API_BASE,
  ApiError,
  api,
  downloadReportPdf,
  errorMessage,
  getAccessToken,
  refreshSession,
  setAccessToken,
  websocketUrl,
} from './api';

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

describe('api client', () => {
  beforeEach(() => {
    setAccessToken(null);
  });

  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    setAccessToken(null);
    localStorage.clear();
  });

  it('sends bearer tokens and parses JSON responses', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ items: [1, 2], count: 2 }));
    vi.stubGlobal('fetch', fetchMock);
    setAccessToken('token-abc');
    expect(getAccessToken()).toBe('token-abc');
    expect(API_BASE).toBe('/api/v1');

    const data = await api.get<{ items: number[]; count: number }>('/history');
    expect(data).toEqual({ items: [1, 2], count: 2 });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe('/api/v1/history');
    expect(init.method).toBe('GET');
    expect(init.headers.Authorization).toBe('Bearer token-abc');
    expect(init.credentials).toBe('include');
  });

  it('formats pydantic validation errors and string details into ApiError', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(
        jsonResponse(
          { detail: [{ loc: ['body', 'email'], msg: 'value is not a valid email address' }, { loc: ['body'], msg: 'field required' }] },
          422,
        ),
      )
      .mockResolvedValueOnce(jsonResponse({ detail: 'Invalid credentials' }, 401))
      .mockResolvedValueOnce(jsonResponse({ detail: [{ loc: ['body', 'password'], msg: 'String should have at least 12 characters' }] }, 422));
    vi.stubGlobal('fetch', fetchMock);

    await expect(api.post('/auth/register', { email: 'x' }, false)).rejects.toMatchObject({
      name: 'ApiError',
      status: 422,
      message: 'email: value is not a valid email address · field required',
    });

    let captured: unknown;
    try {
      await api.post('/auth/login', { email: 'a@b.c', password: 'nope' }, false);
    } catch (error) {
      captured = error;
    }
    expect(captured).toBeInstanceOf(ApiError);
    expect(errorMessage(captured)).toBe('Invalid credentials');

    const third = api.post('/auth/register', { email: 'x' }, false);
    await expect(third).rejects.toMatchObject({ status: 422, message: 'password: String should have at least 12 characters' });
  });

  it('surfaces network failures as ApiError with status 0', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    await expect(api.get('/models')).rejects.toMatchObject({
      status: 0,
      message: 'Cannot reach the API server. Check your connection and try again.',
    });
    expect(errorMessage(new Error('plain problem'))).toBe('plain problem');
    expect(errorMessage('unexpected')).toBe('An unexpected error occurred.');
  });

  it('refreshes once on 401 and retries with the new access token', async () => {
    const user = { id: 1, email: 'analyst@example.com', full_name: 'Analyst', role: 'ANALYST' };
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ detail: 'Token expired' }, 401))
      .mockResolvedValueOnce(jsonResponse({ access_token: 'fresh-token', user }))
      .mockResolvedValueOnce(jsonResponse({ items: [], count: 0 }));
    vi.stubGlobal('fetch', fetchMock);
    setAccessToken('stale-token');

    const result = await api.get<{ items: unknown[]; count: number }>('/history');
    expect(result.count).toBe(0);
    expect(fetchMock).toHaveBeenCalledTimes(3);

    const [refreshUrl, refreshInit] = fetchMock.mock.calls[1];
    expect(refreshUrl).toBe('/api/v1/auth/refresh');
    expect(refreshInit.method).toBe('POST');
    expect(refreshInit.credentials).toBe('include');
    expect(refreshInit.body).toBe('{}');

    const [, retryInit] = fetchMock.mock.calls[2];
    expect(retryInit.headers.Authorization).toBe('Bearer fresh-token');
    expect(getAccessToken()).toBe('fresh-token');

    // A failed refresh clears the access token and rethrows the original 401.
    setAccessToken('stale-token');
    const failing = vi.fn().mockResolvedValueOnce(jsonResponse({ detail: 'Token expired' }, 401)).mockResolvedValueOnce(jsonResponse({ detail: 'No session' }, 401));
    vi.stubGlobal('fetch', failing);
    await expect(api.get('/history')).rejects.toMatchObject({ status: 401 });
    expect(getAccessToken()).toBeNull();
  });

  it('does not attempt refresh for auth routes, and concurrent refreshes share one request', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(jsonResponse({ detail: 'Invalid credentials' }, 401));
    vi.stubGlobal('fetch', fetchMock);
    await expect(api.post('/auth/login', { email: 'a@b.c', password: 'x' }, false)).rejects.toMatchObject({ status: 401 });
    expect(fetchMock).toHaveBeenCalledTimes(1);

    const refreshMock = vi.fn().mockImplementation(async () => {
      await new Promise((resolve) => setTimeout(resolve, 5));
      return jsonResponse({ access_token: 'shared-token', user: { id: 2, email: 'b@c.d', role: 'ANALYST' } });
    });
    vi.stubGlobal('fetch', refreshMock);
    const [first, second] = await Promise.all([refreshSession(), refreshSession()]);
    expect(refreshMock).toHaveBeenCalledTimes(1);
    expect(first?.email).toBe('b@c.d');
    expect(second?.email).toBe('b@c.d');
    expect(getAccessToken()).toBe('shared-token');
  });

  it('builds same-origin and absolute websocket URLs', () => {
    const url = websocketUrl('/realtime/audio');
    expect(url).toMatch(/^ws:\/\/localhost(?::\d+)?\/api\/v1\/realtime\/audio$/);
    expect(websocketUrl('realtime/video')).toMatch(/\/api\/v1\/realtime\/video$/);
  });

  it('downloads report PDFs with the access token and names the file', async () => {
    const blob = new Blob(['%PDF-1.4'], { type: 'application/pdf' });
    const fetchMock = vi.fn().mockResolvedValue(new Response(blob, { status: 200, headers: { 'Content-Type': 'application/pdf' } }));
    vi.stubGlobal('fetch', fetchMock);
    const createObjectURL = vi.fn().mockReturnValue('blob:report');
    const revokeObjectURL = vi.fn();
    Object.defineProperty(URL, 'createObjectURL', { configurable: true, value: createObjectURL });
    Object.defineProperty(URL, 'revokeObjectURL', { configurable: true, value: revokeObjectURL });
    let clickedDownload = '';
    let clickedHref = '';
    const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
      clickedDownload = this.download;
      clickedHref = this.href;
    });
    setAccessToken('pdf-token');

    await downloadReportPdf('RPT-0003');
    expect(fetchMock).toHaveBeenCalledWith('/api/v1/reports/RPT-0003/pdf', {
      headers: { Authorization: 'Bearer pdf-token' },
      credentials: 'include',
    });
    expect(click).toHaveBeenCalledTimes(1);
    expect(clickedDownload).toBe('RPT-0003_forensic_report.pdf');
    expect(clickedHref).toBe('blob:report');

    const failing = vi.fn().mockResolvedValue(jsonResponse({ detail: 'Report not found' }, 404));
    vi.stubGlobal('fetch', failing);
    await expect(downloadReportPdf('RPT-9999')).rejects.toMatchObject({ status: 404, message: 'Report not found' });
  });
});
