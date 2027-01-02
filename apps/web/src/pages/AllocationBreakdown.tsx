import { useMemo, useState, type FormEvent } from 'react';
import type {
  AllocationBreakdownService,
  AllocationByServiceResponse,
  AllocationPoliciesResponse,
  AllocationPolicyProvenance,
} from '../types';
import { Badge, EmptyState, ErrorNotice, EvidenceBadge, Loading, Notice, Panel } from '../components/ui';
import {
  fmtNumber,
  fmtSignificant,
  formatDateTime,
  formatKwh,
  fromUtcInput,
  percent,
  shortId,
} from '../format';
import { useApi } from '../hooks/useApi';

interface Filters {
  start: string;
  end: string;
  service: string;
  policy: string;
}

const EMPTY_FILTERS: Filters = { start: '', end: '', service: '', policy: '' };

function energy(value: number): string {
  return `${fmtSignificant(value, 5)} J`;
}

function ServiceBreakdown({
  item,
  provenance,
}: {
  item: AllocationBreakdownService;
  provenance: AllocationPolicyProvenance | undefined;
}) {
  const assumptions = provenance?.assumptions ?? item.assumptions;
  const limitations = provenance?.limitations ?? item.limitations;
  const parameters = Object.entries(item.policy_parameters ?? {});
  return (
    <article className="breakdown-item" aria-label={`${item.service_name} allocation under ${item.policy}`}>
      <div className="row-between breakdown-head">
        <div>
          <h4 className="breakdown-name">{item.service_name}</h4>
          <span className="cell-sub">
            {item.policy} · v{item.policy_version ?? '—'} · {fmtNumber(item.spans)} spans · {fmtNumber(item.traces)} traces ·{' '}
            {fmtNumber(item.allocations)} shares
            {item.incomplete_windows > 0
              ? ` · ${item.incomplete_windows} incomplete window${item.incomplete_windows === 1 ? '' : 's'}`
              : ''}
          </span>
        </div>
        <div style={{ textAlign: 'right' }}>
          <div className="num" style={{ color: 'var(--allocated)' }}>
            {energy(item.allocated_joules)} <EvidenceBadge value="allocated" title="A policy share of an observation, never a measurement." />
          </div>
          <span className="cell-sub">{formatKwh(item.allocated_joules)}</span>
        </div>
      </div>

      {parameters.length > 0 && (
        <div className="chip-list" style={{ marginTop: 8 }}>
          {parameters.map(([name, value]) => (
            <span className="chip" key={name}>
              {name} <span className="faint">= {String(value)}</span>
            </span>
          ))}
        </div>
      )}

      <div
        className="table-wrap"
        tabIndex={0}
        role="group"
        aria-label={`Observation windows for ${item.service_name} under ${item.policy}`}
        style={{ marginTop: 10 }}
      >
        <table className="table is-compact">
          <caption className="sr-only">Observation windows for {item.service_name} under {item.policy}</caption>
          <thead>
            <tr>
              <th scope="col">Observation window (UTC)</th>
              <th scope="col">Observation</th>
              <th scope="col" className="is-right">Allocated</th>
              <th scope="col" className="is-right">Share of observation</th>
              <th scope="col" className="is-right">Unattributed</th>
              <th scope="col" className="is-right">Coverage</th>
              <th scope="col" className="is-right">Spans / traces</th>
              <th scope="col">Quality</th>
            </tr>
          </thead>
          <tbody>
            {item.windows.map((w) => (
              <tr key={w.observation_id}>
                <td className="num" style={{ fontSize: 12, whiteSpace: 'nowrap' }}>
                  {formatDateTime(w.window_start, true)}
                  <span className="cell-sub">→ {formatDateTime(w.window_end, true)}</span>
                </td>
                <td>
                  <span className="mono" style={{ fontSize: 11.5 }}>
                    {shortId(w.observation_id, 10, 4)}
                  </span>
                  <span className="cell-sub">
                    {w.observation_source}
                    {w.observation_evidence_class && (
                      <>
                        {' · '}
                        <EvidenceBadge value={w.observation_evidence_class} />
                      </>
                    )}
                  </span>
                </td>
                <td className="is-right num is-nowrap">
                  {energy(w.allocated_joules)}
                  <span className="cell-sub">{formatKwh(w.allocated_joules)}</span>
                </td>
                <td className="is-right num is-nowrap">{percent(w.share_fraction_of_observation, 1)}</td>
                <td className="is-right num is-nowrap">
                  {w.unattributed_joules > 0 ? (
                    <span style={{ color: 'var(--warn)' }}>{energy(w.unattributed_joules)}</span>
                  ) : (
                    <span className="faint">—</span>
                  )}
                </td>
                <td className="is-right is-nowrap">
                  <span className="num">{percent(w.conservation_ratio, 1)}</span>
                  <span className="cell-sub">
                    {w.fully_attributed ? (
                      <Badge tone="ok">fully attributed</Badge>
                    ) : (
                      <Badge tone="warn">incomplete</Badge>
                    )}
                  </span>
                </td>
                <td className="is-right num is-nowrap">
                  {fmtNumber(w.spans)} <span className="faint">/ {fmtNumber(w.traces)}</span>
                  <span className="cell-sub">{w.target_bases.join(', ') || '—'}</span>
                </td>
                <td className="is-nowrap" style={{ fontSize: 12 }}>
                  {w.quality_grades.length > 0 ? w.quality_grades.join(', ') : '—'}
                  <span className="cell-sub">{shortId(w.run_ids[0], 10, 4)}{w.run_ids.length > 1 ? ` +${w.run_ids.length - 1}` : ''}</span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>

      {(assumptions.length > 0 || limitations.length > 0) && (
        <details className="breakdown-details">
          <summary>Policy assumptions and limitations</summary>
          <div className="grid grid-2" style={{ marginTop: 10 }}>
            <div>
              <div className="adapter-block-label">Assumptions</div>
              {assumptions.length > 0 ? (
                <ul className="bullet-list is-accent">
                  {assumptions.map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              ) : (
                <p className="field-hint">None recorded.</p>
              )}
            </div>
            <div>
              <div className="adapter-block-label">Limitations</div>
              {limitations.length > 0 ? (
                <ul className="bullet-list">
                  {limitations.map((item, index) => (
                    <li key={index}>{item}</li>
                  ))}
                </ul>
              ) : (
                <p className="field-hint">None recorded.</p>
              )}
            </div>
          </div>
        </details>
      )}
    </article>
  );
}

export function AllocationBreakdownPanel({ services }: { services: string[] }) {
  const policies = useApi<AllocationPoliciesResponse>('/api/v1/allocation-policies');
  const [draft, setDraft] = useState<Filters>(EMPTY_FILTERS);
  const [applied, setApplied] = useState<Filters>(EMPTY_FILTERS);
  const [formError, setFormError] = useState<string | null>(null);

  const params = new URLSearchParams();
  const startIso = fromUtcInput(applied.start);
  const endIso = fromUtcInput(applied.end);
  if (startIso) params.set('start', startIso);
  if (endIso) params.set('end', endIso);
  if (applied.service) params.set('service', applied.service);
  if (applied.policy) params.set('policy', applied.policy);
  const query = params.toString();
  const breakdown = useApi<AllocationByServiceResponse>(
    `/api/v1/allocations/by-service${query ? `?${query}` : ''}`,
  );
  const data = breakdown.data;

  const grouped = useMemo(() => {
    const map = new Map<string, AllocationBreakdownService[]>();
    for (const item of data?.services ?? []) {
      const list = map.get(item.policy) ?? [];
      list.push(item);
      map.set(item.policy, list);
    }
    return [...map.entries()];
  }, [data]);

  const provenanceByPolicy = useMemo(() => {
    const map = new Map<string, AllocationPolicyProvenance>();
    for (const entry of data?.policies ?? []) map.set(entry.policy, entry);
    return map;
  }, [data]);

  function apply(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const start = fromUtcInput(draft.start);
    const end = fromUtcInput(draft.end);
    if (draft.start && !start) {
      setFormError('Window start is not a valid date and time.');
      return;
    }
    if (draft.end && !end) {
      setFormError('Window end is not a valid date and time.');
      return;
    }
    if (Boolean(draft.start) !== Boolean(draft.end)) {
      setFormError('Enter both a window start and a window end, or leave both empty.');
      return;
    }
    if (start && end && new Date(end).getTime() <= new Date(start).getTime()) {
      setFormError('The window end must be later than the window start.');
      return;
    }
    setFormError(null);
    setApplied(draft);
  }

  function clear() {
    setDraft(EMPTY_FILTERS);
    setApplied(EMPTY_FILTERS);
    setFormError(null);
  }

  const scope = data?.scope;
  const scopeBits: string[] = [];
  if (scope?.start || scope?.end) {
    scopeBits.push(`observations overlapping ${scope.start ? formatDateTime(scope.start) : 'the beginning'} → ${scope.end ? formatDateTime(scope.end) : 'now'} (full observation windows kept)`);
  }
  if (scope?.service_name) scopeBits.push(`service ${scope.service_name}`);
  if (scope?.policy) scopeBits.push(`policy ${scope.policy}`);

  return (
    <Panel
      title="Allocation by service and window"
      eyebrow="Read-only · current shares only"
      description="Current stored shares and unattributed slices, grouped by service, policy and observation window. Policy totals are reported separately and never added together; run history is not summed."
      flush
    >
      <form className="filter-bar" onSubmit={apply} aria-label="Filter allocation breakdown" noValidate>
        <div className="field is-date">
          <label className="field-label" htmlFor="breakdown-start">
            Window start <span className="opt">UTC</span>
          </label>
          <input
            id="breakdown-start"
            className="input"
            type="datetime-local"
            value={draft.start}
            onChange={(event) => setDraft({ ...draft, start: event.target.value })}
          />
        </div>
        <div className="field is-date">
          <label className="field-label" htmlFor="breakdown-end">
            Window end <span className="opt">UTC</span>
          </label>
          <input
            id="breakdown-end"
            className="input"
            type="datetime-local"
            value={draft.end}
            onChange={(event) => setDraft({ ...draft, end: event.target.value })}
          />
        </div>
        <div className="field">
          <label className="field-label" htmlFor="breakdown-service">
            Service
          </label>
          <select
            id="breakdown-service"
            className="select"
            value={draft.service}
            onChange={(event) => setDraft({ ...draft, service: event.target.value })}
          >
            <option value="">All services</option>
            {services.map((name) => (
              <option key={name} value={name}>
                {name}
              </option>
            ))}
            {draft.service && !services.includes(draft.service) && <option value={draft.service}>{draft.service}</option>}
          </select>
        </div>
        <div className="field">
          <label className="field-label" htmlFor="breakdown-policy">
            Policy
          </label>
          <select
            id="breakdown-policy"
            className="select"
            value={draft.policy}
            onChange={(event) => setDraft({ ...draft, policy: event.target.value })}
          >
            <option value="">All policies</option>
            {policies.data?.policies.map((policy) => (
              <option key={policy.id} value={policy.id}>
                {policy.title} · {policy.id}
              </option>
            ))}
            {draft.policy &&
              !policies.data?.policies.some((policy) => policy.id === draft.policy) && (
                <option value={draft.policy}>{draft.policy}</option>
              )}
          </select>
        </div>
        <div className="row" style={{ gap: 8 }}>
          <button type="submit" className="btn is-small">
            Apply filters
          </button>
          <button type="button" className="btn is-small is-ghost" onClick={clear}>
            Clear
          </button>
        </div>
      </form>

      {formError && (
        <div className="panel-body" style={{ paddingBottom: 0 }}>
          <Notice tone="danger" tag="Filters">
            {formError}
          </Notice>
        </div>
      )}

      <div className="panel-body stack">
        {scopeBits.length > 0 && (
          <p className="field-hint" style={{ marginTop: 0 }}>
            Scope: {scopeBits.join(' · ')}.
          </p>
        )}

        {breakdown.loading && !data && <Loading label="Loading allocation breakdown" />}
        {breakdown.error && <ErrorNotice message={breakdown.error} requestId={breakdown.errorRequestId} onRetry={breakdown.reload} />}

        {data && (
          <>
            {data.mixed_policies && (
              <Notice tone="warn" tag="Mixed policies">
                Current shares were produced by more than one policy. Each policy&apos;s totals are listed separately
                and are never added together.
              </Notice>
            )}

            {data.totals_by_policy.length === 0 && data.unallocated_observations.length === 0 ? (
              <EmptyState title="No allocation shares in this scope">
                Run an allocation policy from a trace or with <span className="mono">tracecarbon allocate</span>, or
                widen the filters.
              </EmptyState>
            ) : (
              <>
                {data.totals_by_policy.length > 0 && (
                  <section aria-labelledby="breakdown-totals">
                    <h3 id="breakdown-totals" className="subhead">
                      Totals by policy · never combined
                    </h3>
                    <div className="table-wrap" tabIndex={0} role="group" aria-label="Allocation totals by policy">
                      <table className="table is-compact">
                        <caption className="sr-only">Allocation totals by policy</caption>
                        <thead>
                          <tr>
                            <th scope="col">Policy</th>
                            <th scope="col" className="is-right">Allocated</th>
                            <th scope="col" className="is-right">Unattributed</th>
                            <th scope="col" className="is-right">Matched observation energy</th>
                            <th scope="col" className="is-right">Coverage</th>
                            <th scope="col" className="is-right">Services / spans</th>
                            <th scope="col" className="is-right">Windows</th>
                          </tr>
                        </thead>
                        <tbody>
                          {data.totals_by_policy.map((total) => (
                            <tr key={total.policy}>
                              <td>
                                <span className="cell-main mono" style={{ fontSize: 12.5 }}>
                                  {total.policy}
                                </span>
                                <span className="cell-sub">
                                  v{total.policy_version ?? '—'} · {total.basis ?? 'basis not recorded'}
                                </span>
                              </td>
                              <td className="is-right is-nowrap">
                                <span className="num" style={{ color: 'var(--allocated)' }}>
                                  {energy(total.allocated_joules)}
                                </span>
                                <span className="cell-sub">
                                  {formatKwh(total.allocated_joules)} · <EvidenceBadge value="allocated" />
                                </span>
                              </td>
                              <td className="is-right is-nowrap">
                                <span className="num">{energy(total.unattributed_joules)}</span>
                                <span className="cell-sub">{formatKwh(total.unattributed_joules)}</span>
                              </td>
                              <td className="is-right is-nowrap">
                                <span className="num">{energy(total.matched_observation_joules)}</span>
                                <span className="cell-sub">{formatKwh(total.matched_observation_joules)}</span>
                              </td>
                              <td className="is-right num is-nowrap">{percent(total.conservation_ratio, 1)}</td>
                              <td className="is-right num is-nowrap">
                                {fmtNumber(total.services)} <span className="faint">/ {fmtNumber(total.spans)}</span>
                              </td>
                              <td className="is-right num is-nowrap">
                                {fmtNumber(total.windows)}
                                {total.incomplete_windows > 0 && (
                                  <span className="cell-sub">{total.incomplete_windows} incomplete</span>
                                )}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>
                )}

                {grouped.map(([policyId, items]) => (
                  <section key={policyId} aria-labelledby={`breakdown-services-${policyId}`}>
                    <h3 id={`breakdown-services-${policyId}`} className="subhead">
                      Services under {policyId}
                    </h3>
                    <div className="stack">
                      {items.map((item) => (
                        <ServiceBreakdown
                          key={`${item.service_name}-${item.policy}`}
                          item={item}
                          provenance={provenanceByPolicy.get(item.policy)}
                        />
                      ))}
                    </div>
                  </section>
                ))}

                {data.unattributed.length > 0 && (
                  <section aria-labelledby="breakdown-unattributed">
                    <h3 id="breakdown-unattributed" className="subhead">
                      Unattributed energy · held at the observation level
                    </h3>
                    <div className="table-wrap" tabIndex={0} role="group" aria-label="Unattributed energy by observation">
                      <table className="table is-compact">
                        <thead>
                          <tr>
                            <th scope="col">Observation window (UTC)</th>
                            <th scope="col">Observation</th>
                            <th scope="col">Observation service label</th>
                            <th scope="col" className="is-right">Unattributed</th>
                            <th scope="col" className="is-right">Observation allocated total</th>
                            <th scope="col">Policy</th>
                          </tr>
                        </thead>
                        <tbody>
                          {data.unattributed.map((row) => (
                            <tr key={`${row.observation_id}-${row.policy}`}>
                              <td className="num" style={{ fontSize: 12, whiteSpace: 'nowrap' }}>
                                {formatDateTime(row.window_start, true)}
                                <span className="cell-sub">→ {formatDateTime(row.window_end, true)}</span>
                              </td>
                              <td className="mono" style={{ fontSize: 11.5 }}>
                                {shortId(row.observation_id, 10, 4)}
                              </td>
                              <td>{row.service_name}</td>
                              <td className="is-right is-nowrap">
                                <span className="num" style={{ color: 'var(--warn)' }}>
                                  {energy(row.unattributed_joules)}
                                </span>
                                <span className="cell-sub">{formatKwh(row.unattributed_joules)}</span>
                              </td>
                              <td className="is-right is-nowrap">
                                <span className="num">{energy(row.observation_allocated_joules_total)}</span>
                                <span className="cell-sub">of {energy(row.observation_energy_joules)} observation</span>
                              </td>
                              <td className="mono" style={{ fontSize: 11.5 }}>
                                {row.policy} · v{row.policy_version ?? '—'}
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>
                )}

                {data.unallocated_observations.length > 0 && (
                  <section aria-labelledby="breakdown-unallocated">
                    <h3 id="breakdown-unallocated" className="subhead">
                      Unallocated observations · allocatable energy with no current shares
                    </h3>
                    <div className="table-wrap" tabIndex={0} role="group" aria-label="Unallocated observations">
                      <table className="table is-compact">
                        <thead>
                          <tr>
                            <th scope="col">Observation window (UTC)</th>
                            <th scope="col">Observation</th>
                            <th scope="col">Service label</th>
                            <th scope="col">Source</th>
                            <th scope="col">Obs. class</th>
                            <th scope="col" className="is-right">Energy</th>
                            <th scope="col">Why it is listed</th>
                          </tr>
                        </thead>
                        <tbody>
                          {data.unallocated_observations.map((row) => (
                            <tr key={row.observation_id}>
                              <td className="num" style={{ fontSize: 12, whiteSpace: 'nowrap' }}>
                                {formatDateTime(row.window_start, true)}
                                <span className="cell-sub">→ {formatDateTime(row.window_end, true)}</span>
                              </td>
                              <td className="mono" style={{ fontSize: 11.5 }}>
                                {shortId(row.observation_id, 10, 4)}
                              </td>
                              <td>{row.service_name}</td>
                              <td>{row.source}</td>
                              <td>
                                {row.observation_evidence_class ? (
                                  <EvidenceBadge value={row.observation_evidence_class} />
                                ) : (
                                  '—'
                                )}
                              </td>
                              <td className="is-right num is-nowrap">{energy(row.observation_energy_joules)}</td>
                              <td style={{ fontSize: 12, minWidth: 220 }}>{row.reason}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </section>
                )}
              </>
            )}
          </>
        )}
      </div>

      <div className="panel-foot">
        <Notice tone="info" tag="Reading rule">
          {data?.note ??
            'Shares are policy results, not measurements. Totals are reported per policy and never summed across policies. Unattributed energy belongs to an observation window, not to a service.'}
        </Notice>
      </div>
    </Panel>
  );
}
