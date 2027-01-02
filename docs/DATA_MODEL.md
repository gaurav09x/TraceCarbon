# Data Model

Schema version string: `1.0` (`SCHEMA_VERSION`). Database migration version: `3`.
Both are exposed by `/api/v1/health`. Models use Pydantic v2 with `extra="forbid"`.

## Entity map

```mermaid
erDiagram
    SPANS {
        text span_id PK
        text trace_id
        text parent_span_id
        text service_name
        text start_time
        text end_time
        text resource
    }
    OBSERVATIONS {
        text observation_id PK
        text source
        text adapter
        text measurement_type
        real normalized_value
        text normalized_unit
        text evidence_class
        text target
        text quality
        text payload
    }
    ALLOCATION_RUNS {
        text run_id PK
        text policy
        text window_start
        text window_end
        text payload
    }
    ALLOCATIONS {
        text allocation_id PK
        text run_id
        text observation_id
        text trace_id
        text span_id
        text evidence_class
        real allocated_joules
        text payload
    }
    ALLOCATION_HISTORY {
        text allocation_id PK
        text run_id
        text policy
        text observation_id
        text trace_id
        text span_id
        real allocated_joules
        text payload
    }
    SCI_REPORTS {
        text report_id PK
        text status
        real result_value
        text created_at
        text payload
    }
    ALLOCATION_UNATTRIBUTED {
        text observation_id PK
        text run_id
        text policy
        text policy_version
        text service_name
        text window_start
        text window_end
        real joules
        text payload
    }
    SPANS ||--o{ ALLOCATIONS : "span_id"
    OBSERVATIONS ||--o{ ALLOCATIONS : "observation_id"
    ALLOCATION_RUNS ||--o{ ALLOCATIONS : "run_id"
    ALLOCATION_RUNS ||--o{ ALLOCATION_HISTORY : "run_id"
    OBSERVATIONS ||--o{ ALLOCATION_HISTORY : "observation_id"
    OBSERVATIONS ||--o| ALLOCATION_UNATTRIBUTED : "observation_id"
    ALLOCATION_RUNS ||--o{ ALLOCATION_UNATTRIBUTED : "run_id"
```

Relationships are logical (by id and query); SQLite foreign keys are enabled but the
schema does not declare FK constraints, so replacing allocations for an observation is a
simple delete-then-insert in a transaction. `sci_reports` and correlation results are not
linked by foreign key: SCI inputs are user-supplied values that *may* summarise ledger
data, and their provenance is preserved in the report payload.

## `spans` — received trace spans

| Column | Notes |
|---|---|
| `span_id` (PK) | Hex span id; duplicate delivery ignored |
| `trace_id` | Hex trace id, indexed |
| `parent_span_id` | Null for a root span |
| `name`, `kind`, `service_name` | From OTLP; `service.name` defaults to `unknown_service` |
| `start_time`, `end_time`, `duration_ms` | UTC ISO-8601 text; nanosecond precision reduced to microseconds by `datetime` |
| `status_code` | `STATUS_CODE_UNSET` / `OK` / `ERROR` |
| `attributes`, `resource_attributes` | Redacted JSON objects (allow-listed keys) |
| `resource` | JSON `ResourceIdentity` used for correlation |
| `scope_name`, `scope_version`, `ingested_at` | Instrumentation scope metadata and receive time |

`ResourceIdentity` fields: `service_name`, `service_namespace`, `service_instance_id`,
`deployment_environment`, `host_name`, `host_id`, `container_id`, `container_name`,
`k8s_pod_name`, `k8s_namespace`, `k8s_node_name`, `k8s_container_name`,
`k8s_deployment_name`, `process_pid`, `process_owner`, `cloud_provider`, `cloud_region`,
`cloud_platform`. `container_id` has runtime prefixes (`docker://`, `containerd://`, …)
stripped on construction.

Indexes: `trace_id`; `(service_name, start_time)`; `start_time`.

## `observations` — raw measurements and estimates

Two representations of the same quantity are kept:

* `value` + `unit` — exactly what the source reported.
* `normalized_value` + `normalized_unit` — converted to the dimension's base unit
  (`J`, `W`, `gCO2e`, `gCO2e/kWh`). Derived deterministically and labelled as derived in
  the API detail endpoint.

