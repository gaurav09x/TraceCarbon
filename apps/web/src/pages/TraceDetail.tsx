import { useMemo, useState, type ReactNode } from 'react';
import { apiSend, errorMessage } from '../api';
import { hrefFor, useHashLocation } from '../router';
import type { AllocationPoliciesResponse, AllocationRun, SpanRecord, TraceDetail, TraceSpanModel } from '../types';
import { PageHead } from '../components/PageHead';
import {
  Badge,
  CodeBlock,
  CopyButton,
  DefinitionList,
  EmptyState,
  ErrorNotice,
  EvidenceBadge,
  Loading,
  Notice,
  Panel,
} from '../components/ui';
import {
  classNames,
  fmtNumber,
  fmtSignificant,
  formatDateTime,
  formatDuration,
  formatJoules,
  percent,
  shortId,
} from '../format';
import { useApi } from '../hooks/useApi';

const SERVICE_COLORS = ['#4ade80', '#38bdf8', '#fbbf24', '#f472b6', '#a78bfa', '#fb923c', '#2dd4bf', '#facc15'];

function CorrBadge({ status }: { status: string }) {
  if (status === 'correlated') return <Badge tone="ok">correlated</Badge>;
  if (status === 'ambiguous') return <Badge tone="warn">ambiguous</Badge>;
  return <Badge tone="muted">unmatched</Badge>;
}

function spanIdentity(span: SpanRecord): string {
  const r = span.resource;
  const parts: string[] = [];
  if (r.container_id) parts.push(`container ${r.container_id}`);
  else if (r.container_name) parts.push(`container ${r.container_name}`);
  if (r.k8s_pod_name) parts.push(`pod ${r.k8s_pod_name}`);
  if (r.host_name ?? r.host_id) parts.push(`host ${r.host_name ?? r.host_id}`);
  if (r.service_instance_id) parts.push(`instance ${r.service_instance_id}`);
  return parts.length > 0 ? parts.join(' · ') : 'service only (no stronger identity)';
}

function depthMap(spans: SpanRecord[]): Map<string, number> {
  const byId = new Map(spans.map((s) => [s.span_id, s]));
  const memo = new Map<string, number>();
  const resolve = (span: SpanRecord, seen: Set<string>): number => {
    const cached = memo.get(span.span_id);
    if (cached !== undefined) return cached;
    if (!span.parent_span_id || seen.has(span.span_id)) return 0;
    const parent = byId.get(span.parent_span_id);
    if (!parent) return 0;
    seen.add(span.span_id);
    const depth = Math.min(8, resolve(parent, seen) + 1);
    memo.set(span.span_id, depth);
    return depth;
  };
  for (const span of spans) resolve(span, new Set());
  return memo;
}

