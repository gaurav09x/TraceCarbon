import { getAuthToken } from './auth';

export class ApiError extends Error {
  status: number;
  detail: string;
  requestId: string | null;

  constructor(status: number, detail: string, requestId: string | null = null) {
    super(detail);
    this.name = 'ApiError';
    this.status = status;
    this.detail = detail;
    this.requestId = requestId;
  }
}

export const AUTH_REQUIRED_MESSAGE = 'Authentication required. Enter the API token in the sidebar.';

function describeDetail(body: unknown): string | null {
  if (body == null) return null;
  if (typeof body === 'string') return body;
  if (typeof body === 'object' && 'detail' in body) {
    const detail = (body as { detail: unknown }).detail;
    if (typeof detail === 'string') return detail;
    if (Array.isArray(detail)) {
      return detail
        .map((item) => {
          if (item && typeof item === 'object') {
            const record = item as { loc?: unknown[]; msg?: string };
            const loc = Array.isArray(record.loc) ? record.loc.filter((part) => part !== 'body').join('.') : '';
            return loc ? `${loc}: ${record.msg ?? 'invalid value'}` : (record.msg ?? 'invalid value');
          }
          return String(item);
        })
        .join('; ');
    }
  }
  return null;
}

function requestHeaders(accept: string): Record<string, string> {
  const headers: Record<string, string> = { Accept: accept };
  const token = getAuthToken();
  if (token) headers.Authorization = `Bearer ${token}`;
  return headers;
}

function failure(response: Response, body: unknown): ApiError {
  const { status } = response;
  const requestId = response.headers.get('X-Request-ID') || null;
  if (status === 401) return new ApiError(401, AUTH_REQUIRED_MESSAGE, requestId);
  return new ApiError(status, describeDetail(body) ?? `Request failed with HTTP ${status}.`, requestId);
}

export async function apiGet<T>(path: string, signal?: AbortSignal): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, { headers: requestHeaders('application/json'), signal });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') throw error;
    throw new ApiError(0, 'Cannot reach the TraceCarbon API. Is `tracecarbon serve` running?');
  }
  let body: unknown = null;
  if (!response.ok) {
    try {
      body = await response.json();
    } catch {
      // Keep null; the status code is enough to describe the failure.
    }
    throw failure(response, body);
  }
  return (await response.json()) as T;
}

export async function apiSend<T>(
  path: string,
  options: { method?: string; json?: unknown; form?: FormData },
): Promise<T> {
  const headers = requestHeaders('application/json');
  const init: RequestInit = { method: options.method ?? 'POST', headers };
  if (options.form) {
    init.body = options.form;
  } else if (options.json !== undefined) {
    headers['Content-Type'] = 'application/json';
    init.body = JSON.stringify(options.json);
  }
  let response: Response;
  try {
    response = await fetch(path, init);
  } catch {
    throw new ApiError(0, 'Cannot reach the TraceCarbon API. Is `tracecarbon serve` running?');
  }
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    // Non-JSON response; handled below.
  }
  if (!response.ok) {
    throw failure(response, body);
  }
  return body as T;
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError) return error.detail;
  if (error instanceof Error) return error.message;
  return 'Unexpected error.';
}
