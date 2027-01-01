import { renderHook } from '@testing-library/react';
import { afterEach, describe, expect, it } from 'vitest';
import { hrefFor, useHashLocation } from '../router';

describe('hrefFor', () => {
  it('builds a plain hash link and omits an empty query', () => {
    expect(hrefFor('/overview')).toBe('#/overview');
    expect(hrefFor('/traces', {})).toBe('#/traces');
    expect(hrefFor('/traces', { empty: '', missing: null, unset: undefined })).toBe('#/traces');
  });

  it('keeps zero and other numbers, skips missing values and encodes query text', () => {
    expect(
      hrefFor('/traces', { offset: 0, empty: '', limit: 25, missing: null, unset: undefined, name: 'a & b' }),
    ).toBe('#/traces?offset=0&limit=25&name=a+%26+b');
  });
});

describe('useHashLocation', () => {
  const originalUrl = window.location.href;

  afterEach(() => {
    window.history.replaceState(null, '', originalUrl);
  });

  function readLocation(hash: string) {
    window.history.replaceState(null, '', hash || window.location.pathname);
    return renderHook(useHashLocation).result.current.location;
  }

  it('defaults an empty hash to the overview', () => {
    const location = readLocation('');
    expect(location.path).toBe('/overview');
    expect(location.segments).toEqual(['overview']);
    expect(location.raw).toBe('/overview');
    expect(location.query.toString()).toBe('');
  });

  it('adds a leading slash to the path and keeps the original route text', () => {
    const location = readLocation('#traces/recent');
    expect(location.path).toBe('/traces/recent');
    expect(location.segments).toEqual(['traces', 'recent']);
    expect(location.raw).toBe('traces/recent');
  });

  it('decodes query values separately from the path', () => {
    const location = readLocation('#/measurements?source=a%26b&offset=0&tag=one&tag=two');
    expect(location.path).toBe('/measurements');
    expect(location.segments).toEqual(['measurements']);
    expect(location.query.get('source')).toBe('a&b');
    expect(location.query.get('offset')).toBe('0');
    expect(location.query.getAll('tag')).toEqual(['one', 'two']);
  });

  it('decodes each segment after splitting so an encoded slash stays inside the ID', () => {
    const path = '/traces/service%2Fworker%20%E2%9C%93';
    const location = readLocation(hrefFor(path));
    expect(location.path).toBe(path);
    expect(location.segments).toEqual(['traces', 'service/worker ✓']);
  });
});
