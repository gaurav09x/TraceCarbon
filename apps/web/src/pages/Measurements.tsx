import { useCallback, useEffect, useMemo, useRef, useState, type FormEvent } from 'react';
import { hrefFor, useHashLocation } from '../router';
import type { MeasurementDetail, MeasurementsResponse } from '../types';
import { PageHead } from '../components/PageHead';
import {
  Badge,
  CodeBlock,
  CopyButton,
  DefinitionList,
  EmptyState,
  ErrorNotice,
  EvidenceBadge,
  Icon,
  Loading,
  Notice,
  Pagination,
  Panel,
} from '../components/ui';
import {
  fmtNumber,
  fmtSignificant,
  formatDateTime,
  prettyLabel,
  prettyMethod,
  shortId,
  targetLabel,
} from '../format';
import { useApi } from '../hooks/useApi';

const PAGE_SIZES = [25, 50, 100];
const EVIDENCE_OPTIONS = ['measured', 'estimated', 'allocated', 'synthetic'];
const TYPE_OPTIONS = ['energy', 'power', 'carbon_emissions', 'carbon_intensity'];

function buildPath(q: URLSearchParams): string {
  const params = new URLSearchParams();
  const source = q.get('source');
  const service = q.get('service');
  const host = q.get('host');
  const containerId = q.get('container_id');
  const evidence = q.get('evidence_class');
  const type = q.get('measurement_type');
  const limit = Number(q.get('limit') ?? '25');
  const offset = Number(q.get('offset') ?? '0');
  if (source) params.set('source', source);
  if (service) params.set('service', service);
  if (host) params.set('host', host);
  if (containerId) params.set('container_id', containerId);
  if (evidence) params.set('evidence_class', evidence);
  if (type) params.set('measurement_type', type);
  params.set('limit', String(PAGE_SIZES.includes(limit) ? limit : 25));
  params.set('offset', String(Number.isFinite(offset) && offset > 0 ? Math.floor(offset) : 0));
  return `/api/v1/measurements?${params.toString()}`;
}

