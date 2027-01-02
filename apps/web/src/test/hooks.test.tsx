import { act, renderHook, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { setAuthToken } from '../auth';
import { useApi, usePolling } from '../hooks/useApi';

function jsonResponse(body: unknown, status = 200, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json', ...headers },
  });
}

describe('useApi', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
    setAuthToken('');
    sessionStorage.clear();
  });

  it('loads data for a path and clears old data when the path changes', async () => {
    let resolveSecond!: (res: Response) => void;
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ label: 'first' }))
      .mockImplementationOnce(
        () =>
          new Promise<Response>((resolve) => {
            resolveSecond = resolve;
          }),
      );
    vi.stubGlobal('fetch', fetchMock);

    const { result, rerender } = renderHook(({ path }) => useApi<{ label: string }>(path), {
      initialProps: { path: '/api/one' as string | null },
    });

    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.data).toEqual({ label: 'first' });
    expect(result.current.error).toBeNull();

    rerender({ path: '/api/two' });
    expect(result.current.loading).toBe(true);
    expect(result.current.data).toBeNull();

    await act(async () => {
      resolveSecond(jsonResponse({ label: 'second' }));
    });
    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.data).toEqual({ label: 'second' });
  });

  it('aborts an in-flight request when path changes so stale responses do not appear', async () => {
    const signals: AbortSignal[] = [];
    let resolveFirst!: (res: Response) => void;
    let resolveSecond!: (res: Response) => void;
    const fetchMock = vi.fn((_url: string, init?: RequestInit) => {
      signals.push(init?.signal as AbortSignal);
      if (signals.length === 1) {
        return new Promise<Response>((resolve) => {
          resolveFirst = resolve;
        });
      }
      return new Promise<Response>((resolve) => {
        resolveSecond = resolve;
      });
    });
    vi.stubGlobal('fetch', fetchMock);

    const { result, rerender } = renderHook(({ path }) => useApi<{ value: number }>(path), {
      initialProps: { path: '/api/slow' },
    });

    rerender({ path: '/api/fast' });
    expect(signals[0].aborted).toBe(true);
    expect(result.current.data).toBeNull();

    await act(async () => {
      resolveSecond(jsonResponse({ value: 2 }));
    });
    await waitFor(() => expect(result.current.data).toEqual({ value: 2 }));

    await act(async () => {
      resolveFirst(jsonResponse({ value: 1 }));
    });

    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.data).toEqual({ value: 2 });
  });

  it('exposes error and errorStatus when a request fails and refetches on reload()', async () => {
    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce(jsonResponse({ detail: 'Server error' }, 503, { 'X-Request-ID': 'req-first' }))
      .mockResolvedValueOnce(jsonResponse({ ok: true }));
    vi.stubGlobal('fetch', fetchMock);

    const { result } = renderHook(() => useApi<{ ok: boolean }>('/api/status'));

    await waitFor(() => expect(result.current.loading).toBe(false));
    expect(result.current.data).toBeNull();
    expect(result.current.error).toBe('Server error');
    expect(result.current.errorStatus).toBe(503);
    expect(result.current.errorRequestId).toBe('req-first');

    act(() => {
      result.current.reload();
    });

    await waitFor(() => expect(result.current.data).toEqual({ ok: true }));
    expect(result.current.error).toBeNull();
    expect(result.current.errorStatus).toBeNull();
    expect(result.current.errorRequestId).toBeNull();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it('clears a previous request id when a retry has no header or fails on the network', async () => {
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce(jsonResponse({ detail: 'First error' }, 503, { 'X-Request-ID': 'req-old' }))
      .mockResolvedValueOnce(jsonResponse({ detail: 'Headerless error' }, 500))
      .mockRejectedValueOnce(new TypeError('Network failure')));
    const { result } = renderHook(() => useApi('/api/status'));
    await waitFor(() => expect(result.current.errorRequestId).toBe('req-old'));

    act(() => result.current.reload());
    await waitFor(() => expect(result.current.error).toBe('Headerless error'));
    expect(result.current.errorRequestId).toBeNull();

    act(() => result.current.reload());
    await waitFor(() => expect(result.current.errorStatus).toBe(0));
    expect(result.current.errorRequestId).toBeNull();
  });

  it('does not expose a previous path or token request id while a new request settles', async () => {
    vi.stubGlobal('fetch', vi.fn()
      .mockResolvedValueOnce(jsonResponse({ detail: 'First error' }, 503, { 'X-Request-ID': 'req-path-one' }))
      .mockResolvedValueOnce(jsonResponse({ detail: 'Second error' }, 503, { 'X-Request-ID': 'req-path-two' }))
      .mockResolvedValueOnce(jsonResponse({ detail: 'Token error' }, 401, { 'X-Request-ID': 'req-token' })));
    const { result, rerender } = renderHook(({ path }) => useApi(path), { initialProps: { path: '/api/one' } });
    await waitFor(() => expect(result.current.errorRequestId).toBe('req-path-one'));

    rerender({ path: '/api/two' });
    expect(result.current.errorRequestId).toBeNull();
    await waitFor(() => expect(result.current.errorRequestId).toBe('req-path-two'));

    act(() => setAuthToken('synthetic-token'));
    expect(result.current.errorRequestId).toBeNull();
    await waitFor(() => expect(result.current.errorRequestId).toBe('req-token'));
  });

  it('makes no request when path is null', () => {
    const fetchMock = vi.fn();
    vi.stubGlobal('fetch', fetchMock);

    const { result } = renderHook(() => useApi<unknown>(null));
    expect(result.current.loading).toBe(false);
    expect(result.current.data).toBeNull();
    expect(result.current.error).toBeNull();
    expect(result.current.errorStatus).toBeNull();
    expect(result.current.errorRequestId).toBeNull();
    expect(fetchMock).not.toHaveBeenCalled();
  });
});

describe('usePolling', () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.restoreAllMocks();
  });

  it('runs the callback on the interval and skips ticks while document.hidden is true', () => {
    vi.useFakeTimers();
    let hidden = false;
    vi.spyOn(document, 'hidden', 'get').mockImplementation(() => hidden);
    const callback = vi.fn();

    const { unmount } = renderHook(() => usePolling(callback, 1000));

    vi.advanceTimersByTime(2500);
    expect(callback).toHaveBeenCalledTimes(2);

    hidden = true;
    vi.advanceTimersByTime(3000);
    expect(callback).toHaveBeenCalledTimes(2);

    hidden = false;
    vi.advanceTimersByTime(1000);
    expect(callback).toHaveBeenCalledTimes(3);

    unmount();
    vi.advanceTimersByTime(2000);
    expect(callback).toHaveBeenCalledTimes(3);
  });
});
