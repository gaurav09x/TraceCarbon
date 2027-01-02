# Measurement and Attribution

This document describes how a number enters TraceCarbon, how it is correlated to spans and
how it is allocated. The guiding rule: **an allocated share is never called a
measurement**.

## 1. Measurement model

A `MeasurementObservation` is one quantity for one target over one half-open window
`[period_start, period_end)`.

| Field group | Fields |
|---|---|
| What was reported | `value`, `unit` |
| Derived normalisation | `normalized_value`, `normalized_unit` (base units J, W, gCO2e, gCO2e/kWh) |
| Who reported it | `source`, `source_version`, `adapter`, `collection_method` |
| How reliable it is | `method`, `direct_measurement`, `evidence_class`, `quality` |
| Where it applies | `target` (`ResourceIdentity`), `hardware` |
| When | `period_start`, `period_end`, `sampled_at` |
| Where it came from | `raw_reference` (`source_file`, `row`, `imported_from`, `extra`) |

### Evidence-class rule

```
method == synthetic_fixture                               -> synthetic
direct_measurement and method in (measured_platform_telemetry,
                                  measured_hardware_counter) -> measured
otherwise                                                 -> estimated
```

`evidence_class` is derived, not chosen. An adapter (or generic JSON) that supplies a
contradictory class raises a validation error. `allocated` is reserved for
`AllocationRecord` and cannot be assigned to an observation.

### Base units

Energy is stored in joules, power in watts, carbon mass in gCO2e and carbon intensity in
gCO2e/kWh. A 1 kWh reading is stored as `value=1, unit="kWh"` and
`normalized_value=3600000, normalized_unit="J"`. For a power observation the window energy
used by allocation is `normalized_value (W) × duration_seconds`, which is a **derived**
scalar and shown as such (with the constant-average-power assumption) in the API detail
endpoint.

## 2. Adapters

Adapters are pure functions from text to observations. They never call the network,
never read the database and never modify the input. The CLI and API use the same parsers.