| Field | Notes |
|---|---|
| `observation_id` (PK) | `obs_` + first 16 hex of SHA-256 over source, version, adapter, type, value, unit, start, end, target, raw reference — re-import is idempotent |
| `source`, `source_version`, `adapter` | Source tool name, checked version, adapter id |
| `measurement_type` | `energy`, `power`, `carbon_emissions`, `carbon_intensity` |
| `period_start`, `period_end`, `sampled_at` | Half-open `[start, end)`; `end > start` enforced |
| `direct_measurement` | Whether the source reads a meter/counter directly |
| `method` | `measured_platform_telemetry`, `measured_hardware_counter`, `modeled_estimate`, `synthetic_fixture` |
| `evidence_class` | Derived from `method` + `direct_measurement`; contradictions rejected |
| `collection_method` | Human-readable description of how the source collected the value |
| `target` | JSON `ResourceIdentity` naming the resource the observation applies to |
| `hardware` | Optional source metadata (CPU model, meter, zone, metric, …) |
| `quality` | `grade` (`high`/`medium`/`low`/`unknown`), `warnings[]`, `limitations[]` |
| `raw_reference` | `source_file`, `row`, `imported_from`, `extra` (e.g. original timestamp, metric; for fetched Kepler snapshots also `query_url`, `promql`, `query_start`, `query_end`, `query_step`). The deterministic `observation_id` hashes this object, so fetched provenance must not contain wall-clock fetch times |
| `payload` | Full versioned `MeasurementObservation` JSON used to rehydrate models |

Indexes: `(period_start, period_end)`; `source`; `evidence_class`.

### Evidence classes

| Class | Meaning | Example |
|---|---|---|
| `measured` | Direct reading from a hardware counter or platform telemetry | Kepler/PowerJoular power snapshot |
| `estimated` | Derived by a model or from proxies, not directly measured | CodeCarbon row, generic JSON marked modelled |
| `allocated` | A policy-produced share of an observation; only on `AllocationRecord` | Span share from `concurrent-equal-share/v1` or `cpu-time-weighted/v1` |
| `synthetic` | Generated fixture, not a measurement of any real system | `synthetic.fixture` demo rows |

## `allocation_runs`

One row per execution of an allocation policy. `payload` is the `AllocationRun` JSON:
window, counts, matched energy, allocated total, unattributed total, conservation ratio,
policy/version, `policy_parameters` (effective parameters of the selected policy, `{}`
for payloads stored before v0.2), engine version, warnings and a list of unattributed
slices. Runs are an append-only audit history; a new run for the same observations
replaces those observations' rows in `allocations` regardless of which policy produced
them, but does not delete old runs. The payload's `unattributed` list is also the
per-run archive for unattributed slices, because the current-state
`allocation_unattributed` table replaces them on rerun.

## `allocations`

One row per (observation, span) share. `evidence_class` is always `allocated`.
`allocated_joules` is the sum of the slices assigned to that span. `payload` holds the
full `AllocationRecord` including `policy`, `policy_version`, `policy_parameters`
(default `{}` for payloads stored before v0.2), `basis` (policy-specific), `inputs`
(observation window, energy, active counts, and `span_weight` /
`span_weight_source`), `quality` (grade capped at `medium`), `assumptions`,
`limitations`, `target_basis`, and `engine_version`. Current shares for an observation
always come from its latest run; filter records by `policy` to inspect a specific policy.

Indexes: `trace_id`, `span_id`, `service_name`, `run_id`, `observation_id`.

## `allocation_history` (migration 3)

Append-only archive with one row per allocation share ever produced, using the same
columns and full `AllocationRecord` payload as `allocations` (`allocation_id` PK,
`run_id`, `policy`, `observation_id`, `trace_id`, `span_id`, `service_name`,
`policy_version`, `allocated_joules`, `evidence_class`, `payload`, …). Indexes:
`run_id`, `observation_id`, `trace_id`, `span_id`, `service_name`.

`Database.replace_allocations` inserts every new record into both `allocations`
(current state) and `allocation_history` (archive) in the same transaction, holding the
same `AllocationRecord` object generated once by `allocate()`; re-writing the same
record ids is ignored rather than duplicated. A rerun therefore never changes an earlier
run's archived shares. Migration v3 creates the table and backfills it from the rows
that are current in `allocations` at upgrade time. Per-span shares from earlier runs
that were overwritten before the upgrade cannot be recovered; those older runs keep their
`allocation_runs` payload (including unattributed slices) but have no archived shares.
The archive is read-only through `GET /api/v1/allocations/runs/{run_id}`,
`tracecarbon export allocations --run-id`, `GET /api/v1/export/allocations?run_id=...`,
and per-run unattributed export from the run payload.

## `allocation_unattributed` (migration 2)