function SpanDetail({ model, serviceColor }: { model: TraceSpanModel; serviceColor: string }) {
  const span = model.span;
  const corr = model.correlation;
  return (
    <div className="stack">
      <div>
        <div className="row" style={{ gap: 8, marginBottom: 6 }}>
          <span className="wf-svc-dot" style={{ background: serviceColor }} aria-hidden="true" />
          <span className="mono" style={{ fontSize: 12, color: 'var(--muted)' }}>
            {span.service_name} · {span.kind}
          </span>
          {span.status_code === 'STATUS_CODE_ERROR' ? <Badge tone="err">error</Badge> : <Badge tone="ok">ok</Badge>}
        </div>
        <h2 style={{ fontSize: 19, fontWeight: 600, letterSpacing: '-0.02em', overflowWrap: 'anywhere' }}>{span.name}</h2>
        <div className="row" style={{ gap: 6, marginTop: 6 }}>
          <span className="mono faint" style={{ fontSize: 11.5 }}>
            span {span.span_id}
          </span>
          <CopyButton value={span.span_id} label="Copy span id" />
        </div>
      </div>

      <div className="facts">
        <div className="fact">
          <div className="fact-label">Duration</div>
          <div className="fact-value is-mono">{formatDuration(span.duration_ms)}</div>
        </div>
        <div className="fact">
          <div className="fact-label">Allocated share</div>
          <div className="fact-value is-mono" style={{ color: model.allocated_joules > 0 ? 'var(--allocated)' : 'var(--muted)' }}>
            {model.allocated_joules > 0 ? formatJoules(model.allocated_joules) : 'none'}
          </div>
        </div>
        <div className="fact">
          <div className="fact-label">Start (UTC)</div>
          <div className="fact-value is-mono" style={{ fontSize: 12 }}>
            {formatDateTime(span.start_time, true)}
          </div>
        </div>
        <div className="fact">
          <div className="fact-label">End (UTC)</div>
          <div className="fact-value is-mono" style={{ fontSize: 12 }}>
            {formatDateTime(span.end_time, true)}
          </div>
        </div>
      </div>

      {model.allocated_joules > 0 && (
        <p className="field-hint">
          {percent(model.allocated_share_of_trace, 1)} of the energy allocated to this trace. <EvidenceBadge value="allocated" />{' '}
          This is a policy share, not a measurement of this span.
        </p>
      )}

      <section aria-label="Correlation">
        <div className="row-between" style={{ marginBottom: 10 }}>
          <h3 className="subhead" style={{ marginBottom: 0 }}>Correlation</h3>
          <CorrBadge status={corr.status} />
        </div>
        <DefinitionList
          items={[
            ['Identity basis', corr.basis ? <span className="mono">{corr.basis}</span> : <span className="faint">none</span>],
            ['Target', <span className="mono" style={{ fontSize: 12 }}>{spanIdentity(span)}</span>],
            ['Reason', corr.reason],
            ...(corr.candidate_observation_ids.length > 0
              ? ([
                  [
                    'Candidates',
                    <span className="mono" style={{ fontSize: 11.5 }}>
                      {corr.candidate_observation_ids.map((id) => shortId(id, 10, 4)).join(', ')}
                    </span>,
                  ],
                ] as Array<[string, ReactNode]>)
              : []),
          ]}
        />
        {corr.warnings.length > 0 && (
          <ul className="bullet-list is-warn" style={{ marginTop: 12 }}>
            {corr.warnings.map((warning, index) => (
              <li key={index}>{warning}</li>
            ))}
          </ul>
        )}
        {corr.matches.length > 0 && (
          <div style={{ marginTop: 14 }}>
            <div className="subhead" style={{ marginBottom: 8 }}>Overlapping observations ({corr.matches.length})</div>
            <div className="table-wrap" tabIndex={0} role="group" aria-label="Overlapping observations" style={{ border: '1px solid var(--line)', borderRadius: 'var(--radius)' }}>
              <table className="table">
                <thead>
                  <tr>
                    <th scope="col">Source</th>
                    <th scope="col">Value</th>
                    <th scope="col">Class</th>
                    <th scope="col" className="is-right">Overlap / window</th>
                  </tr>
                </thead>
                <tbody>
                  {corr.matches.map((match) => (
                    <tr key={match.observation_id}>
                      <td>
                        <span className="cell-strong">{match.source}</span>
                        <span className="cell-sub">{match.measurement_type} · {match.basis}</span>
                      </td>
                      <td className="num" style={{ whiteSpace: 'nowrap' }}>
                        {fmtSignificant(match.value, 5)} {match.unit}
                      </td>
                      <td>
                        <EvidenceBadge value={match.evidence_class} />
                      </td>
                      <td className="is-right num is-nowrap" style={{ fontSize: 12 }}>
                        {fmtNumber(match.overlap_seconds, 2)} s
                        <span className="cell-sub">{percent(match.observation_fraction_in_span_window, 0)} of window</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </section>

      <section aria-label="Allocated shares">
        <h3 className="subhead" style={{ marginBottom: 10 }}>Allocated shares ({model.allocations.length})</h3>
        {model.allocations.length === 0 ? (
          <p className="field-hint">
            No allocated share is stored for this span. Unmatched and ambiguous spans are never allocated; if an
            allocation has not been run for this window yet, run the policy from the page header.
          </p>
        ) : (
          <div className="stack">
            {model.allocations.map((allocation) => (
              <div
                key={allocation.allocation_id}
                style={{
                  border: '1px solid var(--line)',
                  borderLeft: '2px solid var(--allocated)',
                  borderRadius: 'var(--radius)',
                  padding: '12px 14px',
                  background: 'rgba(56,189,248,0.04)',
                }}
              >
                <div className="row-between" style={{ marginBottom: 8 }}>
                  <span className="num" style={{ fontSize: 16, color: 'var(--allocated)' }}>
                    {fmtNumber(allocation.allocated_joules, 3)} J
                  </span>
                  <span className="mono" style={{ fontSize: 11, color: 'var(--muted)' }}>
                    {allocation.policy} · target basis {allocation.target_basis}
                  </span>
                </div>
                <p className="field-hint" style={{ marginBottom: 8 }}>
                  {allocation.basis}
                </p>
                <ul className="bullet-list" style={{ fontSize: 12.5 }}>
                  {allocation.assumptions.map((item, index) => (
                    <li key={`a-${index}`}>{item}</li>
                  ))}
                  {allocation.limitations.map((item, index) => (
                    <li key={`l-${index}`}>{item}</li>
                  ))}
                </ul>
                <details style={{ marginTop: 10 }}>
                  <summary
                    className="mono"
                    style={{ cursor: 'pointer', fontSize: 11, color: 'var(--muted)', minHeight: 32, paddingTop: 6 }}
                  >
                    Policy inputs and quality
                  </summary>
                  <div style={{ marginTop: 8 }} className="stack-sm">
                    <div className="row">
                      <span className="chip">quality: {allocation.quality.grade} (capped at medium)</span>
                      <span className="chip">engine: {allocation.engine_version}</span>
                      {allocation.observation_ids.map((id) => (
                        <span className="chip" key={id}>
                          obs {shortId(id, 10, 4)}
                        </span>
                      ))}
                    </div>
                    {allocation.quality.warnings.length > 0 && (
                      <ul className="bullet-list is-warn" style={{ fontSize: 12.5 }}>
                        {allocation.quality.warnings.map((warning, index) => (
                          <li key={`qw-${index}`}>{warning}</li>
                        ))}
                      </ul>
                    )}
                    {allocation.quality.limitations.length > 0 && (
                      <ul className="bullet-list" style={{ fontSize: 12.5 }}>
                        {allocation.quality.limitations.map((item, index) => (
                          <li key={`ql-${index}`}>{item}</li>
                        ))}
                      </ul>
                    )}
                    <CodeBlock code={JSON.stringify(allocation.inputs, null, 2)} wrap copyLabel="Copy policy inputs" />
                  </div>
                </details>
              </div>
            ))}
          </div>
        )}
      </section>

      <section aria-label="Raw span attributes">
        <details>
          <summary className="mono" style={{ cursor: 'pointer', fontSize: 11, color: 'var(--muted)', minHeight: 36, paddingTop: 8 }}>
            Span attributes ({Object.keys(span.attributes).length}) · resource attributes ({Object.keys(span.resource_attributes).length})
          </summary>
          <div className="stack-sm" style={{ marginTop: 10 }}>
            <CodeBlock code={JSON.stringify(span.attributes, null, 2)} wrap copyLabel="Copy span attributes" />
            <CodeBlock code={JSON.stringify(span.resource_attributes, null, 2)} wrap copyLabel="Copy resource attributes" />
            <p className="field-hint">
              Stored after TraceCarbon&apos;s redaction policy: allow-listed keys only by default, sensitive key patterns
              always dropped, strings truncated at 512 characters.
            </p>
          </div>
        </details>
      </section>
    </div>
  );
}

export function TraceDetailPage({ traceId }: { traceId: string }) {
  const { navigate } = useHashLocation();
  const detail = useApi<TraceDetail>(`/api/v1/traces/${encodeURIComponent(traceId)}`);
  const policyRegistry = useApi<AllocationPoliciesResponse>('/api/v1/allocation-policies');
  // Selection, policy choice and run feedback are tied to the trace id they belong to, so
  // navigating to another trace resets them without an effect that writes state.
  const [selection, setSelection] = useState<{ traceId: string; spanId: string } | null>(null);
  const selectedId = selection?.traceId === traceId ? selection.spanId : null;
  const setSelectedId = (spanId: string) => setSelection({ traceId, spanId });
  const [policySelection, setPolicySelection] = useState<{ traceId: string; policy: string } | null>(null);
  const registry = policyRegistry.data;
  const selectedPolicy =
    (policySelection?.traceId === traceId ? policySelection.policy : null) ?? registry?.default ?? '';
  const [running, setRunning] = useState(false);
  const [message, setMessage] = useState<{ traceId: string; tone: 'ok' | 'danger'; text: string } | null>(null);
  const runMessage = message?.traceId === traceId ? message : null;
  const setRunMessage = (next: { tone: 'ok' | 'danger'; text: string } | null) =>
    setMessage(next === null ? null : { traceId, ...next });

  const data = detail.data;

  const ordered = useMemo(() => {
    if (!data) return [];
    return [...data.spans].sort(
      (a, b) => a.span.start_time.localeCompare(b.span.start_time) || a.span.span_id.localeCompare(b.span.span_id),
    );
  }, [data]);

  const depths = useMemo(() => depthMap(ordered.map((m) => m.span)), [ordered]);
  const colors = useMemo(() => {
    const map = new Map<string, string>();
    if (data) data.services.forEach((name, index) => map.set(name, SERVICE_COLORS[index % SERVICE_COLORS.length]));
    return map;
  }, [data]);

  const bounds = useMemo(() => {
    if (ordered.length === 0) return { min: 0, max: 1, total: 1 };
    const min = Math.min(...ordered.map((m) => new Date(m.span.start_time).getTime()));
    const max = Math.max(...ordered.map((m) => new Date(m.span.end_time).getTime()));
    return { min, max, total: Math.max(1, max - min) };
  }, [ordered]);

  const selected = ordered.find((m) => m.span.span_id === selectedId) ?? ordered.find((m) => m.span.span_id === data?.root.span_id) ?? ordered[0];

  async function runAllocation() {
    setRunning(true);
    setRunMessage(null);
    try {
      const response = await apiSend<{ run: AllocationRun; records_stored: number }>('/api/v1/allocations/run', {
        json: selectedPolicy ? { policy: selectedPolicy } : {},
      });
      const policyLabel = response.run.policy ?? selectedPolicy;
      setRunMessage({
        tone: 'ok',
        text: `Allocation run ${shortId(response.run.run_id, 12, 0)}${policyLabel ? ` (${policyLabel})` : ''} stored ${response.records_stored} shares; conservation ratio ${fmtNumber(response.run.conservation_ratio, 4)}.`,
      });
      detail.reload();
    } catch (error) {
      setRunMessage({ tone: 'danger', text: errorMessage(error) });
    } finally {
      setRunning(false);
    }
  }

  const crumbs = (
    <>
      <a href={hrefFor('/overview')}>Overview</a>
      <span aria-hidden="true">/</span>
      <a href={hrefFor('/traces')}>Traces</a>
      <span aria-hidden="true">/</span>
      <span className="mono">{shortId(traceId, 12, 6)}</span>
    </>
  );

  if (detail.loading && !data) {
    return (
      <>
        <PageHead eyebrow="Trace detail" title="Loading trace…" crumbs={crumbs} />
        <Panel>
          <Loading label="Loading trace detail" />
        </Panel>
      </>
    );
  }

  if (detail.error || !data) {
    return (
      <>
        <PageHead eyebrow="Trace detail" title="Trace unavailable" crumbs={crumbs} />
        <ErrorNotice message={detail.error ?? 'Trace not found.'} requestId={detail.errorRequestId} onRetry={detail.reload} />
        <p className="field-hint" style={{ marginTop: 12 }}>
          <a href={hrefFor('/traces')}>Back to all traces</a>
        </p>
      </>
    );
  }

  const corrTotal = data.span_count;
  const total = bounds.total;

  return (
    <>
      <PageHead
        eyebrow="Trace detail"
        title={data.root.name}
        crumbs={crumbs}
        lede={
          <span>
            Root service <strong style={{ color: 'var(--fg-soft)' }}>{data.root.service_name}</strong> · trace{' '}
            <span className="mono">{data.trace_id}</span>
          </span>
        }
        side={
          <>
            <CopyButton value={data.trace_id} label="Copy trace id" />
            <div className="field">
              <label className="field-label" htmlFor="trace-allocation-policy">
                Allocation policy
              </label>
              <select
                id="trace-allocation-policy"
                className="select"
                value={selectedPolicy}
                onChange={(event) => setPolicySelection({ traceId, policy: event.target.value })}
                disabled={running || !registry}
              >
                {!registry && (
                  <option value="">{policyRegistry.error ? 'Policies unavailable' : 'Loading policies…'}</option>
                )}
                {registry?.policies.map((policy) => (
                  <option key={policy.id} value={policy.id} title={policy.description}>
                    {policy.title} · {policy.id}
                  </option>
                ))}
              </select>
            </div>
            <button type="button" className="btn" onClick={() => void runAllocation()} disabled={running}>
              {running ? 'Running allocation…' : 'Run allocation policy'}
            </button>
            <a className="btn is-primary" href={hrefFor('/sci')}>
              Open SCI workspace
            </a>
          </>
        }
      />

      {runMessage && (
        <div style={{ marginBottom: 16 }}>
          <Notice tone={runMessage.tone} tag={runMessage.tone === 'ok' ? 'Allocation' : 'Error'}>
            {runMessage.text}
          </Notice>
        </div>
      )}

      <div className="trace-tiles">
        <div className="trace-tile">
          <div className="kpi-label">Spans</div>
          <div className="kpi-value">{fmtNumber(data.span_count)}</div>
        </div>
        <div className="trace-tile">
          <div className="kpi-label">Services</div>
          <div className="kpi-value">{data.services.length}</div>
        </div>
        <div className="trace-tile">
          <div className="kpi-label">Correlation</div>
          <div className="kpi-value" style={{ fontSize: 19, lineHeight: 1.6 }}>
            <span style={{ color: 'var(--measured)' }}>{data.correlation_totals.correlated}</span>
            <span className="faint"> / </span>
            <span style={{ color: 'var(--warn)' }}>{data.correlation_totals.ambiguous}</span>
            <span className="faint"> / </span>
            <span style={{ color: 'var(--muted)' }}>{data.correlation_totals.unmatched}</span>
          </div>
          <div className="kpi-hint">correlated / ambiguous / unmatched of {corrTotal}</div>
        </div>
        <div className="trace-tile">
          <div className="kpi-label">Allocated energy</div>
          <div className="kpi-value" style={{ color: data.allocated_joules_total > 0 ? 'var(--allocated)' : 'var(--fg)' }}>
            {fmtNumber(data.allocated_joules_total, 2)}
            <span className="kpi-unit">J</span>
          </div>
          <div className="kpi-hint">
            <EvidenceBadge value="allocated" /> share of observations, not a measurement
          </div>
        </div>
      </div>

      {data.allocated_joules_total > 0 && (
        <div style={{ marginBottom: 18 }}>
          <Notice tone="info" tag="Allocated, not measured">
            {data.allocated_note}
          </Notice>
        </div>
      )}

      <div className="grid grid-main-side">
        <Panel
          title="Span waterfall"
          eyebrow="Wall-clock timeline"
          description="Select a span to inspect its identity, correlation and allocated share. Bar colour identifies the service; an error span carries a red outline."
          flush
        >
          <div className="waterfall-head" aria-hidden="true">
            <span>Span</span>
            <span>Timeline · {formatDuration(total)}</span>
            <span style={{ textAlign: 'right' }}>Duration</span>
            <span style={{ textAlign: 'right' }}>Allocated</span>
          </div>
          <div role="group" aria-label="Spans in this trace">
            {ordered.map((model) => {
              const span = model.span;
              const start = new Date(span.start_time).getTime();
              const left = ((start - bounds.min) / total) * 100;
              const width = Math.max(0.8, (span.duration_ms / total) * 100);
              const color = colors.get(span.service_name) ?? '#94a3b8';
              const depth = depths.get(span.span_id) ?? 0;
              const isSelected = selected?.span.span_id === span.span_id;
              const isError = span.status_code === 'STATUS_CODE_ERROR';
              return (
                <button
                  key={span.span_id}
                  type="button"
                  className={classNames('waterfall-row', isSelected && 'is-selected')}
                  aria-pressed={isSelected}
                  onClick={() => setSelectedId(span.span_id)}
                >
                  <span className="wf-name" style={{ paddingLeft: depth * 14 }}>
                    <span className="wf-title" title={span.name}>
                      {span.name}
                    </span>
                    <span className="wf-sub">
                      <span className="wf-svc-dot" style={{ background: color }} aria-hidden="true" />
                      {span.service_name} · {span.span_id.slice(0, 8)}
                      {isError ? ' · error' : ''}
                    </span>
                  </span>
                  <span className="wf-track" aria-hidden="true">
                    <span
                      className={classNames('wf-bar', isError && 'is-error')}
                      style={{ left: `${Math.min(99.4, left)}%`, width: `${Math.min(100 - Math.min(99.4, left), width)}%`, background: color }}
                    />
                  </span>
                  <span className="wf-duration">{formatDuration(span.duration_ms)}</span>
                  <span className="wf-energy" style={{ color: model.allocated_joules > 0 ? 'var(--allocated)' : 'var(--faint)' }}>
                    {model.allocated_joules > 0 ? `${fmtNumber(model.allocated_joules, 2)} J` : '—'}
                  </span>
                </button>
              );
            })}
          </div>
          <div className="wf-axis" aria-hidden="true">
            <span />
            <span className="wf-axis-ticks">
              <span>0</span>
              <span>{formatDuration(total / 4)}</span>
              <span>{formatDuration(total / 2)}</span>
              <span>{formatDuration((total * 3) / 4)}</span>
              <span>{formatDuration(total)}</span>
            </span>
            <span />
            <span />
          </div>
          <div className="panel-foot">
            <div className="row" style={{ gap: 14 }}>
              {data.services.map((name) => (
                <span key={name} className="legend-item" style={{ fontFamily: 'var(--font-mono)', fontSize: 11, color: 'var(--muted)' }}>
                  <span className="legend-swatch" style={{ background: colors.get(name) }} aria-hidden="true" />
                  {name}
                </span>
              ))}
            </div>
          </div>
        </Panel>

        <div className="span-detail">
          {selected ? (
            <section className="panel" aria-label="Selected span detail">
              <div className="panel-body">
                <SpanDetail model={selected} serviceColor={colors.get(selected.span.service_name) ?? '#94a3b8'} />
              </div>
            </section>
          ) : (
            <Panel title="Span detail">
              <EmptyState title="Select a span in the waterfall" />
            </Panel>
          )}
        </div>
      </div>

      <p className="field-hint" style={{ marginTop: 14 }}>
        Correlation is recomputed from stored spans and observations. Allocated shares are stored policy outputs; a
        freshly ingested trace needs <span className="mono">Run allocation policy</span> before shares appear.
        <button type="button" className="link-button" style={{ marginLeft: 8 }} onClick={() => navigate('/traces')}>
          Back to traces
        </button>
      </p>
    </>
  );
}
