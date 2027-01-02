import { hrefFor } from '../router';
import type { EvidenceClass, Overview } from '../types';
import { PageHead } from '../components/PageHead';
import {
  BarRow,
  CodeBlock,
  EmptyState,
  ErrorNotice,
  EvidenceBadge,
  Icon,
  Loading,
  Notice,
  Panel,
} from '../components/ui';
import { fmtNumber, fmtSignificant, formatDateTime, formatJoules, formatKwh, percent, shortId } from '../format';

const CLASS_ORDER: EvidenceClass[] = ['measured', 'estimated', 'allocated', 'synthetic'];

const CHAIN = [
  {
    tone: 'is-measured',
    num: 'Stage 01',
    name: 'Measurement',
    text: 'A source reports a quantity for a target and a half-open window: value, unit, method, direct or modelled, quality.',
  },
  {
    tone: 'is-estimated',
    num: 'Stage 02',
    name: 'Observation',
    text: 'The imported record. Evidence class is derived — measured, estimated or synthetic — and never chosen after the fact.',
  },
  {
    tone: '',
    num: 'Stage 03',
    name: 'Correlation',
    text: 'Spans and observations are matched by identity tier (container, pod, host, service) and time overlap. Derived on demand.',
  },
  {
    tone: 'is-allocated',
    num: 'Stage 04',
    name: 'Allocation',
    text: 'A versioned policy (for example concurrent-equal-share/v1 or cpu-time-weighted/v1) splits an observation window across eligible spans active in it. Energy is conserved; gaps stay unattributed.',
  },
  {
    tone: 'is-derived',
    num: 'Stage 05',
    name: 'SCI report',
    text: 'O = E × I, C = O + M, SCI = C / R. Missing inputs refuse the result; every report carries its own hash and warnings.',
  },
];

