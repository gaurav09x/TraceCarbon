import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError, apiGet, errorMessage } from '../api';
import { useAuthToken } from '../auth';

export interface ApiState<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
  errorStatus: number | null;
  errorRequestId: string | null;
  reload: () => void;
}

interface Result<T> {
  path: string | null;
  token: string;
  data: T | null;
  error: string | null;
  errorStatus: number | null;
  errorRequestId: string | null;
}

/**
 * GET a JSON resource, aborting stale requests when the path or API token changes.
 *
 * State is only written from async callbacks; whether a request is still in flight is derived
 * from the last settled path/token, so a change never shows the previous response's payload.
 */
export function useApi<T>(path: string | null): ApiState<T> {
  const token = useAuthToken();
  const [result, setResult] = useState<Result<T>>({
    path: null,
    token: '',
    data: null,
    error: null,
    errorStatus: null,
    errorRequestId: null,
  });
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    if (path === null) return;
    const controller = new AbortController();
    apiGet<T>(path, controller.signal)
      .then((payload) => {
        if (!controller.signal.aborted) {
          setResult({ path, token, data: payload, error: null, errorStatus: null, errorRequestId: null });
        }
      })
      .catch((err: unknown) => {
        if (controller.signal.aborted) return;
        setResult((prev) => ({
          path,
          token,
          data: prev.path === path && prev.token === token ? prev.data : null,
          error: errorMessage(err),
          errorStatus: err instanceof ApiError ? err.status : null,
          errorRequestId: err instanceof ApiError ? err.requestId : null,
        }));
      });
    return () => controller.abort();
  }, [path, token, nonce]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);

  const isCurrent = path !== null && result.path === path && result.token === token;
  return {
    data: isCurrent ? result.data : null,
    loading: path !== null && !isCurrent,
    error: isCurrent ? result.error : null,
    errorStatus: isCurrent ? result.errorStatus : null,
    errorRequestId: isCurrent ? result.errorRequestId : null,
    reload,
  };
}

/** Re-run a callback on an interval while the tab is visible. */
export function usePolling(callback: () => void, intervalMs: number): void {
  const saved = useRef(callback);
  useEffect(() => {
    saved.current = callback;
  }, [callback]);
  useEffect(() => {
    const id = window.setInterval(() => {
      if (!document.hidden) saved.current();
    }, intervalMs);
    return () => window.clearInterval(id);
  }, [intervalMs]);
}