| Adapter id | Source / version checked | Input | Evidence class | Quality | Notes |
|---|---|---|---|---|---|
| `codecarbon-csv` | CodeCarbon v3.3.3 (MIT), checked 2026-12-27; real v3.3.3 run checked 2026-12-29 | `emissions.csv` | `estimated` | medium | Uses `energy_consumed` (kWh) or falls back to `cpu_energy + gpu_energy + ram_energy`. CodeCarbon is a tracked-run estimate; RAM power is modelled. `timestamp` + `duration` gives the window. CodeCarbon 3.3.3 writes the timestamp as **local wall-clock time with no offset** (`datetime.now().strftime(...)` in `emissions_tracker.py`); naive timestamps are read as UTC unless `--utc-offset` / `utc_offset` names the producing host's offset. Hostname is not in the CSV and must be supplied by the operator. |
| `powerjoular-csv` | PowerJoular 2.0.0 (GPL-3.0, **format only**), checked 2026-12-27; real v2.0.0 Windows run checked 2026-12-29 | System CSV or process CSV | `measured` | medium | Each pair of consecutive samples becomes a window at average power `P` watts. System file uses `Total Power`; process file uses `CPU Power`. `CPU Usage` is retained in raw reference. Gaps larger than 3× median are flagged in warnings. Process files write `-1.0000` in both value columns when the monitored process cannot be read; those sentinel samples are skipped and counted, intervals touching them are not imported, and a file with only sentinel samples is refused. PowerJoular 2.0.0 writes Unix epoch seconds; naive ISO timestamps follow `--utc-offset`. |
| `kepler-prometheus` | Kepler v0.14.3 (Apache-2.0), checked 2026-12-27; metric/label reference and Prometheus query API re-checked 2026-12-29 | Prometheus text exposition snapshot with explicit millisecond timestamps | `measured` | medium | Reads one cumulative counter (default `kepler_container_cpu_joules_total`) for one `--metric` and one `--zone`. Consecutive samples for the same label set produce a delta; negative deltas (counter reset) are skipped with a warning. Labels map to `container_id`, `container_name`, `pod`, `node`, `zone`. Label values are unescaped in one pass (`\\`, `\"`, `\n`). A snapshot for this adapter can be produced by the separate HTTP fetcher below. |
| `scaphandre-prometheus` | Scaphandre v1.0.3 (Apache-2.0), checked 2026-12-29 | Prometheus text exposition snapshot with explicit millisecond timestamps | `measured` for host energy/power; `estimated` for per-process power | medium (host); low (process) | Reads `scaph_host_energy_microjoules` (counter Δ → J), `scaph_host_power_microwatts` and `scaph_process_power_consumption_microwatts` (gauge → W, left sample held over `[t_i, t_{i+1})`). Omit `--metric` (or pass `all`) to import every supported metric present; otherwise one supported metric name filters. Requires ≥ 2 timestamped samples per series. Scaphandre's own `/metrics` exporter writes **no timestamps** (verified in `src/exporters/prometheus.rs` at v1.0.3), so only a Prometheus-stored/federated/exported snapshot works; untimestamped input is refused with an explanation. Host energy/power are sensor/platform telemetry. Scaphandre computes per-process power as host power change × the process's CPU-usage share between scrapes, so the adapter stores it as `estimated` / `modeled_estimate`, `direct_measurement=false`, quality `low`, and says so in every limitation list. |
| `scaphandre-json` | Scaphandre v1.0.3 (Apache-2.0), `src/exporters/json.rs` checked 2026-12-31 | JSON exporter report array (`host.consumption` and `consumers[].consumption` in microwatts, epoch-second timestamps, optional container metadata and full cmdline) | `measured` for host power; `estimated` for per-process power | medium (host); low (process) | Reads the complete JSON array written by `scaphandre --exporters json` after a timed run or clean Ctrl+C. Each report is a gauge sample; the left sample is held over `[sample_i, sample_i+1)` and the final sample is dropped. `host.consumption` becomes host power (platform telemetry, measured); `consumers[].consumption` is Scaphandre's modelled process share (host power delta x CPU usage share), recorded as `estimated` / `modeled_estimate`, `direct_measurement=false`. Consumers map `container.id`/`name` to container identity and `pid`/`exe` to process identity; the JSON exporter has no Kubernetes labels, so those require explicit identity options. Only the top N consumers per report are present (default 10); missing intervals are not interpolated. `cmdline` is always stored as `[redacted]`. `--metric` may select `scaph_host_power_microwatts` or `scaph_process_power_consumption_microwatts`. |
| `green-metrics-tool-export` | Green Metrics Tool v5.0, checked 2027-01-02 | Run and phase statistics JSON | `measured` for MCP, `estimated` for XGBoost and containers | unknown | [Runtime only](#green-metrics-tool-v50), host required |
| `generic-json` | TraceCarbon schema v1 | JSON array or `{"observations": [...]}` | derived from `method` + `direct_measurement` | caller-supplied | For custom instrumentation. The caller declares method and directness; a contradictory `evidence_class` is rejected. |
| `synthetic.fixture` | internal | n/a | `synthetic` | unknown | Demo generator only; every observation carries the synthetic warning and limitations. |

The `spanergy` adapter is listed as `planned` in `/api/v1/adapters` and cannot be imported yet.

### Timestamps without an offset (`--utc-offset` / `utc_offset`)

Epoch-based sources (Kepler and Scaphandre Prometheus snapshots in milliseconds, PowerJoular
2.0.0 CSV in seconds) are timezone-independent. CSV/JSON sources may instead carry a
timezone-less ISO timestamp: CodeCarbon 3.3.3 writes local wall-clock time, and a generic
exporter may do the same. Import options accept `utc_offset` (CLI `--utc-offset`, API form
field `utc_offset`; `Z`, `±HH:MM` or `±HHMM`, range −14:00..+14:00). It is applied **only**
when a timestamp has no offset of its own; timestamps that already carry `Z` or an offset
are never rewritten. When omitted, naive timestamps are read as UTC — the historical
behaviour. `utc_offset` does not change the stored schema: windows are always stored in
UTC. The option is validated on `ImportOptions` creation, so a malformed value is API `422`
and CLI exit 2 before any parsing.

### Prometheus HTTP snapshot fetchers (`fetch.py`; Kepler `fetch kepler` / `POST /api/v1/fetch/kepler`, Scaphandre `fetch scaphandre` / `POST /api/v1/fetch/scaphandre`)

Fetchers are deliberately **not** adapters. They are the only outbound network code in the
package (Kepler and Scaphandre), and each converts a Prometheus-compatible
`/api/v1/query_range` response into the same timestamped Prometheus text snapshot a user
could save and import by hand, which is then parsed by the unchanged pure adapter.

* **Request:** exactly one `GET <base>/api/v1/query_range` with `query=<metric>{zone="<zone>"}`
  (default `kepler_container_cpu_joules_total`, default zone `package`), RFC 3339 UTC
  `start`/`end` from the operator's ISO-8601 input, and the operator's explicit `step`
  (Prometheus duration such as `15s`/`1m30s` or number of seconds). The base URL may be a
  Prometheus origin or a full `/api/v1/query_range` URL; a path prefix is preserved.
* **Why one zone:** Kepler documents that RAPL `zone` values overlap (`psys` contains
  `package`, which contains `core`/`uncore`/`dram`; DRAM is a zone rather than a separate
  metric since Kepler 0.10). The query always pins one `zone`, so overlapping zones are
  never summed.
* **Validation before any request:** `http`/`https` only, a host is required, credentials in
  the URL are refused, a query string or fragment on the base URL is refused, the metric
  name must be a valid Prometheus metric name, `zone` must be non-empty, `step` must be a
  positive Prometheus duration or seconds value and not larger than the range, `end` must
  be later than `start`, and timeout must be within 60 s.
* **Response handling:** redirects are refused; the HTTP timeout defaults to 10 s; the body
  is capped at `TRACECARBON_MAX_IMPORT_BYTES` (default 25 MiB), checked against
  `Content-Length` when present and while streaming. The JSON must have `status:
  "success"` with `data.resultType == "matrix"` and a list `data.result`; Prometheus error
  payloads, HTTP errors, non-JSON, wrong result types and malformed series are upstream
  failures. Non-finite samples (`NaN`, `+Inf`, `-Inf`) are skipped and counted; an empty
  result or a result with no finite samples is refused. Server-side `timeout` is not sent.
* **Snapshot rendering:** one `# TYPE <metric> counter` header plus comment lines naming the
  query URL, PromQL, start, end and step; series sorted by label set; labels sorted by name,
  `__name__` dropped, values escaped per the Prometheus text format; values written as
  returned by Prometheus; timestamps converted to integer milliseconds. Series with
  duplicate labels in one response are merged by timestamp.
* **Provenance:** every observation produced from the fetched snapshot carries
  `raw_reference.extra.query_url`, `promql`, `query_start`, `query_end` and `query_step`
  alongside the adapter's `metric`, `labels`, counter endpoints and sample timestamps.
  These values are deterministic for the same request, so re-fetching the same range stores
  duplicate observations rather than new ones. No fetch-time wall-clock value is stored.
* **Limits:** a fetched snapshot is a series of cumulative counter samples; the adapter
  still requires at least two samples per series and skips resets. If the step or range
  yields only one sample per series, the fetch succeeds but import fails with the adapter's
  "no energy deltas" error (API `422`, CLI exit 2). A short range or a sparse scrape can
  therefore return a valid response with no usable windows. The fetcher does not paginate,
  query multiple zones, or compute power — it converts counter deltas to energy in joules,
  exactly like the file adapter.

### Scaphandre HTTP snapshot fetcher (`fetch.py`, CLI `fetch scaphandre`, `POST /api/v1/fetch/scaphandre`)

The Scaphandre path reuses the same bounded HTTP client (`_http_get_text`, no redirects,
timeout max 60 s, `TRACECARBON_MAX_IMPORT_BYTES` response cap) and the same range/step
validation as Kepler. It differs in three ways:

* **One explicit metric per fetch:** the operator selects exactly one of
  `scaph_host_power_microwatts` (default), `scaph_host_energy_microjoules` or
  `scaph_process_power_consumption_microwatts`. The fetcher issues **one** `GET
  <base>/api/v1/query_range` with `query=<metric>` (no label selector, no `zone`). There is
  no implicit fan-out across metrics; an unsupported metric name is a request error
  (`422` / CLI exit 2) raised before any network I/O. This deliberately avoids summing
  overlapping host/process series or guessing which of Scaphandre's metrics the operator
  wants.
* **Correct snapshot type:** `scaph_host_energy_microjoules` is rendered with `# TYPE
  <metric> counter`; the two power gauges are rendered with `# TYPE <metric> gauge`.
  Labels, escaping, sorted series, millisecond timestamps, non-finite skipping and headers
  (`query_url`, `query`, `start`, `end`, `step`) are identical to the Kepler renderer.
* **Provenance and import semantics:** `ScaphandreFetchResult.provenance()` stores
  `query_url`, `promql`, `query_start`, `query_end` and `query_step` in
  `raw_reference.extra`, merged under the adapter's own keys by
  `service.import_scaphandre_fetch`. The snapshot is imported through the unchanged
  `scaphandre-prometheus` adapter in `scaphandre.py`, so evidence class is decided there:
  host power is `measured` / `measured_platform_telemetry` (gauge, medium), host energy is
  `measured` / `measured_hardware_counter` (counter deltas, medium), and per-process power
  is `estimated` / `modeled_estimate` (gauge, low, `direct_measurement=false`).
* **Identity:** Scaphandre's Prometheus series do not carry a host identity label, so host
  metrics require `--host`/`--host-id` (CLI) or `host`/`host_id` (API); process metrics can
  derive identity from `pid`/`exe` and optional container/Kubernetes labels. Explicit
  identity options override labels. Identity resolution stays in the adapter.
* **Limits:** at least two timestamped samples per series are required, so a range/step
  returning one sample per series fetches successfully but fails import (`422` / exit 2).
  A raw Scaphandre `/metrics` scrape still has no timestamps; the fetcher relies on
  Prometheus storing scrape timestamps. `cmdline` and credential-like labels are redacted
  by the adapter. The fetcher sends `User-Agent: tracecarbon-scaphandre-fetch`.

### Scaphandre identity and label handling

Series labels map to resource identity as follows: `container_id` → `container_id`
(runtime prefix stripped by the schema normaliser); `container_names` → `container_name`
(leading `/` removed; first name if several); `kubernetes_pod_name` → `k8s_pod_name`;
`kubernetes_pod_namespace` → `k8s_namespace`; `kubernetes_node_name` → `k8s_node_name` and,
unless overridden, `host_name`; for process power only, `pid` → `process_pid`. Explicit
importer options (`--host`, `--container-id`, `--service`, …) override labels. `instance`
is kept only as a label and is never assumed to be a host. `exe` is retained in `hardware`.
Free-form `cmdline` and any label whose key looks credential-like (`secret`, `token`,
`password`, `credential`, `api_key`, `authorization`, `cookie`, `command`) are stored as
`[redacted]` in both `hardware.labels` and `raw_reference.extra.labels`. Series carrying no
host, container or process identity are rejected rather than stored untargeted.

### Green Metrics Tool v5.0

`green-metrics-tool-export` reads the energy totals of **one** GMT run. It needs two saved
JSON responses because the single-run statistics give totals but not their start and end
times. For the same run id, save `GET /v2/run/{run_id}` as `run.json` and
`GET /v1/phase_stats/single/{run_id}` as `stats.json`. This local command packages the
two `data` objects for TraceCarbon and omits the other run metadata:

```sh
jq -s '{run: (.[0].data | {id, phases, failed}), phase_stats: .[1].data}' run.json stats.json > runtime.json
tracecarbon import green-metrics-tool-export runtime.json --host bench-01 --db bench.db
```

The JSON wrapper is a TraceCarbon convention, not a native GMT endpoint. Use `--host` or
`--host-id` to identify the machine in your traces. A GMT machine number is not an
OpenTelemetry host id. The adapter keeps the host and uses GMT's detail names for
containers. It does not copy service or process labels onto a whole-machine reading.

The parser matches `run.id` to the sole `phase_stats.comparison_identifiers` entry and
takes the `[RUNTIME]` phase's `start` and `end` as Unix microseconds. It reads
`phase_stats.data["[RUNTIME]"].data[metric].data[detail].data[run_id].mean`. This is
the value of a single run's `TOTAL`, in `uJ`, normalised to joules. The raw reference
keeps the run id, phase, metric and detail name. Other phases, power series, component
counters and the baseline-inclusive slice metric are ignored.

| Metric | Detail | Interpretation |
|---|---|---|
| `psu_energy_ac_mcp_machine` | `[MACHINE]` | Whole-machine reading from the [MCP meter](https://docs.green-coding.io/docs/measuring/metric-providers/psu-energy-ac-mcp-machine/) |
| `psu_energy_ac_xgboost_machine` | `[MACHINE]` | Whole-machine [model estimate](https://docs.green-coding.io/docs/measuring/metric-providers/psu-energy-xgboost-machine/) |
| `psu_energy_cgroup_container` | Container name | [Estimated share](https://docs.green-coding.io/docs/measuring/measuring-containers/) of energy above baseline, apportioned by CPU use |

**Do not add these observations together.** They describe overlapping scopes. To import
one series, pass its exact name with `--metric`. The [example](../examples/green-metrics-tool/runtime.json)
is hand-written and carries `"synthetic": true`, which makes every observation synthetic.
Use a separate demo database for that file.

Format checked 2027-01-02 against GMT v5.0 (2026-12-09):
[API responses](https://github.com/green-coding-solutions/green-metrics-tool/blob/v5.0/api/scenario_runner.py),
[statistics structure](https://github.com/green-coding-solutions/green-metrics-tool/blob/v5.0/api/api_helpers.py),
[phase totals](https://github.com/green-coding-solutions/green-metrics-tool/blob/v5.0/lib/phase_stats.py)
and [units](https://docs.green-coding.io/docs/general-info/units-and-dimensions/).

### Licence notes

* CodeCarbon (MIT), Kepler (Apache-2.0) and Scaphandre (Apache-2.0) are permissively
  licensed; only their exported text formats are read.
* PowerJoular is **GPL-3.0**. TraceCarbon contains no PowerJoular code; it parses CSV text
  the operator exports from PowerJoular.
* Green Metrics Tool is **AGPL-3.0**. No code is copied or linked. The adapter reads exported data only.
* Spanergy is research prior art. Its allocation idea is reimplemented independently and
  documented as prior art in [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md) (ADR-007).

## 3. Correlation (identity + time)

Correlation decides which observation **could** apply to a span. It is computed on demand
from stored spans and observations and is not stored.

### Identity tiers

From strongest to weakest:

| Rank | Basis | Rule |
|---|---|---|
| 5 | `container_id` | Both sides must have it; values must be equal after runtime-prefix stripping. Conflict → no match. |
| 4 | `pod_name` (`k8s.pod.name`) | Names must match; if both sides have `k8s.namespace.name` or `k8s.container.name`, those must also match. Conflict → no match. |
| 3 | `host_id` / `host_name` | Both sides must have the value; conflict → no match. |
| 1 | `service_name` | Only when the observation carries **no** container, pod or host identity and names match. |

Additional rules:

* A container- or pod-scoped observation (has `container_id` or `k8s_pod_name`) **never**
  matches a span that has neither container id nor pod name. There is no fallback to host
  or service for container-scoped measurements.
* A host-scoped observation (has `host_id` or `host_name`) never falls back to service
  name when the span has no matching host.
* If both container and pod identities exist and match at different tiers, the strongest
  matching tier is used.
* Matching uses only the strongest tier that matches for a span. Weaker tiers are ignored
  even if they would also match.
* If the strongest tier matches observations with more than one distinct target, the
  result is `ambiguous`.

### Time overlap

Windows are half-open `[start, end)`. A span with positive duration overlaps an
observation when `min(span_end, obs_end) − max(span_start, obs_start) > 0`. An observation
that ends exactly when a span starts does not overlap. A zero-duration span is treated as
a point and overlaps only if `obs_start ≤ t < obs_end`.

### Outcome

`correlate_span` returns one of:

* `correlated` — one or more time-overlapping observations at the winning tier, with at
  most one observation per `(source, measurement_type)` series overlapping each other.
  Matches include basis, overlap seconds, fraction of the observation window inside the
  span window, source, type, value, unit and evidence class.
* `ambiguous` — competing targets at the winning tier, or two overlapping observations
  from the same source and measurement type (which would double count). Candidate ids are
  listed; nothing is silently picked.
* `unmatched` — no identity match, or identity matched but no time overlap. The reason and
  identity-conflict warnings are preserved.

Coarse matches are labelled: a host-level observation matched to a container/pod span is
still `correlated`, but every warning says it is coarse; a service-name match carries a
warning that instances cannot be distinguished.

## 4. Allocation policies

Correlation says what *could* apply. Allocation says how much of an accepted observation
is assigned to each span, and it records what cannot be assigned.

Policies are versioned, identified by a string such as `concurrent-equal-share/v1`, and
listed with their parameters, assumptions and limitations by
`GET /api/v1/allocation-policies`. The default is `concurrent-equal-share/v1`; v0.2 adds
`cpu-time-weighted/v1`. An unknown policy id is rejected (API `422`, CLI exit code `2`)
rather than falling back to a default.

| Policy id | Slice division | Recorded `basis` |
|---|---|---|
| `concurrent-equal-share/v1` (default) | equal share among active spans | `uniform_window_energy_shared_equally_between_concurrent_spans` |
| `cpu-time-weighted/v1` | proportional to weight, `w_i / Σ w_active` | `uniform_window_energy_shared_between_concurrent_spans_weighted_by_cpu_time_or_duration_proxy` |

Both policies use the same eligibility, precedence, slice sweep, conservation accounting
and unattributed reporting described below; they differ only in how one slice is divided
among the spans active in it.

### Scope of inputs

* Only `energy` and `power` observations with `normalized_value > 0` are allocatable.
  Carbon-emission observations and carbon-intensity inputs are not allocated to spans.
* Observations and spans are filtered to the requested `[window_start, window_end]`
  (overlap for observations via `period_end > start AND period_start < end`; spans via
  `start_time < end AND end_time > start` when bounded).
* A power observation of `P` watts over `D` seconds contributes `P × D` joules as its
  observation energy.

### Eligibility and precedence

For each span, candidate observations must match by identity (`identity_basis` not
`none`) and overlap in time. Among candidate observations the highest identity strength
wins (container before pod before host before service). Inside the winning tier:

* container/pod-scoped targets take precedence over host targets, which take precedence
  over service targets, using each target's scope rank;
* observations are considered from the strongest tier downwards;
* a span may receive shares from several **non-overlapping** windows of the same target
  (consecutive observations);
* if two candidate observations for the same span overlap in time, the later one in the
  ordering (by target key, observation id) is skipped for that span with a warning, so no
  time slice is counted twice;
* when a higher-precedence observation overlaps a lower-precedence one, the lower one is
  only eligible for a span in the time regions not already covered by the higher one.

The implementation resolves these rules per span as a set of eligible
`(observation, clip_start, clip_end)` windows. The run records `observations_skipped`
and warnings when windows are dropped.

### Slice sweep and weighting

For each accepted observation with energy `E` and window `[w0, w1)` of length `L`:

1. Collect boundary points `w0`, `w1` and every clipped span start/end inside the window.
2. Sort and iterate consecutive boundaries `[a, b)`. Skip empty intervals.
3. Active spans are those eligible for this observation with `clip_start ≤ a` and
   `clip_end ≥ b`.
4. `slice_energy = E × (b − a) / L`.
5. If no span is active, add `slice_energy` to the observation's **unattributed** total.
6. Otherwise give each active span `i` the share
   `slice_energy × w_i / Σ w_active`, where `w_i` is the span's weight under the selected
   policy (`w_i = 1` for `concurrent-equal-share/v1`).

Consequences:

* Energy is conserved exactly: for every accepted observation,
  `Σ allocated shares + unattributed energy = E` (up to floating point). The run reports
  `matched_observation_joules`, `allocated_joules_total`, `unattributed_joules_total` and
  `conservation_ratio = allocated / matched`.
* Overlapping spans (concurrent requests, or parent/child pairs) share a slice; they are
  never added. A trace can therefore never be allocated more than the energy in its
  overlapping windows.
* A span covering 10% of an observation window receives at most 10% of the energy (less
  if it shares time with other spans).
* Summing per-span shares of a trace is meaningful as "energy allocated to this trace"
  only under the policy's assumptions. Shares of parent and child are not additive costs.

### `cpu-time-weighted/v1`: weight semantics

`cpu-time-weighted/v1` divides each slice in proportion to a per-span weight. The weight
is a modeled relative weight, **not a measurement of energy**:

* If the span carries the attribute `tracecarbon.cpu_time_ms` (allow-listed by default)
  and its value is a positive finite JSON number (booleans, strings, zero, negatives,
  `NaN` and `Inf` are rejected), the weight is that value in milliseconds. The ready-made
  parameter value is recorded in `policy_parameters.cpu_time_attribute`; the value is
  self-reported by the instrumented service and may be missing, coarse or wrong.
* Otherwise the weight is the span's wall-clock duration in milliseconds, recorded as a
  **documented CPU-time proxy**. Wall-clock duration includes waiting, I/O and scheduling,
  so it is not CPU time. The fallback is recorded in
  `policy_parameters.fallback_weight_basis = "span_duration_ms"`.
* Weights are only comparable **within one slice of one observation** (they are
  normalized by `Σ w_active` there) and are never comparable across observations or runs.
  A span's weight is reported in `inputs.span_weight` (in `ms`) with
  `inputs.span_weight_source` set to `cpu_time_attribute` or `duration_proxy`.
* The policy stores `policy_parameters` on the run and on every record
  (`cpu_time_attribute`, `weight_unit = "ms"`, `fallback_weight_basis`), so an allocation
  is reproducible from its stored metadata.

### Recorded result

Each `AllocationRecord` contains: policy id/version/parameters, observation ids, trace
id, span id, service, `target_basis`, `allocated_joules`, `allocated_unit: "J"`,
`evidence_class: "allocated"`, policy `basis` string, `inputs` (see below), quality
(capped at `medium`, never promoted), assumptions, limitations, engine version and
computed time. `inputs` records the contributing observation details (window, energy,
active counts, slices) plus the span's `span_weight` and `span_weight_source`.
Allocation records stored before v0.2 load with an empty `policy_parameters` mapping.

`AllocationRun` records window, counts, totals, conservation ratio, unattributed slices
(with observation id, service, start, end, joules), warnings, engine version, and
`policy_parameters`.

### Running and storing more than one policy

* `tracecarbon allocate --policy <id>` and `POST /api/v1/allocations/run` with
  `{"policy": "<id>"}` run a policy. `GET /api/v1/allocation-policies` lists the
  registry; `GET /api/v1/allocations?policy=<id>` filters stored shares.
* Running any policy replaces the **current** shares for every observation it touches,
  regardless of which policy produced the previous shares, so one observation's shares
  never come from two policies and two policies cannot be summed into a double-counted
  total. Runs remain append-only audit history (`GET /api/v1/allocations/runs`).
* A full run (no window) therefore leaves every stored share from the selected policy. A
  windowed run replaces only the observations it touches, so untouched observations can
  keep shares from an earlier run or policy; records carry their own `policy` and
  `policy_parameters`, and `GET /api/v1/allocations?policy=<id>` filters them.

### Per-service, multi-window summaries

`tracecarbon allocations` and `GET /api/v1/allocations/by-service` answer "what did each
service receive across observation windows, under which policy, and what stayed
unattributed?" without re-running allocation. The response is read-only and computed from
the **current** stored shares (`allocations`) and current unattributed slices
(`allocation_unattributed`, migration v2); append-only run history is never summed.

* **Grouping.** One service row per `(service, policy)`. Each row lists its windows keyed by
  `observation_id`, with the observation's full `[period_start, period_end)` bounds, source
  and raw evidence class, plus the service's `allocated_joules`/`allocated_kwh` (sum of its
  shares only), distinct spans/traces, allocations count, `incomplete_windows`, and the
  policy's `policy_version`, `policy_parameters`, `basis`, assumptions and limitations.
* **Never summed across policies.** A full rerun replaces all current shares; a windowed
  rerun can leave untouched observations from an earlier policy, so the same service can
  have one row per policy. `totals_by_policy` reports allocated and unattributed joules,
  matched observation joules, conservation ratio, services, spans, allocations, windows
  and `incomplete_windows` separately per policy. There is no policy-blind grand total;
  `mixed_policies` is `true` when more than one policy is present. `policies` lists the
  provenance of each policy id seen (registered or not).
* **Window conservation.** Each window entry reports `observation_energy_joules` (the
  observation's derived energy, power × duration), `observation_allocated_joules_total`
  (all current shares for that observation, regardless of service filter),
  `unattributed_joules`, `conservation_ratio = allocated_total / (allocated_total +
  unattributed)`, `allocated_joules` and `share_fraction_of_observation` for the service,
  its `run_ids`, `target_bases` and `quality_grades`. `fully_attributed` is true only when
  the window has shares and zero unattributed energy; each row counts its
  `incomplete_windows`. Shares are policy results (`evidence_class: allocated`), never
  measurements, and the observation's own `evidence_class` stays visible separately.
* **Unattributed energy stays at the observation level.** `unattributed` lists each
  current unattributed slice with observation id, window, joules, energy, run id, policy
  and version. Its `service_name` is only the observation target's service label for
  grouping; the energy is *not* assigned to that service and is not included in any
  service's `allocated_joules`. In a service-filtered query, window conservation still
  shows the whole observation, while service rows and `unattributed` rows are filtered by
  service name.
* **Unallocated observations stay visible.** Energy/power observations with positive
  normalized value that have neither a current share nor a current unattributed slice
  (before any allocation, or skipped by allocation such as an overlapping window for the
  same target) are listed under `unallocated_observations` with their energy, window,
  class and reason. They carry no policy, so they remain listed under a policy filter and
  are narrowed only by service (using `target.service_name` or `target.label()`).
* **Filters.** `service` narrows rows by service name; `policy` narrows shares,
  unattributed rows, totals and policy provenance to one registered policy (unknown id:
  API `422`, CLI exit `2`); `start`/`end` select observation windows that **overlap** the
  range (`period_end > start` and `period_start < end`), report each selected window's
  full observation bounds, and reject `end <= start` (API `422`, CLI exit `2`).
* **Limits.** This is a current-state projection, not a historical time series of reruns;
  prior policy results remain inspectable through `GET /api/v1/allocations/runs`, one
  run's detail at `GET /api/v1/allocations/runs/{run_id}`, archived per-run shares in
  `allocation_history` (migration v3), and per-run CSV exports (`--run-id` / `?run_id=`).
  A pre-v3 run whose shares were overwritten before upgrade has a payload but no archived
  shares. Per-run exports never combine runs, policies or observation windows. The
  response does not compute carbon or SCI, does not re-attribute
  unattributed energy, and does not merge observation windows: allocation itself skips
  overlapping windows for the same target, and the summary never adds shares from
  different observation windows or policies together.

### What the policies deliberately do not do

* They do not claim a span's energy was measured.
* `concurrent-equal-share/v1` does not weight by CPU time, request count or duration
  beyond time occupancy. `cpu-time-weighted/v1` uses CPU time or duration only as a
  relative weight inside a slice, never as an energy quantity, and falls back to a
  documented duration proxy when CPU time is unavailable.
* They do not treat background energy as separable; background inside windows that
  overlap active spans is spread across active spans.
* They do not represent untraced or unsampled work; that is why unattributed energy is
  reported rather than reassigned.
* They do not allocate carbon-emission observations.

### Prior art

Spanergy (CCGrid 2026, arXiv:2607.24902) allocates power to concurrent spans with
equal shares over right-open slices and reports a conservation ratio flagged above 1.01.
TraceCarbon's policy implements the same idea as a versioned, tested, open policy and
adds identity precedence, ambiguity refusal, conservation accounting and unattributed
tracking. No Spanergy code is used.

## 5. Worked example

Two spans run on container `ctr-a`:

* span S1: 10:00:00–10:00:04 (4 s)
* span S2: 10:00:02–10:00:08 (6 s)
* observation O1: 10:00:00–10:00:08, target `container_id=ctr-a`, `E = 80 J`

Slices:

| Slice | Length | Active | Slice energy | S1 | S2 |
|---|---|---|---|---|---|
| [00, 02) | 2 s | S1 | 20 J | 20 J | – |
| [02, 04) | 2 s | S1, S2 | 20 J | 10 J | 10 J |
| [04, 08) | 4 s | S2 | 40 J | – | 40 J |

Totals: S1 = 30 J, S2 = 50 J, allocated = 80 J, unattributed = 0 J, conservation ratio
= 80 / 80 = 1.0. If S1 started at 10:00:02 instead, [00, 02) has no active span and 20 J
is reported as unattributed: allocated = 60 J, ratio = 0.75.

Under `cpu-time-weighted/v1` the same trace changes only the shared slice:

* Without CPU-time attributes, weights are the durations: S1 = 4000 ms, S2 = 6000 ms.
  In [02, 04) the 20 J is split 4000:6000, giving S1 8 J and S2 12 J; totals S1 = 28 J,
  S2 = 52 J. Conservation is still 80 / 80 = 1.0.
* If S1 reports `tracecarbon.cpu_time_ms = 8000` and S2 reports `2000`, the shared slice
  splits 8000:2000, giving S1 16 J and S2 4 J; totals S1 = 36 J, S2 = 44 J. The large
  weight on a short span does not create energy: it only changes who receives the 20 J
  that was active during the overlap.
* If the `[00, 02)` slice has no active span, 20 J is unattributed and totals are
  allocated = 60 J, ratio = 0.75, as for equal share.