export function OverviewPage({
  overview,
  loading,
  error,
  errorRequestId,
  onRetry,
}: {
  overview: Overview | null;
  loading: boolean;
  error: string | null;
  errorRequestId: string | null;
  onRetry: () => void;
}) {
  const head = (
    <PageHead
      eyebrow="Ledger 01 · Overview"
      title="The evidence ledger."
      lede="TraceCarbon keeps measurement, estimate, allocation and calculation apart — then shows exactly how each number was produced. Start here to see what the ledger currently holds."
      side={
        <>
          <a className="btn" href={hrefFor('/traces')}>
            Browse traces <Icon name="arrow" size={15} />
          </a>
          <a className="btn is-primary" href={hrefFor('/sci')}>
            Open SCI workspace
          </a>
        </>
      }
    />
  );

  if (loading) {
    return (
      <>
        {head}
        <Panel>
          <Loading label="Loading ledger overview" />
        </Panel>
      </>
    );
  }

  if (error || !overview) {
    return (
      <>
        {head}
        <ErrorNotice message={error ?? 'Overview unavailable.'} requestId={errorRequestId} onRetry={onRetry} />
        <div className="section-gap">
          <Panel title="Start the ledger" eyebrow="First run">
            <p className="panel-desc" style={{ marginBottom: 12 }}>
              Seed a synthetic demo and serve the API. The UI is then available at <span className="mono">http://127.0.0.1:8420</span>.
            </p>
            <CodeBlock code={'tracecarbon demo seed --db data/tracecarbon.db --reset\ntracecarbon serve --db data/tracecarbon.db'} />
          </Panel>
        </div>
      </>
    );
  }

  const t = overview.totals;
  const isEmpty = t.spans === 0 && t.observations === 0 && t.sci_reports === 0;
  const classes = CLASS_ORDER.filter((c) => overview.observations_by_evidence_class[c]);
  const maxJobs = Math.max(1, ...classes.map((c) => overview.observations_by_evidence_class[c]?.joules ?? 0));
  const run = overview.latest_allocation_run;

  return (
    <>
      {head}

      {isEmpty && (
        <div style={{ marginBottom: 18 }}>
          <Notice tone="info" tag="Empty ledger">
            No spans, observations or reports are stored yet. Seed the synthetic demo, send OTLP traces to{' '}
            <span className="mono">/v1/traces</span>, or import a measurement snapshot. See{' '}
            <a href={hrefFor('/integrations')}>Integrations</a>.
          </Notice>
        </div>
      )}

      {overview.synthetic_data_present && (
        <div style={{ marginBottom: 18 }}>
          <Notice tone="synthetic" tag="Synthetic">
            {overview.synthetic_notice ??
              'Some stored measurements are synthetic fixtures generated for demonstration. They are not measurements of any real system.'}
          </Notice>
        </div>
      )}

      <section className="kpi-strip" aria-label="Ledger totals">
        <div className="kpi">
          <div className="kpi-label">Traces</div>
          <div className="kpi-value">{fmtNumber(t.traces)}</div>
          <div className="kpi-hint">{fmtNumber(t.spans)} spans · {fmtNumber(t.error_spans)} in error</div>
        </div>
        <div className="kpi">
          <div className="kpi-label">Services</div>
          <div className="kpi-value">{fmtNumber(t.services)}</div>
          <div className="kpi-hint">
            {overview.time_range.spans_start ? `${formatDateTime(overview.time_range.spans_start)} →` : 'No spans yet'}
            <br />
            {overview.time_range.spans_end ? formatDateTime(overview.time_range.spans_end) : ''}
          </div>
        </div>
        <div className="kpi">
          <div className="kpi-label">Observations</div>
          <div className="kpi-value">{fmtNumber(t.observations)}</div>
          <div className="kpi-hint">{overview.sources.length} contributing {overview.sources.length === 1 ? 'source' : 'sources'}</div>
        </div>
        <div className="kpi">
          <div className="kpi-label">SCI reports</div>
          <div className="kpi-value">
            {fmtNumber(t.sci_reports_complete)}
            <span className="kpi-unit">/ {fmtNumber(t.sci_reports)} complete</span>
          </div>
          <div className="kpi-hint">Incomplete reports hold no result rather than a guess</div>
        </div>
        <div className="kpi">
          <div className="kpi-label">Allocation runs</div>
          <div className="kpi-value">{fmtNumber(t.allocation_runs)}</div>
          <div className="kpi-hint">{fmtNumber(t.allocations)} stored allocation shares</div>
        </div>
        <div className="kpi is-accent">
          <div className="kpi-label">Allocated energy</div>
          <div className="kpi-value">
            {overview.latest_allocation_totals ? fmtSignificant(overview.latest_allocation_totals.allocated_joules, 5) : '—'}
            <span className="kpi-unit">J</span>
          </div>
          <div className="kpi-hint">
            latest run · <EvidenceBadge value="allocated" title="A share assigned by policy, never a measurement." />
          </div>
        </div>
      </section>

      <div className="grid grid-main-side section-gap">
        <div className="stack">
          <Panel
            title="Observations by evidence class"
            eyebrow="What the raw numbers are"
            description="Energy is shown in joules, normalised from the reported unit. Power observations are converted as power × window duration and are flagged as derived."
            flush
          >
            {classes.length === 0 ? (
              <EmptyState title="No observations stored">
                Import a CodeCarbon, PowerJoular, Kepler or generic JSON snapshot, or run <span className="mono">tracecarbon demo seed</span>.
              </EmptyState>
            ) : (
              <div className="panel-body">
                {classes.map((cls) => {
                  const bucket = overview.observations_by_evidence_class[cls];
                  return (
                    <BarRow
                      key={cls}
                      tone={cls}
                      label={<EvidenceBadge value={cls} />}
                      value={bucket.joules}
                      max={maxJobs}
                      display={`${fmtNumber(bucket.joules, 0)} J · ${fmtNumber(bucket.count)} obs`}
                    />
                  );
                })}
                <p className="field-hint" style={{ marginTop: 12 }}>
                  {Object.keys(overview.observations_by_evidence_class).includes('synthetic')
                    ? 'Synthetic bars are demonstration fixtures, not real measurements.'
                    : 'Bars compare energy totals across classes; they are not a quality score.'}
                </p>
              </div>
            )}
          </Panel>

          <Panel title="Sources in the ledger" eyebrow="Provenance" description="Each stored observation keeps its source and adapter. Class and type are derived from the stored records." flush>
            {overview.sources.length === 0 ? (
              <EmptyState title="No measurement sources yet" />
            ) : (
              <div className="table-wrap">
                <table className="table is-compact">
                  <thead>
                    <tr>
                      <th scope="col">Source</th>
                      <th scope="col">Class</th>
                      <th scope="col">Types</th>
                      <th scope="col" className="is-right">Energy</th>
                      <th scope="col" className="is-right">Obs.</th>
                      <th scope="col">Latest end</th>
                    </tr>
                  </thead>
                  <tbody>
                    {overview.sources.map((source) => (
                      <tr key={source.source}>
                        <td>
                          <a className="cell-main" href={hrefFor('/measurements', { source: source.source })}>
                            {source.source}
                          </a>
                        </td>
                        <td>
                          <div className="chip-list">
                            {source.evidence_classes.map((cls) => (
                              <EvidenceBadge key={cls} value={cls} />
                            ))}
                          </div>
                        </td>
                        <td className="mono" style={{ fontSize: 12 }}>
                          {source.measurement_types.join(', ')}
                        </td>
                        <td className="is-right num">{source.normalized_joules > 0 ? `${fmtNumber(source.normalized_joules, 0)} J` : '—'}</td>
                        <td className="is-right num">{fmtNumber(source.observations)}</td>
                        <td className="num is-nowrap" style={{ fontSize: 12 }}>{formatDateTime(source.latest_period_end)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </Panel>
        </div>

        <div className="stack">
          <Panel
            title="Latest allocation run"
            eyebrow="Policy output"
            description={
              run
                ? `How the most recent run of ${run.policy} distributed allocatable observations.`
                : 'How the most recent allocation policy run distributed allocatable observations.'
            }
            accent
          >
            {!run || !overview.latest_allocation_totals ? (
              <EmptyState title="No allocation run yet">
                Import observations and OTLP spans, then run{' '}
                <span className="mono">tracecarbon allocate</span> or{' '}
                <span className="mono">POST /api/v1/allocations/run</span>.
              </EmptyState>
            ) : (
              <div className="stack">
                <div className="row-between">
                  <div>
                    <div className="mono" style={{ fontSize: 12, color: 'var(--muted)' }}>
                      {run.policy} · run {shortId(run.run_id, 12, 0)}
                    </div>
                    <div className="mono" style={{ fontSize: 11.5, color: 'var(--faint)', marginTop: 3 }}>
                      {formatDateTime(run.window_start)} → {formatDateTime(run.window_end)}
                    </div>
                  </div>
                  <span className={`badge ${Math.abs(run.conservation_ratio - 1) <= 0.01 ? 'is-ok' : 'is-warn'}`}>
                    conservation {fmtNumber(run.conservation_ratio, 4)}
                  </span>
                </div>

                <div>
                  <div className="ratio-bar" aria-hidden="true">
                    <span style={{ width: `${Math.min(100, run.conservation_ratio * 100)}%`, background: 'var(--accent)' }} />
                    <span style={{ width: `${Math.min(100, Math.max(0, (1 - run.conservation_ratio) * 100))}%`, background: 'var(--warn)' }} />
                  </div>
                  <div className="legend" style={{ marginTop: 8 }}>
                    <span className="legend-item">
                      <span className="legend-swatch" style={{ background: 'var(--accent)' }} />
                      allocated {formatJoules(overview.latest_allocation_totals.allocated_joules)}
                    </span>
                    <span className="legend-item">
                      <span className="legend-swatch" style={{ background: 'var(--warn)' }} />
                      unattributed {formatJoules(run.unattributed_joules_total)}
                    </span>
                  </div>
                </div>

                <dl className="def-list">
                  <dt>Matched observation energy</dt>
                  <dd className="num">
                    {formatJoules(run.matched_observation_joules)}{' '}
                    <span className="faint">({formatKwh(run.matched_observation_joules)})</span>
                  </dd>
                  <dt>Allocated to spans</dt>
                  <dd className="num">
                    {formatJoules(run.allocated_joules_total)} <EvidenceBadge value="allocated" />
                  </dd>
                  <dt>Unattributed</dt>
                  <dd className="num">{formatJoules(run.unattributed_joules_total)}</dd>
                  <dt>Observations used</dt>
                  <dd className="num">
                    {run.observations_allocated} of {run.observations_considered} considered
                    {run.observations_skipped > 0 ? ` · ${run.observations_skipped} skipped` : ''}
                  </dd>
                  <dt>Spans receiving a share</dt>
                  <dd className="num">
                    {run.spans_allocated} of {run.spans_considered} · {overview.latest_allocation_totals.traces} traces
                  </dd>
                  <dt>Coverage of matched energy</dt>
                  <dd className="num">{percent(run.conservation_ratio, 1)}</dd>
                </dl>

                {run.warnings.length > 0 && (
                  <div>
                    <div className="subhead" style={{ marginBottom: 8 }}>Run warnings ({run.warnings.length})</div>
                    <ul className="bullet-list is-warn">
                      {run.warnings.slice(0, 4).map((warning, index) => (
                        <li key={index}>{warning}</li>
                      ))}
                    </ul>
                  </div>
                )}

                {run.unattributed.length > 0 && (
                  <div>
                    <div className="subhead" style={{ marginBottom: 8 }}>Unattributed slices (first {Math.min(4, run.unattributed.length)})</div>
                    <ul className="list-reset stack-sm">
                      {run.unattributed.slice(0, 4).map((slice) => (
                        <li key={`${slice.observation_id}-${slice.start}-${slice.end}-${slice.service_name}`} className="mono" style={{ fontSize: 11.5, color: 'var(--muted)' }}>
                          {formatDateTime(slice.start, true).slice(11)}–{formatDateTime(slice.end, true).slice(11)} · {slice.service_name} ·{' '}
                          <span style={{ color: 'var(--warn)' }}>{fmtNumber(slice.joules, 2)} J</span>
                        </li>
                      ))}
                    </ul>
                  </div>
                )}

                <div>
                  <a className="btn is-small" href={hrefFor('/traces')}>
                    Inspect allocated traces <Icon name="arrow" size={14} />
                  </a>
                </div>
              </div>
            )}
          </Panel>

          <Panel title="Reading the ledger" eyebrow="Evidence discipline">
            <ul className="bullet-list is-accent">
              <li>
                <strong style={{ color: 'var(--fg)' }}>Measured</strong> means a hardware counter or platform telemetry reported this target directly.
              </li>
              <li>
                <strong style={{ color: 'var(--fg)' }}>Estimated</strong> means a tool modelled it — CodeCarbon runs are always estimated.
              </li>
              <li>
                <strong style={{ color: 'var(--fg)' }}>Allocated</strong> means a policy share of an observation; it is never a measurement of a span.
              </li>
              <li>
                <strong style={{ color: 'var(--fg)' }}>Synthetic</strong> means generated for demonstration — never a real system.
              </li>
            </ul>
            <p className="field-hint" style={{ marginTop: 14 }}>
              Power windows are converted to energy as power × duration; durations wider than 3× the median sampling interval raise a warning in the PowerJoular adapter.
            </p>
          </Panel>
        </div>
      </div>

      <div className="section-gap">
        <div className="row-between" style={{ marginBottom: 10 }}>
          <h2 className="panel-title">How a number travels through TraceCarbon</h2>
          <span className="mono faint" style={{ fontSize: 11 }}>
            five categories, never merged
          </span>
        </div>
        <div className="chain">
          {CHAIN.map((step) => (
            <div key={step.num} className={`chain-step ${step.tone}`}>
              <div className="chain-num">{step.num}</div>
              <div className="chain-name">{step.name}</div>
              <p className="chain-text">{step.text}</p>
            </div>
          ))}
        </div>
      </div>
    </>
  );
}
