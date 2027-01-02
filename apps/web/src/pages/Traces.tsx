import { useMemo, useState, type FormEvent } from 'react';
import { hrefFor, useHashLocation } from '../router';
import type { ServicesResponse, TraceSummary, TracesResponse } from '../types';
import { PageHead } from '../components/PageHead';
import { EmptyState, ErrorNotice, EvidenceBadge, Icon, Loading, Pagination, Panel } from '../components/ui';
import { fmtNumber, formatDateTime, formatDuration, formatJoules, shortId } from '../format';
import { useApi } from '../hooks/useApi';

const PAGE_SIZES = [25, 50, 100];

function buildTracesPath(query: URLSearchParams): string {
  const params = new URLSearchParams();
  const service = query.get('service');
  const status = query.get('status');
  const search = query.get('search');
  const limit = Number(query.get('limit') ?? '25');
  const offset = Number(query.get('offset') ?? '0');
  if (service) params.set('service', service);
  if (status === 'ok' || status === 'error') params.set('status', status);
  if (search) params.set('search', search);
  params.set('limit', String(PAGE_SIZES.includes(limit) ? limit : 25));
  if (query.get('order') === 'asc') params.set('order', 'asc');
  params.set('offset', String(Number.isFinite(offset) && offset > 0 ? Math.floor(offset) : 0));
  return `/api/v1/traces?${params.toString()}`;
}

