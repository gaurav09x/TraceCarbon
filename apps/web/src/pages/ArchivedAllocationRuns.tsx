import { useState, type FormEvent, type ReactNode } from 'react';
import type {
  AllocationRecord,
  AllocationRun,
  AllocationRunDetailResponse,
  AllocationRunsResponse,
} from '../types';
import { EmptyState, ErrorNotice, EvidenceBadge, Loading, Notice, Panel, Pagination } from '../components/ui';
import { fmtNumber, fmtSignificant, formatDateTime, formatKwh, shortId } from '../format';
import { useApi } from '../hooks/useApi';

const RUN_LIST_LIMIT = 100;
const SHARES_PAGE_SIZE = 50;
const NOT_FOUND_MESSAGE = 'Unknown allocation run. No archived run has that ID.';

function energy(value: number): string {
  return `${fmtSignificant(value, 5)} J`;
}

function TokenRequiredNotice() {
  return (
    <Notice tone="danger" tag="Token required">
      Authentication required. Enter the API token in the sidebar to view archived runs.
    </Notice>
  );
}

function RunSelector({
  runs,
  selectedId,
  onSelect,
}: {
  runs: AllocationRun[];
  selectedId: string | null;
  onSelect: (id: string) => void;
}) {
  return (
    <div className="field">
      <label className="field-label" htmlFor="archived-run-select">
        Archived run
      </label>
      <select
        id="archived-run-select"
        className="select"
        value={selectedId ?? ''}
        onChange={(event) => onSelect(event.target.value)}
      >
        {runs.map((run) => (
          <option key={run.run_id} value={run.run_id}>
            {run.run_id} · {run.policy} · {formatDateTime(run.created_at)}
          </option>
        ))}
        {selectedId && !runs.some((run) => run.run_id === selectedId) && (
          <option value={selectedId}>{selectedId}</option>
        )}
      </select>
    </div>
  );
}

function RunProvenance({ run }: { run: AllocationRun }) {
  const parameters = Object.entries(run.policy_parameters);
  return (
    <section aria-labelledby="archived-run-provenance">
      <h3 id="archived-run-provenance" className="subhead">
        Run record · {run.run_id}
      </h3>
      <p className="field-hint" style={{ marginTop: 0 }}>
        Run ID <span className="mono">{run.run_id}</span> · created {formatDateTime(run.created_at, true)} ·
        observation window {formatDateTime(run.window_start, true)} → {formatDateTime(run.window_end, true)} ·
        policy <span className="mono">{run.policy}</span> v{run.policy_version} · schema {run.schema_version} ·
        engine {run.engine_version}.
      </p>
      {parameters.length > 0 && (
        <div className="chip-list" style={{ marginTop: 8 }} role="group" aria-label="Policy parameters">
          {parameters.map(([name, value]) => (
            <span className="chip" key={name}>
              {name} <span className="faint">= {String(value)}</span>
            </span>
          ))}
        </div>
      )}
      {run.warnings.length > 0 && (
        <div style={{ marginTop: 8 }}>
          <Notice tone="warn" tag="Run warnings">
            <ul style={{ margin: 0, paddingLeft: 18 }}>
              {run.warnings.map((warning, index) => (
                <li key={index}>{warning}</li>
              ))}
            </ul>
          </Notice>
        </div>
      )}
    </section>
  );
}

const SHARE_COLUMNS: Array<{ label: string; cell: (record: AllocationRecord) => ReactNode }> = [
  {
    label: 'Service',
    cell: (record) => (
      <>
        <span className="cell-main">{record.service_name}</span>
        <span className="cell-sub">
          trace {shortId(record.trace_id, 8, 4)} · span {shortId(record.span_id, 8, 4)}
        </span>
      </>
    ),
  },
  {
    label: 'Share',
    cell: (record) => (
      <>
        <span className="num" style={{ color: 'var(--allocated)' }}>
          {energy(record.allocated_joules)}
        </span>
        <span className="cell-sub">
          {formatKwh(record.allocated_joules)} · <EvidenceBadge value={record.evidence_class} />
        </span>
      </>
    ),
  },
  { label: 'Basis', cell: (record) => <>{record.target_basis} · {record.basis}</> },
  {
    label: 'Observation',
    cell: (record) => (
      <span className="mono" style={{ fontSize: 11.5 }}>
        {record.observation_ids.map((id) => shortId(id, 10, 4)).join(', ') || '—'}
      </span>
    ),
  },
  {
    label: 'Quality',
    cell: (record) => (
      <>
        <span className="cell-main">{record.quality.grade}</span>
        <span className="cell-sub" style={{ whiteSpace: 'nowrap' }}>
          {record.quality.warnings.length > 0
            ? `${record.quality.warnings.length} ${record.quality.warnings.length === 1 ? 'warning' : 'warnings'}`
            : 'No warnings'}
        </span>
      </>
    ),
  },
  {
    label: 'Computed',
    cell: (record) => <span className="num is-nowrap" style={{ fontSize: 12 }}>{formatDateTime(record.computed_at, true)}</span>,
  },
];