function ObservationDetail({ id, onClose }: { id: string; onClose: () => void }) {
  const detail = useApi<MeasurementDetail>(`/api/v1/measurements/${encodeURIComponent(id)}`);
  const obs = detail.data;
  const closeButtonRef = useRef<HTMLButtonElement>(null);
  const hasFocusedRef = useRef(false);

  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  useEffect(() => {
    if (!obs || hasFocusedRef.current) return;
    hasFocusedRef.current = true;
    closeButtonRef.current?.focus();
  }, [obs]);

  if (detail.loading && !obs) {
    return (
      <Panel title="Observation detail">
        <Loading label="Loading observation detail" />
      </Panel>
    );
  }
  if (detail.error || !obs) {
    return (
      <Panel title="Observation detail">
        <ErrorNotice message={detail.error ?? 'Observation unavailable.'} requestId={detail.errorRequestId} onRetry={detail.reload} />
      </Panel>
    );
  }

  const isSynthetic = obs.evidence_class === 'synthetic';
  const identityEntries = Object.entries(obs.target).filter(([, value]) => value !== null && value !== undefined && value !== '');
  const coverage = obs.coverage;
  const correlation = obs.correlation;

  return (
    <section className="panel detail-drawer" aria-label="Observation detail">
      <div className="detail-head">
        <div style={{ minWidth: 0 }}>
          <div className="row" style={{ gap: 8, marginBottom: 8 }}>
            <EvidenceBadge value={obs.evidence_class} />
            <Badge>{prettyLabel(obs.measurement_type)}</Badge>
            <span className="mono faint" style={{ fontSize: 11 }}>
              adapter {obs.adapter}
            </span>
          </div>
          <h2 className="detail-title">{obs.source}</h2>
          <div className="row" style={{ gap: 6, marginTop: 6 }}>
            <span className="mono faint" style={{ fontSize: 11.5 }}>
              observation {obs.observation_id}
            </span>
            <CopyButton value={obs.observation_id} label="Copy observation id" />
          </div>
        </div>
        <button ref={closeButtonRef} type="button" className="btn is-small is-ghost" onClick={onClose}>
          <Icon name="close" size={14} /> Close detail
        </button>
      </div>

      <div className="panel-body stack">
        {isSynthetic && (
          <Notice tone="synthetic" tag="Synthetic fixture">
            This observation was generated for demonstration. It is not a measurement of any real system and must not be
            used in a real disclosure.
          </Notice>
        )}

        {(coverage || correlation) && (
          <div className="detail-grid">
            {coverage && (
              <div>
                <h3 className="subhead">Coverage · same source, type and target</h3>
                {coverage.missing_intervals_total === 0 ? (
                  <Notice tone="ok" tag="No internal gaps">
                    Every stored window of this series is covered between{' '}
                    <span className="mono">{formatDateTime(coverage.series_start, true)}</span> and{' '}
                    <span className="mono">{formatDateTime(coverage.series_end, true)}</span>.
                  </Notice>
                ) : (
                  <Notice
                    tone="warn"
                    tag={`${coverage.missing_intervals_total} missing interval${coverage.missing_intervals_total === 1 ? '' : 's'}`}
                  >
                    {fmtNumber(coverage.missing_seconds, 1)} s between stored windows of this series have no observation.
                  </Notice>
                )}
                <div className="facts" style={{ marginTop: 10 }}>
                  <div className="fact">
                    <div className="fact-label">Series windows</div>
                    <div className="fact-value num">{coverage.series_observations}</div>
                  </div>
                  <div className="fact">
                    <div className="fact-label">Covered</div>
                    <div className="fact-value num">{fmtNumber(coverage.covered_seconds, 1)} s</div>
                  </div>
                  <div className="fact">
                    <div className="fact-label">Missing between windows</div>
                    <div className="fact-value num">{fmtNumber(coverage.missing_seconds, 1)} s</div>
                  </div>
                  <div className="fact">
                    <div className="fact-label">Coverage ratio</div>
                    <div className="fact-value num">{(coverage.coverage_ratio * 100).toFixed(1)}%</div>
                  </div>
                </div>
                {coverage.missing_intervals.length > 0 && (
                  <ul className="bullet-list is-warn" style={{ marginTop: 10 }} aria-label="Missing intervals">
                    {coverage.missing_intervals.slice(0, 5).map((gap) => (
                      <li key={`${gap.start}-${gap.end}`}>
                        <span className="mono" style={{ fontSize: 12 }}>
                          {formatDateTime(gap.start, true)} → {formatDateTime(gap.end, true)}
                        </span>{' '}
                        · {fmtNumber(gap.duration_seconds, 1)} s uncovered
                      </li>
                    ))}
                  </ul>
                )}
                {(coverage.missing_intervals_truncated || coverage.missing_intervals.length > 5) && (
                  <p className="field-hint" style={{ marginTop: 6 }}>
                    Showing 5 of {coverage.missing_intervals_total} missing intervals.
                  </p>
                )}
                <p className="field-hint" style={{ marginTop: 8 }}>
                  {coverage.note}
                </p>
              </div>
            )}

            {correlation && (
              <div>
                <h3 className="subhead">Correlated traces · derived on demand</h3>
                {correlation.traces_total === 0 ? (
                  <p className="field-hint">
                    No stored trace currently correlates with this observation under the correlation rules (strongest
                    shared identity tier, half-open time overlap, no competing observation).
                  </p>
                ) : (
                  <>
                    <p className="field-hint" style={{ marginBottom: 8 }}>
                      <span className="num">{correlation.correlated_spans}</span> span
                      {correlation.correlated_spans === 1 ? '' : 's'} in{' '}
                      <span className="num">{correlation.traces_total}</span> trace
                      {correlation.traces_total === 1 ? '' : 's'} correlate with this observation
                      {correlation.ambiguous_spans > 0
                        ? `; ${correlation.ambiguous_spans} more span${correlation.ambiguous_spans === 1 ? ' is' : 's are'} ambiguous with it as a candidate`
                        : ''}
                      .
                    </p>
                    <ul className="list-reset" aria-label="Correlated traces">
                      {correlation.traces.slice(0, 8).map((trace) => (
                        <li
                          key={trace.trace_id}
                          style={{ padding: '7px 0', borderBottom: '1px solid var(--line)' }}
                        >
                          <a
                            className="cell-main"
                            href={hrefFor(`/traces/${encodeURIComponent(trace.trace_id)}`)}
                          >
                            {trace.root_name}
                          </a>
                          <span className="cell-sub">
                            {trace.root_service} · {formatDateTime(trace.start_time, true)} · {trace.span_count} spans ·{' '}
                            {trace.correlated_spans} correlated
                          </span>
                        </li>
                      ))}
                    </ul>
                    {correlation.traces_total > Math.min(correlation.traces.length, 8) && (
                      <p className="field-hint" style={{ marginTop: 6 }}>
                        Showing the {Math.min(correlation.traces.length, 8)} most recent of {correlation.traces_total}
                        {correlation.traces_truncated ? ' (the API returns up to 20 per observation)' : ''}.
                      </p>
                    )}
                  </>
                )}
                <p className="field-hint" style={{ marginTop: 8 }}>
                  {correlation.note}
                </p>
              </div>
            )}
          </div>
        )}

        <div className="detail-grid">
          <div>
            <h3 className="subhead">Reported quantity</h3>
            <DefinitionList
              items={[
                ['Reported value', <span className="num">{fmtSignificant(obs.value, 6)} {obs.unit}</span>],
                [
                  'Normalised',
                  <span className="num">
                    {fmtSignificant(obs.normalized_value, 6)} {obs.normalized_unit}
                  </span>,
                ],
                ['Window start (UTC)', <span className="mono" style={{ fontSize: 12 }}>{formatDateTime(obs.period_start, true)}</span>],
                ['Window end (UTC)', <span className="mono" style={{ fontSize: 12 }}>{formatDateTime(obs.period_end, true)}</span>],
                [
                  'Window',
                  <span className="num">
                    {fmtNumber((new Date(obs.period_end).getTime() - new Date(obs.period_start).getTime()) / 1000, 3)} s
                  </span>,
                ],
                ['Sampled at', <span className="mono" style={{ fontSize: 12 }}>{formatDateTime(obs.sampled_at, true)}</span>],
              ]}
            />
          </div>

          <div>
            <h3 className="subhead">Derived scalar · computed, not reported</h3>
            {obs.derived_scalar ? (
              <>
                <div
                  style={{
                    border: '1px solid rgba(56,189,248,0.3)',
                    borderLeft: '2px solid var(--allocated)',
                    borderRadius: 'var(--radius)',
                    padding: '12px 14px',
                    background: 'rgba(56,189,248,0.05)',
                  }}
                >
                  <div className="fact-label">{obs.derived_scalar.label}</div>
                  <div className="num" style={{ fontSize: 22, marginTop: 6, color: 'var(--allocated)' }}>
                    {fmtSignificant(obs.derived_scalar.value, 6)} {obs.derived_scalar.unit}
                  </div>
                  <p className="field-hint" style={{ marginTop: 6 }}>
                    {obs.derived_scalar.derivation}
                  </p>
                </div>
                <p className="field-hint" style={{ marginTop: 8 }}>
                  Allocation uses this scalar. It is derived from the reported observation and is not an extra stored
                  measurement.
                </p>
              </>
            ) : (
              <p className="field-hint">
                No derived scalar for {prettyLabel(obs.measurement_type)} observations — the normalised value is used as
                stored. Carbon-emission observations and carbon-intensity inputs are never allocated to spans.
              </p>
            )}
          </div>

          <div>
            <h3 className="subhead">Provenance and method</h3>
            <DefinitionList
              items={[
                ['Source', obs.source],
                ['Source version', obs.source_version ?? <span className="faint">not reported</span>],
                ['Adapter', <span className="mono">{obs.adapter}</span>],
                ['Method', prettyMethod(obs.method)],
                ['Direct measurement', obs.direct_measurement ? 'Yes — reported directly for this target' : 'No — modelled or derived'],
                ['Collection method', obs.collection_method],
                ['Quality grade', <Badge tone={obs.quality.grade === 'high' ? 'ok' : obs.quality.grade === 'medium' ? 'info' : 'muted'}>{obs.quality.grade}</Badge>],
                ['Ingested at', <span className="mono" style={{ fontSize: 12 }}>{formatDateTime(obs.created_at, true)}</span>],
              ]}
            />
          </div>

          <div>
            <h3 className="subhead">Target identity</h3>
            {identityEntries.length === 0 ? (
              <p className="field-hint">No target identity was supplied. Correlation will not match this observation.</p>
            ) : (
              <DefinitionList
                items={identityEntries.map(([key, value]) => [
                  prettyLabel(key),
                  <span className="mono" style={{ fontSize: 12 }}>{String(value)}</span>,
                ])}
              />
            )}
            <p className="field-hint" style={{ marginTop: 8 }}>
              Correlation uses the strongest identity tier available on both sides: container → pod → host → service.
            </p>
          </div>
        </div>

        <div className="detail-grid">
          <div>
            <h3 className="subhead">Hardware</h3>
            {Object.keys(obs.hardware).length === 0 ? (
              <p className="field-hint">No hardware metadata recorded.</p>
            ) : (
              <CodeBlock code={JSON.stringify(obs.hardware, null, 2)} wrap copyLabel="Copy hardware metadata" />
            )}
          </div>
          <div>
            <h3 className="subhead">Source reference</h3>
            <DefinitionList
              items={[
                ['Source file', obs.raw_reference.source_file ?? <span className="faint">—</span>],
                ['Row', obs.raw_reference.row != null ? String(obs.raw_reference.row) : <span className="faint">—</span>],
                ['Imported from', obs.raw_reference.imported_from ?? <span className="faint">—</span>],
              ]}
            />
            {Object.keys(obs.raw_reference.extra).length > 0 && (
              <div style={{ marginTop: 10 }}>
                <CodeBlock code={JSON.stringify(obs.raw_reference.extra, null, 2)} wrap copyLabel="Copy extra source reference" />
              </div>
            )}
          </div>
        </div>

        <div>
          <h3 className="subhead">Quality warnings and limitations</h3>
          {obs.quality.warnings.length === 0 && obs.quality.limitations.length === 0 ? (
            <p className="field-hint">The adapter recorded no warnings or limitations for this observation.</p>
          ) : (
            <ul className={`bullet-list ${isSynthetic ? 'is-synthetic' : 'is-warn'}`}>
              {obs.quality.warnings.map((warning, index) => (
                <li key={`w-${index}`}>{warning}</li>
              ))}
              {obs.quality.limitations.map((limitation, index) => (
                <li key={`l-${index}`}>{limitation}</li>
              ))}
            </ul>
          )}
        </div>

        <details>
          <summary className="mono" style={{ cursor: 'pointer', fontSize: 11, color: 'var(--muted)', minHeight: 32, paddingTop: 6 }}>
            Full stored observation record (JSON)
          </summary>
          <div style={{ marginTop: 8 }}>
            <CodeBlock code={JSON.stringify(obs, null, 2)} wrap copyLabel="Copy observation JSON" />
          </div>
        </details>
      </div>
    </section>
  );
}

