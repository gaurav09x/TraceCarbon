import { act, renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { getAuthToken, setAuthToken, subscribeAuth, useAuthToken } from '../auth';

const STORAGE_KEY = 'tracecarbon.api_token';

describe('auth helpers', () => {
  afterEach(() => {
    vi.restoreAllMocks();
    setAuthToken('');
    sessionStorage.clear();
  });

  it('trims whitespace, stores the token in sessionStorage, and removes the key when cleared', () => {
    setAuthToken('  secret-token-value  ');
    expect(getAuthToken()).toBe('secret-token-value');
    expect(sessionStorage.getItem(STORAGE_KEY)).toBe('secret-token-value');

    setAuthToken('   ');
    expect(getAuthToken()).toBe('');
    expect(sessionStorage.getItem(STORAGE_KEY)).toBeNull();
  });

  it('notifies subscribers only on distinct values and stops after unsubscribe', () => {
    const listener = vi.fn();
    const unsubscribe = subscribeAuth(listener);

    setAuthToken('token-one-12345678');
    setAuthToken('  token-one-12345678 ');
    expect(listener).toHaveBeenCalledTimes(1);

    unsubscribe();
    setAuthToken('token-two-12345678');
    expect(listener).toHaveBeenCalledTimes(1);
  });

  it('returns an empty token when sessionStorage throws during initialization', async () => {
    vi.resetModules();
    vi.spyOn(Storage.prototype, 'getItem').mockImplementation(() => {
      throw new Error('storage disabled');
    });

    const freshAuth = await import('../auth');
    expect(freshAuth.getAuthToken()).toBe('');
  });

  it('keeps working in memory when sessionStorage.setItem throws', () => {
    const listener = vi.fn();
    const unsubscribe = subscribeAuth(listener);
    vi.spyOn(Storage.prototype, 'setItem').mockImplementation(() => {
      throw new Error('quota exceeded');
    });

    setAuthToken('in-memory-token-123');
    expect(getAuthToken()).toBe('in-memory-token-123');
    expect(listener).toHaveBeenCalledTimes(1);

    unsubscribe();
  });

  it('updates useAuthToken consumers when the token changes', () => {
    const { result, unmount } = renderHook(() => useAuthToken());
    expect(result.current).toBe('');

    act(() => {
      setAuthToken('hook-token-123456');
    });
    expect(result.current).toBe('hook-token-123456');
    unmount();
  });
});