Current-state projection of the unattributed slices from the latest run that touched each
observation. One row per observation at most (`observation_id` PK): `run_id`, `policy`,
`policy_version`, `service_name` (the observation target's service label), `window_start`,
`window_end`, `joules` and the full `UnattributedSlice` JSON in `payload`. Indexes:
`run_id`, `policy`.

`Database.replace_allocations` deletes rows for every touched observation id and inserts
the run's unattributed slices in the same transaction as `allocations`, so a run can never
leave a stale unattributed slice from another policy or an earlier run. `allocation_runs`
remains the append-only history, and its payload keeps each run's own unattributed slices
for per-run export. Migration v2 backfills this table from stored run
payloads: an observation that still has current allocation rows takes its slice only from
the run that produced those rows; an observation with no current rows takes the slice from
the most recent run that recorded one.

## `sci_reports`

`report_id` is `sci_<uuid hex>`; `status` is `complete` or `incomplete`; `result_value` is
the SCI value in `gCO2e per <functional unit>` when complete, otherwise null. `payload`
holds the complete `SCIReport`:

* specification version, citation, ISO reference
* the full validated `inputs` (`SCICalculationRequest`)
* `normalized` inputs in kWh / gCO2e/kWh / gCO2e, or null where missing
* `missing_inputs`, `warnings`, `steps[]` (each with formula, value, unit)
* `operational_emissions_g`, `embodied_emissions_g`, `total_emissions_g`, `result`
* `assumptions`, `limitations`, `disclaimer`, `engine_version`, `created_at`
* `report_sha256` — SHA-256 of the canonical payload (specification, status, inputs,
  normalized, missing inputs, warnings, steps, emissions, result). `created_at`,
  `report_id` and the hash itself are excluded, so identical inputs produce the same hash.

## Derived read-only projections (not stored)

Some API responses add values computed from the stored ledger at request time. They are
clearly separate from stored evidence and change when new spans or observations arrive:

| Where | Field | Rule |
|---|---|---|
| `GET /api/v1/measurements/{observation_id}` | `derived_scalar` | Power × window duration (or the equivalent single-window derivation) for the allocation engine; labelled computed, never written to `observations` |
| `GET /api/v1/measurements/{observation_id}` | `coverage` | Windows of the same source, measurement type and exact target JSON are merged as half-open intervals. Gaps are reported only *between* the first and last stored window; nothing is claimed before or after them. `missing_intervals` is capped at 20 with `missing_intervals_total` and `missing_intervals_truncated` |
| `GET /api/v1/measurements/{observation_id}` | `correlation` | Spans currently matching this observation under the correlation rules, grouped into up to 20 recent traces (`traces_truncated`); spans for which this observation is only an ambiguous candidate are counted separately (`ambiguous_spans`) |
| `GET /api/v1/allocations/{allocation_id}` | — | Returns one stored current `AllocationRecord`; `404` when unknown |
| `GET /api/v1/allocations/runs/{run_id}` | `run`, `allocations`, `total`, `limit`, `offset`, `note` | One append-only run payload plus its `allocation_history` shares (paginated, read-only); `404` when the run is unknown, empty `allocations` for a pre-v3 run with no archived shares |
| `GET /api/v1/allocations/by-service` | `services`, `unattributed`, `unallocated_observations`, `totals_by_policy`, `policies` | Read-only grouping of current shares by `(service, policy)` and observation window; unattributed energy from `allocation_unattributed`; conservation per policy; never summed across policies or overlapping observation windows |

The underlying tables (`observations`, `allocations`, `sci_reports`, …) never contain
these projections.

## CSV exports (read-only)

The [allocation run time series](API.md#allocation-runs-over-time) exports one summary
per retained run in `(created_at, run_id)` order, with the policy and share history
on each row. The three detail exports below show current state by default.
`allocations` and `unattributed` also accept `run_id` (CLI `--run-id`, API `?run_id=...`)
to export one archived run instead.

| Kind | Source | CLI / API | Fixed columns |
|---|---|---|---|
| `observations` (`OBSERVATION_COLUMNS`) | `observations` | `tracecarbon export observations` · `GET /api/v1/export/observations` | `observation_id`, `schema_version`, `source`, `source_version`, `adapter`, `measurement_type`, `value`, `unit`, `normalized_value`, `normalized_unit`, `period_start`, `period_end`, `window_duration_seconds`, `sampled_at`, `direct_measurement`, `method`, `evidence_class`, `collection_method`, `quality_grade`, `quality_warnings`, `quality_limitations`, `target_label`, `service_name`, `service_namespace`, `service_instance_id`, `deployment_environment`, `host_name`, `host_id`, `container_id`, `container_name`, `k8s_pod_name`, `k8s_namespace`, `k8s_node_name`, `k8s_container_name`, `k8s_deployment_name`, `process_pid`, `process_owner`, `cloud_provider`, `cloud_region`, `cloud_platform`, `hardware`, `raw_source_file`, `raw_row`, `raw_imported_from`, `raw_extra`, `created_at` |
| `allocations` (`ALLOCATION_COLUMNS`) | `allocations` (or `allocation_history` with `run_id`) joined to its observation | `tracecarbon export allocations [--run-id]` · `GET /api/v1/export/allocations[?run_id=...]` | `allocation_id`, `schema_version`, `run_id`, `policy`, `policy_version`, `policy_parameters`, `observation_ids`, `observation_source`, `observation_period_start`, `observation_period_end`, `observation_measurement_type`, `observation_value`, `observation_unit`, `observation_normalized_value`, `observation_normalized_unit`, `observation_evidence_class`, `trace_id`, `span_id`, `service_name`, `target_basis`, `allocated_joules`, `allocated_unit`, `allocated_kwh`, `evidence_class`, `basis`, `inputs`, `quality_grade`, `quality_warnings`, `quality_limitations`, `assumptions`, `limitations`, `engine_version`, `computed_at` |
| `unattributed` (`UNATTRIBUTED_COLUMNS`) | `allocation_unattributed` (or one run payload's `unattributed` list with `run_id`) joined to its observation | `tracecarbon export unattributed [--run-id]` · `GET /api/v1/export/unattributed[?run_id=...]` | `observation_id`, `window_start`, `window_end`, `service_name` (observation target label only), `policy`, `policy_version`, `run_id`, `unattributed_joules`, `unattributed_kwh`, `observation_source`, `observation_measurement_type`, `observation_evidence_class` |

Serialization rules: UTF-8 without BOM, `\n` line endings, minimal CSV quoting, floats as
Python `repr`, booleans as `true`/`false`, UTC ISO-8601 datetimes, dict/list cells as
compact sorted JSON (`observation_ids`, `inputs`, etc.). Observation rows order by
`(period_start, observation_id)`; allocation rows by `(observation period_start or
computed_at, observation_id, service_name, span_id, allocation_id)`; unattributed rows by
`(window_start, window_end, observation_id)`. Filters: `start`/`end` select overlapping
observations but always export the full stored window; `source`, `service`, `policy`,
`measurement_type`, `evidence_class` narrow rows (unattributed `service` filters on the
slice's observation-label text). Observation exports also support `host` (target
`host_name` or `host_id`) and `container_id` (target `container_id`). See the
[observation export filters](API.md#observation-export-filters) for the API and CLI names.
Without `run_id`, only current shares/slices are
exported (the same state the by-service breakdown reads). With `run_id`, rows come only
from that run's archived shares or payload, joined to whatever observations survive;
the run must exist (`404` in the API, CLI exit `2`), and a pre-v3 run without archived
shares yields a header-only allocations CSV. Rows from different runs, policies or
observation windows are never summed.
`allocated_kwh` and `unattributed_kwh` are derived as joules / 3,600,000; all other
numeric fields are stored/derived as labelled in the column names.

## Retention (`tracecarbon prune`)

`Database.prune(cutoff)` deletes rows whose age predicate is **strictly** less than the
cutoff (`period_end`, `end_time`, `window_end` or `created_at`), in one transaction and in
this order: `allocations` and `allocation_unattributed` (when the parent observation's
`period_end < cutoff` or the observation row is missing), `allocation_history` (when its
observation is old/missing **or** its allocation run is old/missing), `observations`,
`spans`, `allocation_runs`, `sci_reports`. A row exactly at the cutoff is kept. `--dry-run` uses the
same predicates for counts without modifying the database; `VACUUM` runs only after commit
when requested. There is no schema change and no soft-delete flag. Operator details and
caveats are in [SECURITY.md](SECURITY.md); opt-in cron/systemd templates are in
[RETENTION.md](RETENTION.md).

## Units

| Dimension | Base unit | Supported units (examples) |
|---|---|---|
| Energy | `J` | `uJ`, `J`, `kJ`, `MJ`, `Wh`, `kWh`, `MWh` |
| Power | `W` | `W`, `mW`, `kW`, `MW` |
| Carbon mass | `gCO2e` | `gCO2e`, `kgCO2e`, `tCO2e`, `mgCO2e` |
| Carbon intensity | `gCO2e/kWh` | `gCO2e/kWh`, `kgCO2e/kWh`, `gCO2e/Wh`, `kgCO2e/MWh`, `tCO2e/MWh` |

Unknown units and dimension mismatches raise validation errors (API `422`).

## Determinism and idempotency

* Spans: primary key `span_id`, `INSERT OR IGNORE`.
* Observations: deterministic `observation_id`.
* Allocation: delete rows for touched observation ids (shares and current unattributed
  slices) + insert new shares and append the same records to `allocation_history`
  (`INSERT OR IGNORE` on `allocation_id`) + insert run in a single transaction.
* SCI: `report_sha256` over canonical content; every calculation stores a new report id
  with the same hash for identical inputs.