export function MeasurementsPage() {
  const { location, navigate } = useHashLocation();
  const q = location.query;
  const source = q.get('source') ?? '';
  const service = q.get('service') ?? '';
  const host = q.get('host') ?? '';
  const containerId = q.get('container_id') ?? '';
  const evidence = q.get('evidence_class') ?? '';
  const type = q.get('measurement_type') ?? '';
  const limit = Number(q.get('limit') ?? '25');

  const path = useMemo(() => buildPath(q), [q]);
  const list = useApi<MeasurementsResponse>(path);
  const [draft, setDraft] = useState<{ base: string; text: string }>({ base: source, text: source });
  const sourceText = draft.base === source ? draft.text : source;
  const [serviceDraft, setServiceDraft] = useState<{ base: string; text: string }>({ base: service, text: service });
  const serviceText = serviceDraft.base === service ? serviceDraft.text : service;
  const [hostDraft, setHostDraft] = useState<{ base: string; text: string }>({ base: host, text: host });
  const hostText = hostDraft.base === host ? hostDraft.text : host;
  const [containerDraft, setContainerDraft] = useState<{ base: string; text: string }>({
    base: containerId,
    text: containerId,
  });
  const containerText = containerDraft.base === containerId ? containerDraft.text : containerId;
  // Selection is tied to the query path it was made on, so changing filters or paging clears
  // the detail panel without an effect.
  const [selection, setSelection] = useState<{ path: string; id: string } | null>(null);
  const selectedId = selection && selection.path === path ? selection.id : null;
  const rowButtonRefs = useRef<Map<string, HTMLButtonElement>>(new Map());
  const setSelectedId = (id: string | null) => setSelection(id === null ? null : { path, id });
  const closeDetail = useCallback(() => {
    const idToFocus = selectedId;
    setSelection(null);
    if (idToFocus) rowButtonRefs.current.get(idToFocus)?.focus();
  }, [selectedId]);

  const data = list.data;

  function apply(next: {
    source?: string;
    service?: string;
    host?: string;
    container_id?: string;
    evidence_class?: string;
    measurement_type?: string;
    limit?: number;
  }) {
    navigate(
      hrefFor('/measurements', {
        source: next.source ?? source,
        service: next.service ?? service,
        host: next.host ?? host,
        container_id: next.container_id ?? containerId,
        evidence_class: next.evidence_class ?? evidence,
        measurement_type: next.measurement_type ?? type,
        limit: next.limit ?? limit,
        offset: null,
      }),
    );
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    apply({
      source: sourceText.trim(),
      service: serviceText.trim(),
      host: hostText.trim(),
      container_id: containerText.trim(),
    });
  }

  const hasFilters = Boolean(source || service || host || containerId || evidence || type);

  return (
    <>
      <PageHead
        eyebrow="Ledger 04 · Measurements"
        title="What the sources actually reported."
        lede="Raw observations exactly as imported: reported value and unit, normalised value, target identity, time window, method, quality and evidence class. Nothing on this page has been allocated or converted into an SCI result."
        side={
          <a className="btn" href={hrefFor('/integrations')}>
            Import sources <Icon name="arrow" size={15} />
          </a>
        }
      />

      <Notice tone="info" tag="Normalisation">
        Values are normalised to base units — joules, watts, gCO2e, gCO2e/kWh — without changing their evidence class. A
        power reading in watts becomes window energy only inside allocation and in the detail view, where it is labelled
        a <strong>derived scalar</strong>.
      </Notice>

      <div className="section-gap">
        <Panel
          title="Stored observations"
          eyebrow={data ? `${fmtNumber(data.total)} matching · newest period end first` : 'Loading'}
          flush
        >
          <form className="filter-bar" onSubmit={onSubmit} aria-label="Filter observations">
            <div className="field">
              <label className="field-label" htmlFor="obs-source">Source</label>
              <input
                id="obs-source"
                className="input"
                type="search"
                placeholder="Any source"
                value={sourceText}
                onChange={(event) => setDraft({ base: source, text: event.target.value })}
              />
            </div>
            <div className="field">
              <label className="field-label" htmlFor="obs-service">Service</label>
              <input
                id="obs-service"
                className="input"
                type="search"
                placeholder="Any service"
                value={serviceText}
                onChange={(event) => setServiceDraft({ base: service, text: event.target.value })}
              />
            </div>
            <div className="field">
              <label className="field-label" htmlFor="obs-host">Host</label>
              <input
                id="obs-host"
                className="input"
                type="search"
                placeholder="Any host"
                value={hostText}
                onChange={(event) => setHostDraft({ base: host, text: event.target.value })}
              />
            </div>
            <div className="field">
              <label className="field-label" htmlFor="obs-container">Container ID</label>
              <input
                id="obs-container"
                className="input"
                type="search"
                placeholder="Any container"
                value={containerText}
                onChange={(event) => setContainerDraft({ base: containerId, text: event.target.value })}
              />
            </div>
            <div className="field">
              <label className="field-label" htmlFor="obs-evidence">Evidence class</label>
              <select
                id="obs-evidence"
                className="select"
                value={evidence}
                onChange={(event) => apply({ evidence_class: event.target.value })}
              >
                <option value="">Any class</option>
                {EVIDENCE_OPTIONS.map((option) => (
                  <option key={option} value={option}>
                    {option}
                  </option>
                ))}
              </select>
            </div>
            <div className="field">
              <label className="field-label" htmlFor="obs-type">Measurement type</label>
              <select
                id="obs-type"
                className="select"
                value={type}
                onChange={(event) => apply({ measurement_type: event.target.value })}
              >
                <option value="">Any type</option>
                {TYPE_OPTIONS.map((option) => (
                  <option key={option} value={option}>
                    {prettyLabel(option)}
                  </option>
                ))}
              </select>
            </div>
            <div className="field is-narrow">
              <label className="field-label" htmlFor="obs-limit">Page size</label>
              <select
                id="obs-limit"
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
              <button
                type="button"
                className="btn is-ghost"
                onClick={() => {
                  setDraft({ base: '', text: '' });
                  setServiceDraft({ base: '', text: '' });
                  setHostDraft({ base: '', text: '' });
                  setContainerDraft({ base: '', text: '' });
                  navigate(hrefFor('/measurements'));
                }}
              >
                Clear filters
              </button>
            )}
          </form>

          {list.loading && !data && <Loading label="Loading observations" />}
          {list.error && (
            <div style={{ padding: 16 }}>
              <ErrorNotice message={list.error} requestId={list.errorRequestId} onRetry={list.reload} />
            </div>
          )}

          {data && data.measurements.length === 0 && (
            <EmptyState title={hasFilters ? 'No observations match these filters' : 'No observations stored yet'}>
              {hasFilters ? (
                'Try a different source, service, host, container, evidence class or measurement type, or clear the filters.'
              ) : (
                <>
                  Import a snapshot on the <a href={hrefFor('/integrations')}>Integrations</a> page or with{' '}
                  <span className="mono">tracecarbon import &lt;adapter&gt; &lt;file&gt;</span>.
                </>
              )}
            </EmptyState>
          )}

          {data && data.measurements.length > 0 && (
            <>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr>
                      <th scope="col">Source · observation</th>
                      <th scope="col">Type</th>
                      <th scope="col" className="is-right">Reported → normalised</th>
                      <th scope="col">Evidence</th>
                      <th scope="col">Target</th>
                      <th scope="col">Window (UTC)</th>
                      <th scope="col">Quality</th>
                    </tr>
                  </thead>
                  <tbody>
                    {data.measurements.map((obs) => {
                      const seconds = (new Date(obs.period_end).getTime() - new Date(obs.period_start).getTime()) / 1000;
                      const isSelected = selectedId === obs.observation_id;
                      return (
                        <tr
                          key={obs.observation_id}
                          className={`is-clickable${isSelected ? ' is-selected' : ''}`}
                          onClick={() => setSelectedId(isSelected ? null : obs.observation_id)}
                        >
                          <td>
                            <button
                              ref={(el) => {
                                if (el) rowButtonRefs.current.set(obs.observation_id, el);
                                else rowButtonRefs.current.delete(obs.observation_id);
                              }}
                              type="button"
                              className="cell-main"
                              onClick={(event) => {
                                event.stopPropagation();
                                setSelectedId(isSelected ? null : obs.observation_id);
                              }}
                              aria-expanded={isSelected}
                            >
                              {obs.source}
                            </button>
                            <span className="cell-sub">
                              {shortId(obs.observation_id, 14, 4)} · {obs.adapter}
                            </span>
                          </td>
                          <td>{prettyLabel(obs.measurement_type)}</td>
                          <td className="is-right num is-nowrap">
                            {fmtSignificant(obs.value, 5)} <span className="faint">{obs.unit}</span>
                            <span className="cell-sub">
                              {fmtSignificant(obs.normalized_value, 5)} {obs.normalized_unit}
                            </span>
                          </td>
                          <td>
                            <EvidenceBadge value={obs.evidence_class} />
                          </td>
                          <td>
                            <span className="cell-truncate" title={targetLabel(obs.target as unknown as Record<string, unknown>)}>
                              {targetLabel(obs.target as unknown as Record<string, unknown>)}
                            </span>
                          </td>
                          <td className="num is-nowrap" style={{ fontSize: 12 }}>
                            {formatDateTime(obs.period_start)}
                            <span className="cell-sub">
                              → {formatDateTime(obs.period_end)} · {fmtNumber(seconds, 2)} s
                            </span>
                          </td>
                          <td>
                            <Badge tone={obs.quality.grade === 'high' ? 'ok' : obs.quality.grade === 'medium' ? 'info' : 'muted'}>
                              {obs.quality.grade}
                            </Badge>
                          </td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
              <Pagination
                total={data.total}
                limit={data.limit}
                offset={data.offset}
                onChange={(nextOffset) =>
                  navigate(
                    hrefFor('/measurements', {
                      source,
                      evidence_class: evidence,
                      measurement_type: type,
                      limit: data.limit,
                      offset: nextOffset > 0 ? nextOffset : null,
                    }),
                  )
                }
              />
            </>
          )}
        </Panel>
      </div>

      {selectedId && (
        <div className="section-gap" id="observation-detail">
          <ObservationDetail key={selectedId} id={selectedId} onClose={closeDetail} />
        </div>
      )}

      {!selectedId && data && data.measurements.length > 0 && (
        <p className="field-hint" style={{ marginTop: 12 }}>
          Select an observation to see its provenance, target identity, quality warnings, source reference, series
          coverage gaps and correlated traces. {data.measurements.length > 0 ? `Showing ${data.measurements.length} of ${data.total} on this page.` : ''}
        </p>
      )}
    </>
  );
}
