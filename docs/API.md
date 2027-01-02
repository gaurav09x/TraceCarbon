# API and CSV exports

## Trace order

`GET /api/v1/traces` sorts traces by start time before applying `limit` and
`offset`. The `order` parameter accepts `desc` (newest first, the default)
or `asc` (oldest first). Traces with the same start time are ordered by trace
ID. Any other `order` value returns HTTP 422.

```text
GET /api/v1/traces?order=asc&limit=5
```

## Observation export filters

`GET /api/v1/export/observations` and `tracecarbon export observations` produce
the same CSV. When filters are combined, a row must match all of them.

| API query | CLI option | Selects |
|---|---|---|
| `start`, `end` | `--start`, `--end` | Windows overlapping the supplied ISO 8601 bounds. `start` is inclusive and `end` is exclusive. Each row keeps its full stored window. |
| `source` | `--source` | An exact source name. |
| `host` | `--host` | Either the observation target's `host_name` or its `host_id`. |
| `container_id` | `--container-id` | The observation target's `container_id`. |
| `service` | `--service` | The observation target's `service_name`. |
| `measurement_type` | `--measurement-type` | `energy`, `power`, `carbon_emissions`, or `carbon_intensity`. |
| `evidence_class` | `--evidence-class` | `measured`, `estimated`, `allocated`, or `synthetic`. |

An invalid date, an end at or before the start, or an unsupported measurement
type or evidence class returns HTTP 422 or CLI exit 2. An unmatched source,
host, container or service produces a header-only CSV.

## Allocation runs over time

`tracecarbon export allocation-runs --db ledger.db --out runs.csv` and
`GET /api/v1/export/allocation-runs` return one row per retained allocation run,
ordered by `created_at` ascending, then `run_id` ascending. There is no page limit.
The API sends `tracecarbon-allocation-runs.csv` as a `text/csv` attachment. Omit
`--out` for CSV on stdout. An empty selection returns the header alone.

Use `start` and `end` (CLI `--start` and `--end`) to select run windows that
overlap the half-open interval `[start, end)`. Rows keep the full run window and
totals. `policy` (`--policy`) selects a policy id. `run_id` (`--run-id`) selects a
single run. A missing or pruned id gives HTTP 404 or CLI exit 2. A known run
excluded by other filters gives just the header. Invalid windows and unknown
policies give HTTP 422 or CLI exit 2.

## Column order

```csv
run_id,schema_version,created_at,window_start,window_end,policy,policy_version,policy_parameters,engine_version,observations_considered,observations_allocated,observations_skipped,spans_considered,spans_allocated,matched_observation_joules,allocated_joules_total,unattributed_joules_total,archived_share_count,share_history,archived_observation_evidence_classes,warnings
```

The run payload supplies the policy, window, counts, energy totals in joules and
warnings. These are policy results. Two runs can cover the same observations,
so adding rows can double count energy. The export never adds across runs or
recalculates an older run from current shares.

- `archived_share_count` counts retained per-span shares for this run only.
  `share_history` is `present` if any remain, `missing` if the run allocated
  spans but no shares remain, or `no_shares` if it allocated no spans.
  `present` cannot establish that every original share survived retention.
- `archived_observation_evidence_classes` lists the distinct evidence classes
  (including `synthetic`) of surviving observations linked to archived shares,
  sorted by name. An empty list means no such evidence is available. It cannot
  classify missing shares or energy that was never attributed to a span.
- `policy_parameters`, `archived_observation_evidence_classes` and `warnings` are
  compact JSON cells. See [CSV serialization and the other exports](DATA_MODEL.md#csv-exports-read-only)
  for formatting and per-run detail.

## Trace summary CSV export

`GET /api/v1/export/traces` and `tracecarbon export traces` export the full filtered
trace summary selection as `text/csv` (`tracecarbon-traces.csv`) without `limit` or
`offset` pagination.

| API query | CLI option | Selects / orders |
|---|---|---|
| `start`, `end` | `--start`, `--end` | Span timestamp bounds (`s.start_time >= start`, `s.end_time <= end`), matching `GET /api/v1/traces`. `end <= start` returns HTTP 422 / CLI exit 2. |
| `service` | `--service` | Traces containing at least one span with `service_name`. |
| `status` | `--status` | `ok` (no error spans) or `error` (at least one `STATUS_CODE_ERROR` span). |
| `search` | `--search` | Substring match on span name (up to 120 characters; SQL `LIKE` wildcards escaped). |
| `order` | `--order` | `desc` (newest `start_time` first, default) or `asc` (oldest first); ties break deterministically by `trace_id` ascending. |

```csv
trace_id,root_name,root_service,root_kind,start_time,end_time,duration_ms,span_count,services,error_count,status,correlated_spans,ambiguous_spans,unmatched_spans,current_allocated_joules,current_allocated_kwh
```

```bash
tracecarbon export traces --db data/tracecarbon.db --service storefront --order asc --out traces.csv
curl -sS "http://127.0.0.1:8420/api/v1/export/traces?status=error&order=asc" -o tracecarbon-traces.csv
```

Evidence semantics: `current_allocated_joules` and `current_allocated_kwh` report only
the current stored total from the `allocations` table for each trace. Those totals are
allocation policy outputs rather than direct span measurements, and they are never summed
across historical allocation runs or competing policies. Leading spreadsheet formula
characters (`=`, `+`, `-`, `@`, tab, CR) in string cells (`root_name`, `root_service`,
`services`, etc.) are prefixed with `'`.
