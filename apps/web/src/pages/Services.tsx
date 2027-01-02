import { hrefFor } from '../router';
import type { CorrelationSummary, ServicesResponse } from '../types';
import { PageHead } from '../components/PageHead';
import { EmptyState, ErrorNotice, EvidenceBadge, Icon, Loading, Notice, Panel } from '../components/ui';
import { fmtNumber, formatDateTime, formatDuration, formatJoules, percent } from '../format';
import { useApi } from '../hooks/useApi';
import { AllocationBreakdownPanel } from './AllocationBreakdown';
import { ArchivedAllocationRunsPanel } from './ArchivedAllocationRuns';

export function ServicesPage() {
  const services = useApi<ServicesResponse>('/api/v1/services');
  const summary = useApi<CorrelationSummary>('/api/v1/correlation/summary');

  const head = (
    <PageHead
      eyebrow="Ledger 02 · Services"
      title="Services under the lens."
      lede="What the spans say about each service, how many of its spans could be tied to a stored observation, and how much energy the allocation policy assigned to it."
      side={
        <a className="btn is-primary" href={hrefFor('/traces')}>
          Browse traces <Icon name="arrow" size={15} />
        </a>
      }
    />
  );

  if (services.loading && !services.data) {
    return (
      <>
        {head}
        <Panel>
          <Loading label="Loading services" />
        </Panel>
      </>
    );
  }

  if (services.error || !services.data) {
    return (
      <>
        {head}
        <ErrorNotice message={services.error ?? 'Services unavailable.'} requestId={services.errorRequestId} onRetry={services.reload} />
      </>
    );
  }

  const items = services.data.services;
  const corr = summary.data;

  return (
    <>
      {head}

      {items.length === 0 ? (
        <Panel>
          <EmptyState title="No spans stored yet">
            Send OTLP traces to <span className="mono">POST /v1/traces</span>, or seed the synthetic demo with{' '}
            <span className="mono">tracecarbon demo seed --reset</span>.
          </EmptyState>
        </Panel>
      ) : (
        <div className="stack">
          <Panel
            title="Correlation coverage"
            eyebrow="Derived on demand · never stored as evidence"
            description={corr?.policy_note ?? 'How many spans currently match a stored observation by resource identity and overlapping time window.'}
          >
            {summary.error && <ErrorNotice message={summary.error} requestId={summary.errorRequestId} onRetry={summary.reload} />}
            {!corr && !summary.error && <Loading label="Computing correlation summary" />}
            {corr && (
              <div className="grid grid-2" style={{ alignItems: 'center' }}>
                <div className="stack-sm">
                  <div className="corr-strip" role="group" aria-label="Span correlation status counts">
                    <div className="corr-cell is-correlated">
                      <span className="num">{fmtNumber(corr.status_counts.correlated)}</span>
                      <small>correlated</small>
                    </div>
                    <div className="corr-cell is-ambiguous">
                      <span className="num">{fmtNumber(corr.status_counts.ambiguous)}</span>
                      <small>ambiguous</small>
                    </div>
                    <div className="corr-cell is-unmatched">
                      <span className="num">{fmtNumber(corr.status_counts.unmatched)}</span>
                      <small>unmatched</small>
                    </div>
                  </div>
                  <p className="field-hint">
                    {fmtNumber(corr.spans_considered)} spans evaluated against {fmtNumber(corr.observations_available)} stored observations.
                    Ambiguous spans have competing observations and are deliberately left unallocated.
                  </p>
                </div>
                <div>
                  <div className="subhead">Share of spans</div>
                  <div className="ratio-bar" aria-hidden="true" style={{ height: 12 }}>
                    {corr.spans_considered > 0 && (
                      <>
                        <span style={{ width: `${(corr.status_counts.correlated / corr.spans_considered) * 100}%`, background: 'var(--measured)' }} />
                        <span style={{ width: `${(corr.status_counts.ambiguous / corr.spans_considered) * 100}%`, background: 'var(--warn)' }} />
                        <span style={{ width: `${(corr.status_counts.unmatched / corr.spans_considered) * 100}%`, background: 'var(--line-strong)' }} />
                      </>
                    )}
                  </div>
                  <div className="legend" style={{ marginTop: 10 }}>
                    <span className="legend-item">
                      <span className="legend-swatch" style={{ background: 'var(--measured)' }} /> correlated{' '}
                      {percent(corr.spans_considered ? corr.status_counts.correlated / corr.spans_considered : 0)}
                    </span>
                    <span className="legend-item">
                      <span className="legend-swatch" style={{ background: 'var(--warn)' }} /> ambiguous{' '}
                      {percent(corr.spans_considered ? corr.status_counts.ambiguous / corr.spans_considered : 0)}
                    </span>
                    <span className="legend-item">
                      <span className="legend-swatch" style={{ background: 'var(--line-strong)' }} /> unmatched{' '}
                      {percent(corr.spans_considered ? corr.status_counts.unmatched / corr.spans_considered : 0)}
                    </span>
                  </div>
                  {Object.keys(corr.basis_counts).length > 0 && (
                    <>
                      <div className="subhead" style={{ marginTop: 16 }}>
                        Winning identity basis
                      </div>
                      <div className="chip-list">
                        {Object.entries(corr.basis_counts)
                          .sort((a, b) => b[1] - a[1])
                          .map(([basis, count]) => (
                            <span className="chip" key={basis}>
                              {basis} <span className="faint">×{count}</span>
                            </span>
                          ))}
                      </div>
                    </>
                  )}
                </div>
              </div>
            )}
          </Panel>

          <Panel
            title="Service ledger"
            eyebrow={`${items.length} ${items.length === 1 ? 'service' : 'services'}`}
            description="Durations are wall-clock span durations. Correlation counts are derived live. Allocated energy sums current stored shares across policies for orientation only — the breakdown below keeps each policy, service and observation window separate."
            flush
          >
            <div className="table-wrap">
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Service</th>
                    <th scope="col" className="is-right">Spans / traces</th>
                    <th scope="col" className="is-right">Errors</th>
                    <th scope="col" className="is-right">p50 / p95</th>
                    <th scope="col">Correlation</th>
                    <th scope="col" className="is-right">Allocated energy (all policies)</th>
                    <th scope="col">Last seen</th>
                    <th scope="col"><span className="sr-only">Open</span></th>
                  </tr>
                </thead>
                <tbody>
                  {items.map((service) => {
                    const totalCorr = service.correlation.correlated + service.correlation.ambiguous + service.correlation.unmatched;
                    return (
                      <tr key={service.service_name}>
                        <td>
                          <a className="cell-main" href={hrefFor('/traces', { service: service.service_name })}>
                            {service.service_name}
                          </a>
                          <span className="cell-sub">
                            {service.service_namespace ? `${service.service_namespace} · ` : ''}
                            {Object.entries(service.identities)
                              .flatMap(([key, values]) => values.map((value) => `${key}=${value}`))
                              .slice(0, 2)
                              .join('  ')}
                          </span>
                        </td>
                        <td className="is-right num is-nowrap">
                          {fmtNumber(service.spans)} <span className="faint">/ {fmtNumber(service.traces)}</span>
                        </td>
                        <td className="is-right num is-nowrap">
                          <span style={{ color: service.errors > 0 ? 'var(--danger)' : 'var(--muted)' }}>
                            {percent(service.error_rate, 2)}
                          </span>
                          <span className="faint"> · {service.errors}</span>
                        </td>
                        <td className="is-right num is-nowrap">
                          {formatDuration(service.p50_duration_ms)} <span className="faint">/ {formatDuration(service.p95_duration_ms)}</span>
                        </td>
                        <td>
                          {totalCorr > 0 ? (
                            <div className="chip-list">
                              <span className="chip" style={{ color: 'var(--measured)', borderColor: 'rgba(74,222,128,0.35)' }} title={`${service.correlation.correlated} correlated spans`}>
                                {fmtNumber(service.correlation.correlated)} corr.
                              </span>
                              {service.correlation.ambiguous > 0 && (
                                <span className="chip" style={{ color: 'var(--warn)', borderColor: 'rgba(251,191,36,0.4)' }} title={`${service.correlation.ambiguous} ambiguous spans`}>
                                  {fmtNumber(service.correlation.ambiguous)} ambig.
                                </span>
                              )}
                              {service.correlation.unmatched > 0 && (
                                <span className="chip" title={`${service.correlation.unmatched} unmatched spans`}>
                                  {fmtNumber(service.correlation.unmatched)} unmat.
                                </span>
                              )}
                            </div>
                          ) : (
                            <span className="faint">—</span>
                          )}
                        </td>
                        <td className="is-right is-nowrap">
                          <span className="num">{service.allocated_joules > 0 ? formatJoules(service.allocated_joules) : '—'}</span>
                          {service.allocated_joules > 0 && (
                            <span className="cell-sub">
                              <EvidenceBadge value="allocated" /> {fmtNumber(service.allocated_spans)} spans
                            </span>
                          )}
                        </td>
                        <td className="num is-nowrap" style={{ fontSize: 12 }}>
                          {formatDateTime(service.last_seen)}
                        </td>
                        <td className="is-right">
                          <a className="btn is-small is-ghost" href={hrefFor('/traces', { service: service.service_name })} aria-label={`View traces for ${service.service_name}`}>
                            Traces <Icon name="arrow" size={14} />
                          </a>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
            <div className="panel-foot">
              <Notice tone="info" tag="Reading tip">
                A high allocated total does not mean a service is inefficient: allocation follows time occupancy inside
                measured windows and the number of spans sharing them. Compare like boundaries and like functional units only.
              </Notice>
            </div>
          </Panel>

          <AllocationBreakdownPanel services={items.map((service) => service.service_name)} />

          <ArchivedAllocationRunsPanel />
        </div>
      )}
    </>
  );
}