function ArchivedShares({
  allocations,
  total,
  limit,
  offset,
  onPage,
}: {
  allocations: AllocationRecord[];
  total: number;
  limit: number;
  offset: number;
  onPage: (offset: number) => void;
}) {
  return (
    <section aria-labelledby="archived-run-shares">
      <h3 id="archived-run-shares" className="subhead">
        Archived per-span shares · surviving history only
      </h3>
      <p className="field-hint" style={{ marginTop: 0 }}>
        Per-span shares stored with this run when it was created. They show the run as recorded and are not
        recomputed. They are not measurements and not current shares.
      </p>
      <div className="table-wrap" tabIndex={0} role="group" aria-label="Archived per-span shares">
        <table className="table is-compact">
          <caption className="sr-only">Archived per-span shares for this run</caption>
          <thead>
            <tr>
              {SHARE_COLUMNS.map((column) => (
                <th key={column.label} scope="col">
                  {column.label}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {allocations.map((record) => (
              <tr key={record.allocation_id}>
                {SHARE_COLUMNS.map((column) => (
                  <td key={column.label}>{column.cell(record)}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Pagination total={total} limit={limit} offset={offset} onChange={onPage} />
    </section>
  );
}

function RunDetail({
  detail,
  offset,
  onPage,
}: {
  detail: AllocationRunDetailResponse;
  offset: number;
  onPage: (offset: number) => void;
}) {
  const { run } = detail;
  const noArchivedShares = detail.total === 0;
  return (
    <div className="stack">
      <RunProvenance run={run} />
      <RunTotals run={run} />
      {noArchivedShares ? (
        run.spans_allocated > 0 ? (
          <Notice tone="warn" tag="Missing archived history">
            The run record says spans were allocated, but no archived per-span shares survive. Shares may have
            been overwritten before the archive was added or removed by retention. The run record above is kept;
            this is not a zero result.
          </Notice>
        ) : (
          <Notice tone="info" tag="No per-span allocations">
            No spans were allocated in this run. The run-stored totals above still describe this run, including
            any unattributed energy.
          </Notice>
        )
      ) : (
        <ArchivedShares
          allocations={detail.allocations}
          total={detail.total}
          limit={detail.limit}
          offset={offset}
          onPage={onPage}
        />
      )}
      <Notice tone="info" tag="Reading rule">
        {detail.note}
      </Notice>
    </div>
  );
}

export function ArchivedAllocationRunsPanel() {
  const runs = useApi<AllocationRunsResponse>(`/api/v1/allocations/runs?limit=${RUN_LIST_LIMIT}`);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [manualId, setManualId] = useState('');
  const [manualError, setManualError] = useState<string | null>(null);
  const [offset, setOffset] = useState(0);

  const effectiveId = selectedId ?? runs.data?.runs[0]?.run_id ?? null;
  const detailPath =
    effectiveId === null
      ? null
      : `/api/v1/allocations/runs/${encodeURIComponent(effectiveId)}?limit=${SHARES_PAGE_SIZE}&offset=${offset}`;
  const detail = useApi<AllocationRunDetailResponse>(detailPath);

  function select(id: string) {
    setManualError(null);
    setOffset(0);
    setSelectedId(id);
  }

  function submitManual(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const id = manualId.trim();
    if (!id) {
      setManualError('Enter an allocation run ID to open.');
      return;
    }
    setManualId('');
    select(id);
  }

  return (
    <Panel
      title="Archived allocation runs"
      eyebrow="Read-only · surviving history only"
      description="Open one archived run record and the per-span shares stored with it. Shares are policy results, not measurements. Shares and totals from different runs or policies are never summed together."
      flush
    >
      <form className="filter-bar" onSubmit={submitManual} aria-label="Open an allocation run by ID" noValidate>
        <div className="field" style={{ minWidth: 260 }}>
          <label className="field-label" htmlFor="archived-run-id">
            Run ID
          </label>
          <input
            id="archived-run-id"
            className="input"
            type="text"
            value={manualId}
            placeholder="alr_…"
            onChange={(event) => setManualId(event.target.value)}
          />
        </div>
        <div className="row" style={{ gap: 8 }}>
          <button type="submit" className="btn is-small">
            Open run
          </button>
        </div>
      </form>

      <div className="panel-body stack">
        {manualError && (
          <Notice tone="danger" tag="Run ID">
            {manualError}
          </Notice>
        )}

        {runs.loading && !runs.data && <Loading label="Loading archived allocation runs" />}
        {runs.error && runs.errorStatus === 401 && <TokenRequiredNotice />}
        {runs.error && runs.errorStatus !== 401 && (
          <ErrorNotice message={runs.error} requestId={runs.errorRequestId} onRetry={runs.reload} />
        )}

        {runs.data && (
          <>
            {runs.data.runs.length === 0 ? (
              <EmptyState title="No archived allocation runs">
                Run an allocation policy with <span className="mono">tracecarbon allocate</span> or from a trace
                detail page. Archived runs appear here after the run completes.
              </EmptyState>
            ) : (
              <RunSelector runs={runs.data.runs} selectedId={effectiveId} onSelect={select} />
            )}
            {runs.data.runs.length > 0 && runs.data.runs.length === runs.data.total && (
              <p className="field-hint" style={{ marginTop: 0 }}>
                Showing {fmtNumber(runs.data.total)} most recent archived {runs.data.total === 1 ? 'run' : 'runs'}. To open an
                older run, use its run ID above.
              </p>
            )}
          </>
        )}

        {effectiveId && (
          <>
            {detail.loading && !detail.data && <Loading label="Loading archived run" />}
            {detail.error && detail.errorStatus === 401 && <TokenRequiredNotice />}
            {detail.error && detail.errorStatus === 404 && (
              <Notice tone="danger" tag="Unknown run">
                {NOT_FOUND_MESSAGE}
              </Notice>
            )}
            {detail.error && detail.errorStatus !== 401 && detail.errorStatus !== 404 && (
              <ErrorNotice message={detail.error} requestId={detail.errorRequestId} onRetry={detail.reload} />
            )}
            {detail.data && !detail.error && (
              <RunDetail detail={detail.data} offset={offset} onPage={setOffset} />
            )}
          </>
        )}
      </div>
    </Panel>
  );
}

function RunTotals({ run }: { run: AllocationRun }) {
  return (
    <section aria-labelledby="archived-run-totals">
      <h3 id="archived-run-totals" className="subhead">
        Run-stored totals · this run only
      </h3>
      <p className="field-hint" style={{ marginTop: 0 }}>
        Stored on the run record at run time. These totals describe this run alone and are never added to
        totals from other runs or policies.
      </p>
      <div className="table-wrap" tabIndex={0} role="group" aria-label="Run-stored totals">
        <table className="table is-compact">
          <caption className="sr-only">Run-stored totals for {run.run_id}</caption>
          <thead>
            <tr>
              <th scope="col">Allocated total</th>
              <th scope="col">Unattributed total</th>
              <th scope="col">Matched observation energy</th>
              <th scope="col" className="is-right">Coverage</th>
              <th scope="col" className="is-right">Observations</th>
              <th scope="col" className="is-right">Spans</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <td className="is-nowrap">
                <span className="num" style={{ color: 'var(--allocated)' }}>
                  {energy(run.allocated_joules_total)}
                </span>
                <span className="cell-sub">
                  {formatKwh(run.allocated_joules_total)} · <EvidenceBadge value="allocated" />
                </span>
              </td>
              <td className="is-nowrap">
                <span className="num">{energy(run.unattributed_joules_total)}</span>
                <span className="cell-sub">{formatKwh(run.unattributed_joules_total)}</span>
              </td>
              <td className="num is-nowrap">{energy(run.matched_observation_joules)}</td>
              <td className="is-right num is-nowrap">{fmtNumber(run.conservation_ratio, 3)}</td>
              <td className="is-right num is-nowrap">
                {fmtNumber(run.observations_allocated)} <span className="faint">/ {fmtNumber(run.observations_considered)}</span>
              </td>
              <td className="is-right num is-nowrap">
                {fmtNumber(run.spans_allocated)} <span className="faint">/ {fmtNumber(run.spans_considered)}</span>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </section>
  );
}