export function TracesPage() {
  const { location, navigate } = useHashLocation();
  const q = location.query;
  const service = q.get('service') ?? '';
  const status = q.get('status') ?? '';
  const order = q.get('order') === 'asc' ? 'asc' : 'desc';
  const search = q.get('search') ?? '';
  const limit = Number(q.get('limit') ?? '25');
  const offset = Number(q.get('offset') ?? '0');

  const path = useMemo(() => buildTracesPath(q), [q]);
  const traces = useApi<TracesResponse>(path);
  const services = useApi<ServicesResponse>('/api/v1/services');

  // The draft is tied to the applied search term, so Back/Forward or Clear updates the input
  // without an effect that writes state.
  const [draft, setDraft] = useState<{ base: string; text: string }>({ base: search, text: search });
  const searchText = draft.base === search ? draft.text : search;

  function apply(next: { service?: string; status?: string; search?: string; limit?: number; order?: string }) {
    navigate(
      hrefFor('/traces', {
        service: next.service ?? service,
        status: next.status ?? status,
        search: next.search ?? search,
        limit: next.limit ?? limit,
        order: (next.order ?? order) === 'asc' ? 'asc' : null,
        offset: 0,
      }),
    );
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    apply({ search: searchText.trim() });
  }

  function reset() {
    setDraft({ base: '', text: '' });
    navigate(hrefFor('/traces'));
  }

  const hasFilters = Boolean(service || status || search);
  const data = traces.data;
  const isFiltered = offset > 0;

  const head = (
    <PageHead
      eyebrow="Ledger 03 · Traces"
      title="Traces, with their evidence attached."
      lede="Every trace is stored as received over OTLP/HTTP (after attribute redaction). Correlation and allocated shares are computed over stored data and shown with each trace — never promoted to measurements."
      side={
        <a className="btn" href="/docs#/default/otlp_traces_v1_traces_post" target="_blank" rel="noreferrer">
          OTLP endpoint <Icon name="external" size={14} />
        </a>
      }
    />
  );

  return (
    <>
      {head}

      <Panel
        title="Stored traces"
        eyebrow={data ? `${fmtNumber(data.total)} matching · ${order === 'asc' ? 'oldest' : 'newest'} first` : 'Loading'}
        flush
      >
        <form className="filter-bar" onSubmit={onSubmit} aria-label="Filter traces">
          <div className="field">
            <label className="field-label" htmlFor="trace-search">Search span names</label>
            <input
              id="trace-search"
              className="input"
              type="search"
              placeholder="e.g. GET /cart"
              maxLength={120}
              value={searchText}
              onChange={(event) => setDraft({ base: search, text: event.target.value })}
            />
          </div>
          <div className="field">
            <label className="field-label" htmlFor="trace-service">Service</label>
            <select
              id="trace-service"
              className="select"
              value={service}
              onChange={(event) => apply({ service: event.target.value })}
            >
              <option value="">All services</option>
              {services.data?.services.map((item) => (
                <option key={item.service_name} value={item.service_name}>
                  {item.service_name}
                </option>
              ))}
              {service && !services.data?.services.some((item) => item.service_name === service) && (
                <option value={service}>{service}</option>
              )}
            </select>
          </div>
          <div className="field is-narrow">
            <label className="field-label" htmlFor="trace-status">Status</label>
            <select
              id="trace-status"
              className="select"
              value={status}
              onChange={(event) => apply({ status: event.target.value })}
            >
              <option value="">Any</option>
              <option value="ok">OK</option>
              <option value="error">Error</option>
            </select>
          </div>
          <div className="field">
            <label className="field-label" htmlFor="trace-order">Order</label>
            <select
              id="trace-order"
              className="select"
              value={order}
              onChange={(event) => apply({ order: event.target.value })}
            >
              <option value="desc">Newest first</option>
              <option value="asc">Oldest first</option>
            </select>
          </div>
          <div className="field is-narrow">
            <label className="field-label" htmlFor="trace-limit">Page size</label>
            <select
              id="trace-limit"
              className="select"
              value={PAGE_SIZES.includes(limit) ? String(limit) : '25'}
              onChange={(event) => apply({ limit: Number(event.target.value) })}
            >
              {PAGE_SIZES.map((size) => (
                <option key={size} value={size}>
                  {size}
                </option>
              ))}
            </select>
          </div>
          <button type="submit" className="btn is-primary">
            Apply
          </button>
          {hasFilters && (
            <button type="button" className="btn is-ghost" onClick={reset}>
              Clear filters
            </button>
          )}
        </form>

        {traces.loading && !data && <Loading label="Loading traces" />}
        {traces.error && (
          <div style={{ padding: 16 }}>
            <ErrorNotice message={traces.error} requestId={traces.errorRequestId} onRetry={traces.reload} />
          </div>
        )}

        {data && data.traces.length === 0 && (
          <EmptyState title={hasFilters ? 'No traces match these filters' : 'No traces stored yet'}>
            {hasFilters ? (
              <>
                Try a different service, status or span-name search, or{' '}
                <button type="button" className="link-button" onClick={reset}>
                  clear the filters
                </button>
                .
              </>
            ) : (
              <>
                Send OTLP traces to <span className="mono">POST /v1/traces</span>, or seed the synthetic demo with{' '}
                <span className="mono">tracecarbon demo seed --reset</span>.
              </>
            )}
          </EmptyState>
        )}

        {data && data.traces.length > 0 && (
          <>
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Root span</th>
                    <th scope="col">Services</th>
                    <th scope="col">Start (UTC)</th>
                    <th scope="col" className="is-right">Duration</th>
                    <th scope="col" className="is-right">Spans</th>
                    <th scope="col">Status</th>
                    <th scope="col">Correlation</th>
                    <th scope="col" className="is-right">Allocated</th>
                  </tr>
                </thead>
                <tbody>
                  {data.traces.map((trace: TraceSummary) => (
                    <tr
                      key={trace.trace_id}
                      className="is-clickable"
                      onClick={() => navigate(`/traces/${encodeURIComponent(trace.trace_id)}`)}
                    >
                      <td>
                        <a
                          className="cell-main"
                          href={hrefFor(`/traces/${encodeURIComponent(trace.trace_id)}`)}
                          onClick={(event) => event.stopPropagation()}
                        >
                          {trace.root_name}
                        </a>
                        <span className="cell-sub">
                          {trace.root_service} · {shortId(trace.trace_id, 12, 4)}
                        </span>
                      </td>
                      <td>
                        <div className="chip-list">
                          {trace.services.slice(0, 3).map((name) => (
                            <span className="chip" key={name}>
                              {name}
                            </span>
                          ))}
                          {trace.services.length > 3 && <span className="chip">+{trace.services.length - 3}</span>}
                        </div>
                      </td>
                      <td className="num is-nowrap" style={{ fontSize: 12.5 }}>
                        {formatDateTime(trace.start_time, true)}
                      </td>
                      <td className="is-right num is-nowrap">{formatDuration(trace.duration_ms)}</td>
                      <td className="is-right num">{fmtNumber(trace.span_count)}</td>
                      <td>
                        {trace.status === 'error' ? (
                          <span className="badge is-err">{trace.error_count} error{trace.error_count === 1 ? '' : 's'}</span>
                        ) : (
                          <span className="badge is-ok">OK</span>
                        )}
                      </td>
                      <td>
                        <div className="row" style={{ gap: 6 }}>
                          {trace.correlation.correlated > 0 && (
                            <span className="chip" style={{ color: 'var(--measured)', borderColor: 'rgba(74,222,128,0.35)' }}>
                              {trace.correlation.correlated} corr.
                            </span>
                          )}
                          {trace.correlation.ambiguous > 0 && (
                            <span className="chip" style={{ color: 'var(--warn)', borderColor: 'rgba(251,191,36,0.4)' }}>
                              {trace.correlation.ambiguous} ambig.
                            </span>
                          )}
                          {trace.correlation.unmatched > 0 && (
                            <span className="chip" title={`${trace.correlation.unmatched} unmatched spans`}>
                              {trace.correlation.unmatched} unmat.
                            </span>
                          )}
                          {trace.correlation.correlated + trace.correlation.ambiguous + trace.correlation.unmatched === 0 && (
                            <span className="faint">—</span>
                          )}
                        </div>
                      </td>
                      <td className="is-right is-nowrap">
                        <span className="num">{trace.allocated_joules > 0 ? formatJoules(trace.allocated_joules) : '—'}</span>
                        {trace.allocated_joules > 0 && (
                          <span className="cell-sub">
                            <EvidenceBadge value="allocated" />
                          </span>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <Pagination
              total={data.total}
              limit={data.limit}
              offset={data.offset}
              onChange={(nextOffset) =>
                navigate(
                  hrefFor('/traces', {
                    service,
                    status,
                    search,
                    limit: data.limit,
                    order: order === 'asc' ? 'asc' : null,
                    offset: nextOffset > 0 ? nextOffset : null,
                  }),
                )
              }
            />
          </>
        )}
      </Panel>

      {isFiltered && (
        <p className="field-hint" style={{ marginTop: 10 }}>
          Viewing page starting at record {offset + 1}. Correlation counts are computed over every stored span and
          observation, not only this page.
        </p>
      )}
    </>
  );
}
