import { afterEach, describe, expect, it, vi } from 'vitest';
import { AUTH_REQUIRED_MESSAGE, ApiError, apiGet, apiSend, errorMessage } from '../api';
import { setAuthToken } from '../auth';

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });
}

describe('api helpers', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    setAuthToken('');
    sessionStorage.clear();
  });

  it('returns the token hint on HTTP 401', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'Unauthorized' }, 401, { 'x-request-id': 'req-401' })));

    await expect(apiGet('/api/overview')).rejects.toMatchObject({
      name: 'ApiError',
      status: 401,
      detail: AUTH_REQUIRED_MESSAGE,
      requestId: 'req-401',
    });
  });

  it('formats FastAPI validation detail arrays as field: message pairs', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse(
          {
            detail: [
              { loc: ['body', 'name'], msg: 'Field required' },
              { loc: ['query', 'limit'], msg: 'Input should be greater than 0' },
            ],
          },
          422,
          { 'X-Request-ID': 'req-422' },
        ),
      ),
    );

    await expect(apiSend('/api/traces', { json: {} })).rejects.toMatchObject({
      status: 422,
      detail: 'name: Field required; query.limit: Input should be greater than 0',
      requestId: 'req-422',
    });
  });

  it('preserves plain string detail messages', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'Trace not found.' }, 404)));

    await expect(apiGet('/api/traces/missing')).rejects.toMatchObject({
      status: 404,
      detail: 'Trace not found.',
      requestId: null,
    });
  });

  it('falls back to Request failed with HTTP <code> for unknown or non-JSON bodies', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ error: 'unexpected shape' }, 502)));

    await expect(apiGet('/api/sci')).rejects.toMatchObject({
      status: 502,
      detail: 'Request failed with HTTP 502.',
      requestId: null,
    });

    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(new Response('Bad Gateway', { status: 503, headers: { 'X-Request-ID': 'req-503' } })));
    await expect(apiSend('/api/sci', { method: 'POST' })).rejects.toMatchObject({
      status: 503,
      detail: 'Request failed with HTTP 503.',
      requestId: 'req-503',
    });
  });

  it('reports Cannot reach on network failures and rethrows AbortError', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));

    await expect(apiGet('/api/health')).rejects.toMatchObject({
      status: 0,
      detail: 'Cannot reach the TraceCarbon API. Is `tracecarbon serve` running?',
      requestId: null,
    });

    await expect(apiSend('/api/health', { json: { ok: true } })).rejects.toMatchObject({
      status: 0,
      detail: 'Cannot reach the TraceCarbon API. Is `tracecarbon serve` running?',
      requestId: null,
    });

    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new DOMException('Aborted', 'AbortError')));
    await expect(apiGet('/api/health')).rejects.toMatchObject({ name: 'AbortError' });
  });

  it('omits empty request ids and never uses an Authorization header as an id', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(jsonResponse({ detail: 'Conflict' }, 409, {
      'X-Request-ID': '',
      Authorization: 'Bearer synthetic-token',
    })));

    await expect(apiGet('/api/traces')).rejects.toMatchObject({ status: 409, detail: 'Conflict', requestId: null });
  });

  it('attaches the bearer token header when configured', async () => {
    const fetchMock = vi.fn().mockResolvedValue(jsonResponse({ ok: true }));
    vi.stubGlobal('fetch', fetchMock);
    setAuthToken('my-bearer-token-123');

    await expect(apiGet<{ ok: boolean }>('/api/health')).resolves.toEqual({ ok: true });
    expect(fetchMock).toHaveBeenCalledWith(
      '/api/health',
      expect.objectContaining({
        headers: {
          Accept: 'application/json',
          Authorization: 'Bearer my-bearer-token-123',
        },
      }),
    );
  });
});

describe('errorMessage', () => {
  it('formats ApiError, plain Error, and unknown values', () => {
    expect(errorMessage(new ApiError(400, 'Bad input'))).toBe('Bad input');
    expect(errorMessage(new Error('Plain failure'))).toBe('Plain failure');
    expect(errorMessage({ unexpected: true })).toBe('Unexpected error.');
    expect(errorMessage('raw string')).toBe('Unexpected error.');
  });
});
