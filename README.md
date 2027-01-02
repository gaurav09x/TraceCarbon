# TraceCarbon

[![CI](https://github.com/gaurav09x/TraceCarbon/actions/workflows/ci.yml/badge.svg)](https://github.com/gaurav09x/TraceCarbon/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/gaurav09x/TraceCarbon?include_prereleases&sort=semver)](https://github.com/gaurav09x/TraceCarbon/releases)
[![License: Apache-2.0](https://img.shields.io/badge/license-Apache--2.0-blue.svg)](LICENSE)
[![Website](https://img.shields.io/badge/website-gaurav09x.github.io%2FTraceCarbon-22c55e)](https://gaurav09x.github.io/TraceCarbon/)

**Connect OpenTelemetry traces with transparent energy measurements, attribute them with an explicit policy, and calculate SCI from inputs you can defend.**

> **Status: v0.3.0 alpha.** TraceCarbon is an evidence ledger, not a certified product. It does
> not claim certification or compliance with ISO/IEC 21031:2024. See
> [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md) for exactly what was verified, what was
> not, and what is deliberately out of scope.

![TraceCarbon overview — evidence ledger with synthetic demo data](docs/screenshots/desktop-overview.png)

## Why TraceCarbon

OpenTelemetry tells you which request was slow. It does not tell you how much energy that
request used, or whether the number came from a hardware counter, a model or a guess.
TraceCarbon sits beside your existing OTel SDK, Collector and measurement tools as an
interoperability and provenance layer. It keeps five things strictly apart:

| Concept | Where it lives | How it is labelled |
|---|---|---|
| Raw measurement / estimate | `observations` | `measured`, `estimated` or `synthetic`, derived from method and direct/indirect status |
| Derived metric | `normalized_value` in J, W, gCO2e or gCO2e/kWh | Same evidence class as its source |
| Span-to-measurement correlation | Computed on demand, never stored as evidence | `correlated`, `ambiguous` or `unmatched` with the tier used |
| Allocation | `allocations` | `allocated` — a policy share, never a measurement |
| SCI result | `sci_reports` | Derived, with declared inputs, warnings, method and a SHA-256 report hash |

Every observation carries its source, unit, time window, method, quality grade, limitations
and raw reference. Missing SCI inputs produce `status: "incomplete"` and **no result** —
TraceCarbon does not invent values.

## What TraceCarbon does

* **Receives OTel traces.** Accepts OTLP/HTTP protobuf or JSON at `POST /v1/traces` and
  applies the redaction policy before it stores spans.
* **Imports measurements.** Maps CodeCarbon CSV, PowerJoular CSV, Kepler and Scaphandre
  Prometheus snapshots, Scaphandre JSON reports and generic JSON into observations with
  source, unit, window, method and evidence class.
* **Fetches from Prometheus.** Queries one Kepler or Scaphandre metric over an explicit
  range and step through the CLI, the API or the Integrations page.
* **Keeps one ledger.** Stores spans, observations, allocation runs, archived shares and
  SCI reports in SQLite with tracked migrations.
* **Correlates on demand.** Matches spans to observations by resource identity tier and
  time overlap, and reports each match as correlated, ambiguous or unmatched.
* **Allocates with a policy.** Divides matched observation energy with a versioned policy
  (`concurrent-equal-share/v1` or `cpu-time-weighted/v1`), conserves energy and leaves
  uncovered time unattributed.
* **Calculates SCI.** Normalises declared inputs, refuses incomplete sets, shows every
  step, and stores a report with a SHA-256 hash.
* **Explains and exports.** The web UI, per-service breakdown, archived run view and
  CSV, Markdown and JSON exports keep every number tied to its source and evidence class.
* **Supports operators.** Optional bearer token, `tracecarbon prune` retention and a
  Docker Compose stack with a collector and demo service.

## Architecture

TraceCarbon is one Python package (`tracecarbon`), one SQLite ledger and four entry points:
CLI, FastAPI API + OTLP receiver, a deterministic allocation/SCI engine, and a static React
UI served by the API.

```text
OTel SDK / Collector ──OTLP/HTTP──▶ POST /v1/traces ─┐
Measurement exports ──CLI import / POST /import ─────┤──▶ redaction + adapters ──▶ SQLite ledger
                                                     │     spans · observations · allocation_runs
                                                     │     allocations · sci_reports · migrations
                                                     ▼
                              correlation (on demand) ──▶ allocation policy ──▶ SCI engine
                                                     │
                             REST /api/v1/* ──▶ React UI · Markdown / JSON exports
```

* **Core** (`units.py`, `schemas.py`, `correlation.py`, `allocation.py`, `sci.py`) is
  deterministic and framework-free, so the rules are testable without a server.
* **Ingestion**: `otlp.py` decodes real OTLP protobuf/JSON and applies the redaction policy
  before storage; `adapters/` maps source formats to labelled `MeasurementObservation`
  records, rejecting malformed rows rather than guessing.
* **Storage**: SQLite in WAL mode with tracked migrations; one short-lived connection per
  API request.
* **API and UI**: versioned REST under `/api/v1`, OTLP at `/v1/traces`, OpenAPI at `/docs`,
  and the built React app at `/`. The API never calls out to a grid, cloud or telemetry
  service.
* **Deployment**: local Python process, or Docker Compose with an OpenTelemetry Collector,
  synthetic demo service and a demo-measurements feeder.

Full component boundaries, trust boundaries and data flow are in
[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Install

TraceCarbon is distributed as **`tracecarbon-otel`**. The import package and CLI are both
`tracecarbon`, but the plain `tracecarbon` name on PyPI belongs to an unrelated project, so
the distribution uses a qualified name. The release wheel bundles the built React UI, so a
single install gives you the CLI, API, OTLP receiver and web interface.

### PyPI (recommended, Python 3.11+)

The v0.3.0 release is published on PyPI as
[`tracecarbon-otel`](https://pypi.org/project/tracecarbon-otel/0.3.0/) through trusted
publishing (no API token is stored in the repository).

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install "tracecarbon-otel[api,demo]==0.3.0"
.\.venv\Scripts\tracecarbon.exe demo seed --db data/tracecarbon.db --reset
.\.venv\Scripts\tracecarbon.exe serve --db data/tracecarbon.db
```

**Linux, macOS or WSL (POSIX shell)**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install "tracecarbon-otel[api,demo]==0.3.0"
.venv/bin/tracecarbon demo seed --db data/tracecarbon.db --reset
.venv/bin/tracecarbon serve --db data/tracecarbon.db
```

The wheel bundles the built React UI; the same build is attached to the
[GitHub release](https://github.com/gaurav09x/TraceCarbon/releases/tag/v0.3.0) as
`tracecarbon-web-v0.3.0.tar.gz` and as a standalone wheel for offline installs. Maintainer
release steps are in [docs/RELEASE.md](docs/RELEASE.md).

The Windows PowerShell commands were executed for v0.2.0 on 2027-01-01; the v0.3.0 wheel
was additionally installed from PyPI into a clean Windows virtual environment on
2027-01-02 (`tracecarbon 0.3.0`, `demo seed --reset` exit 0). The POSIX commands were not executed by the maintainer on a Linux or macOS host; the POSIX PyPI quick-start was run in
a clean `python:3.12-slim` container (`scripts/validate-posix-quickstart.sh`) for 0.2.1 on
2027-01-01 and for 0.3.0 on 2027-01-02 (health `ok` / version `0.3.0`, seeded allocation
run and SCI reports read, `POSIX_QUICKSTART_OK`). That validates the published wheel in a
clean Linux container, not a bare-metal Linux or macOS host; CI also runs the Python test
suite on Ubuntu. If a shell step differs on your system, open an issue with the command
and shell version.

### From source (for contributors)

**Windows PowerShell**

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[api,demo,dev]"
.\.venv\Scripts\tracecarbon.exe demo seed --db data/tracecarbon.db --reset
.\.venv\Scripts\tracecarbon.exe serve --db data/tracecarbon.db
```

**Linux, macOS or WSL (POSIX shell)**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[api,demo,dev]"
.venv/bin/tracecarbon demo seed --db data/tracecarbon.db --reset
.venv/bin/tracecarbon serve --db data/tracecarbon.db
```

Open <http://127.0.0.1:8420> for the UI and <http://127.0.0.1:8420/docs> for OpenAPI. The
seeded dataset (two services, ~5.6k spans, eight observations, one allocation run and two
SCI reports) is **synthetic** and is marked as such in the sidebar, the overview, every
affected table and every export. It is not a measurement of any real system.

The web UI is a separate Vite app from source; `tracecarbon serve` mounts `apps/web/dist` if
it exists, then falls back to the UI bundled in the wheel. See
[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) for building it (`cd apps/web; npm install;
npm run build`), running tests and browser checks.

## Screens

All captures below are real browser captures of the running app (`tracecarbon serve`),
taken on 2027-01-02 from the v0.3.0 build against a freshly seeded demo database
(`tracecarbon demo seed --reset`) at desktop (1440×1000) and mobile (390×844) widths.
The demo database is **synthetic**: every number in these images is a generated fixture,
not a measurement of a real system. The script that takes them is
[apps/web/e2e/ui-check.mjs](apps/web/e2e/ui-check.mjs).

| Overview (`#/overview`) | SCI calculation result (`#/sci`) |
|---|---|
| ![Overview](docs/screenshots/desktop-overview.png) | ![SCI calculation result](docs/screenshots/desktop-sci-result.png) |

| Trace detail, span selected (`#/traces/:trace_id`) | Measurement detail drawer (`#/measurements`) |
|---|---|
| ![Trace detail](docs/screenshots/desktop-trace-detail-selected.png) | ![Measurement detail](docs/screenshots/desktop-measurement-detail.png) |

| Archived allocation runs (`#/services`) | Integrations (`#/integrations`) |
|---|---|
| ![Archived allocation runs panel](docs/screenshots/desktop-archived-runs.png) | ![Integrations](docs/screenshots/desktop-integrations.png) |

Every screen has a desktop and a mobile capture in
[docs/screenshots/](docs/screenshots/):

| Screen | Route | Desktop | Mobile |
|---|---|---|---|
| Overview with KPI strip, synthetic notice and latest allocation run | `#/overview` | [desktop](docs/screenshots/desktop-overview.png) | [mobile](docs/screenshots/mobile-overview.png) |
| Services: correlation coverage, service ledger, allocation by service and window, archived allocation runs | `#/services` | [desktop](docs/screenshots/desktop-services.png) | [mobile](docs/screenshots/mobile-services.png) |
| Archived allocation runs panel: run selector, run-stored totals and archived per-span shares | `#/services` | [desktop](docs/screenshots/desktop-archived-runs.png) | [mobile](docs/screenshots/mobile-archived-runs.png) |
| Traces list with filters | `#/traces` | [desktop](docs/screenshots/desktop-traces.png) | [mobile](docs/screenshots/mobile-traces.png) |
| Trace detail and waterfall | `#/traces/:trace_id` | [desktop](docs/screenshots/desktop-trace-detail.png) | [mobile](docs/screenshots/mobile-trace-detail.png) |
| Trace detail with one span selected and its correlation and allocation | `#/traces/:trace_id` | [desktop](docs/screenshots/desktop-trace-detail-selected.png) | [mobile](docs/screenshots/mobile-trace-detail-selected.png) |
| Measurements list | `#/measurements` | [desktop](docs/screenshots/desktop-measurements.png) | [mobile](docs/screenshots/mobile-measurements.png) |
| Measurement detail with series coverage gaps and correlated traces | `#/measurements` | [desktop](docs/screenshots/desktop-measurement-detail.png) | [mobile](docs/screenshots/mobile-measurement-detail.png) |
| SCI workspace with stored report history | `#/sci` | [desktop](docs/screenshots/desktop-sci.png) | [mobile](docs/screenshots/mobile-sci.png) |
| SCI incomplete report: no result, missing inputs listed | `#/sci` | [desktop](docs/screenshots/desktop-sci-incomplete.png) | [mobile](docs/screenshots/mobile-sci-incomplete.png) |
| SCI complete report: derived result, inputs and provenance | `#/sci` | [desktop](docs/screenshots/desktop-sci-result.png) | [mobile](docs/screenshots/mobile-sci-result.png) |
| Integrations: import adapters and Kepler/Scaphandre fetch form | `#/integrations` | [desktop](docs/screenshots/desktop-integrations.png) | [mobile](docs/screenshots/mobile-integrations.png) |

Routes: `#/overview`, `#/services`, `#/traces`, `#/traces/:trace_id`, `#/measurements`,
`#/sci`, `#/integrations`. The interface uses a restrained dark "evidence ledger" style
with local fonts (JetBrains Mono, IBM Plex Sans), 44px controls, keyboard skip link,
visible focus, reduced-motion handling and mobile layouts.

## Sending OpenTelemetry traces

Any OTel SDK or Collector can send OTLP/HTTP traces to `POST /v1/traces`
(`application/x-protobuf` or `application/json`):

```yaml
exporters:
  otlphttp/tracecarbon:
    endpoint: http://127.0.0.1:8420   # the exporter appends /v1/traces
```

```powershell
curl.exe -s -X POST http://127.0.0.1:8420/v1/traces `
  -H "Content-Type: application/json" `
  --data-binary "@examples/otlp/otlp_json_trace.json"
```

Span and resource attributes are allow-listed by default; sensitive key patterns
(`password`, `token`, `authorization`, `cookie`, `api_key`, …) are always dropped and values
are truncated to 512 characters. `TRACECARBON_STORE_ALL_ATTRIBUTES=true` stores other
non-sensitive attributes. `TRACECARBON_REDACT_PATTERNS` adds literal key substrings to drop,
and `TRACECARBON_EXTRA_SPAN_ATTRIBUTES` extends the span allow-list. Redaction is heuristic
defence in depth — configure redaction in your SDK/Collector too. See
[.env.example](.env.example) and [docs/SECURITY.md](docs/SECURITY.md).

## Importing measurement sources

Available adapters (all covered by deterministic synthetic-fixture tests; CodeCarbon 3.3.3 and
PowerJoular 2.0.0 output and the Kepler and Scaphandre fetchers against a real Prometheus
3.17.0 were also
validated on real runs — see [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md)):

| Adapter id | Input | Evidence | Source tool / licence |
|---|---|---|---|
| `codecarbon-csv` | CodeCarbon `emissions.csv` | `estimated` (CodeCarbon runs are modelled) | CodeCarbon v3.3.3, MIT |
| `powerjoular-csv` | PowerJoular system or process CSV | `measured` for system power; process CPU power only | PowerJoular 2.0.0, GPL-3.0 (format import only) |
| `kepler-prometheus` | Prometheus text snapshot of `kepler_container_cpu_joules_total` | `measured` | Kepler v0.14.3, Apache-2.0 |
| `scaphandre-prometheus` | Prometheus text snapshot of timestamped Scaphandre host/process power or energy metrics | `measured` for host energy/power; `estimated` for per-process power | Scaphandre v1.0.3, Apache-2.0 |
| `scaphandre-json` | Scaphandre JSON exporter array of reports (host and top consumers, epoch-second timestamps) | `measured` for host power; `estimated` for per-process power | Scaphandre v1.0.3, Apache-2.0 |
| `green-metrics-tool-export` | [GMT runtime totals](docs/MEASUREMENT_AND_ATTRIBUTION.md#green-metrics-tool-v50) | `measured` for the MCP meter, `estimated` for XGBoost and container shares | GMT v5.0, AGPL-3.0, data import only |
| `generic-json` | Documented JSON observation shape | Derived per item from declared method/direct status | Your exporter |

The `spanergy` adapter is planned and has no parser yet.

```powershell
# CodeCarbon CSV (estimated)
tracecarbon import codecarbon-csv examples/codecarbon/emissions.csv `
  --db data/examples.db --host demo-host --container-id ctr-storefront-01 --service storefront

# PowerJoular system CSV (format import only)
tracecarbon import powerjoular-csv examples/powerjoular/system.csv `
  --db data/examples.db --host demo-host --container-id ctr-storefront-01 --service storefront

# Kepler Prometheus snapshot (container identity comes from the series labels)
tracecarbon import kepler-prometheus examples/kepler/kepler_snapshot.txt `
  --db data/examples.db --metric kepler_container_cpu_joules_total --zone package

# Scaphandre host/process metrics from a timestamped Prometheus-stored snapshot.
# Scaphandre's own /metrics exporter emits no timestamps, so untimestamped scrapes are refused.
tracecarbon import scaphandre-prometheus examples/scaphandre/scaphandre_snapshot.txt `
  --db data/examples.db --host demo-host

# Scaphandre JSON exporter output (one complete JSON array; host measured, processes estimated)
tracecarbon import scaphandre-json examples/scaphandre/scaphandre_export.json `
  --db data/examples.db --host demo-host

# Generic JSON observations
tracecarbon import generic-json examples/generic/observations.json --db data/examples.db

tracecarbon correlate --db data/examples.db
tracecarbon allocate --db data/examples.db
# Optional: choose a different versioned policy (default: concurrent-equal-share/v1)
tracecarbon allocate --db data/examples.db --policy cpu-time-weighted/v1

# Read-only per-service breakdown across observation windows (filterable)
tracecarbon allocations --db data/examples.db
tracecarbon allocations --db data/examples.db --service storefront --policy concurrent-equal-share/v1

# Deterministic CSV exports (observations, allocation shares, and observation-level
# unattributed slices are separate kinds; stdout by default). Defaults to current state.
tracecarbon export observations --db data/examples.db --out observations.csv
tracecarbon export allocations --db data/examples.db --policy concurrent-equal-share/v1 --out allocations.csv
tracecarbon export unattributed --db data/examples.db --out unattributed.csv
# Compare allocation runs in creation order, including runs with missing share history.
tracecarbon export allocation-runs --db data/examples.db --out runs.csv
# Optional: export one archived allocation run (run ids come from the API/breakdown)
tracecarbon export allocations --db data/examples.db --run-id <run_id> --out run-allocations.csv
tracecarbon export unattributed --db data/examples.db --run-id <run_id> --out run-unattributed.csv

# Operator retention: delete rows strictly older than a duration (dry-run first)
tracecarbon prune --db data/examples.db --older-than 30d --dry-run
tracecarbon prune --db data/examples.db --older-than 30d --vacuum
```

CSV exports are UTF-8 without BOM, LF line endings, fixed column order, and read-only.
The [allocation-runs export](docs/API.md#allocation-runs-over-time) returns one row per
retained run with its full window, policy, totals, warnings and archive status. Use
`GET /api/v1/export/allocation-runs` for the same CSV over HTTP.

The detail exports default to current state (the latest shares per observation, never summed
across policies or windows); `--run-id` / `?run_id=...` on `allocations` and
`unattributed` exports one archived run instead, never mixed with other runs. A run's
shares are archived in `allocation_history` (migration v3); pre-v3 runs whose shares were
overwritten before upgrade export a header-only allocations CSV. Window filters select
overlapping observations but export each observation's full stored bounds. `allocations`
and `unattributed` stay separate because unattributed energy belongs to an observation
window, not a service. Malformed dates, inverted windows, unknown policies, unknown enum
filters or unknown run ids exit with code `2` and an `error:` line on stderr. The API
equivalents are `GET /api/v1/export/observations`, `/export/allocations` and
`/export/unattributed` (same filters, `text/csv` attachment); run detail is
`GET /api/v1/allocations/runs/{run_id}`.

`tracecarbon prune` removes allocation shares, archived `allocation_history` shares,
unattributed slices, observations, spans, allocation runs and SCI reports whose times are strictly older than
`--older-than` (`90s`, `45m`, `12h`, `30d`, `2w`; single positive integer unit). Derived rows
orphaned by missing observations are removed regardless of age. `--dry-run` reports the same
per-table counts without writing; `--vacuum` rebuilds the database file after commit. It is
a CLI-only operator tool (no API route, no built-in scheduler), so schedule it while the
server is stopped or tolerate SQLite's normal writer locking; see [docs/SECURITY.md](docs/SECURITY.md)
and the opt-in cron/systemd examples in [docs/RETENTION.md](docs/RETENTION.md).

Imports are idempotent (deterministic observation ids), capped at 25 MiB
(`TRACECARBON_MAX_IMPORT_BYTES`), and also available through `POST /api/v1/import` or the
Integrations page. See [docs/EXAMPLES.md](docs/EXAMPLES.md) for every expected result.

Timestamps without an offset (CodeCarbon writes local wall-clock time, e.g.
`2026-12-29T16:12:02` on an IST host) are read as UTC unless you pass the producing host's
offset with `--utc-offset +05:30` (API form field `utc_offset`; `Z`, `±HH:MM` or `±HHMM`).
Timestamps that already carry an offset are never rewritten.

### Fetching a Kepler or Scaphandre snapshot from Prometheus

Import adapters never touch the network. For live measurement series, the explicit,
operator-triggered fetchers query a Prometheus-compatible `/api/v1/query_range` with an
explicit range and step, render the matrix as a timestamped Prometheus text snapshot, and
import it through the same pure adapter as a saved file. Each fetcher issues exactly one
range query per invocation for one metric. They are available as the CLI commands below,
`POST /api/v1/fetch/kepler` and `POST /api/v1/fetch/scaphandre`, and the Kepler/Scaphandre
selector on the Integrations page in the web UI.

For a Kepler container energy counter:

```powershell
tracecarbon fetch kepler --url http://127.0.0.1:9090 `
  --start 2026-12-29T12:00:00Z --end 2026-12-29T12:05:00Z --step 15s `
  --metric kepler_container_cpu_joules_total --zone package `
  --db data/tracecarbon.db
```

Defaults: it imports into the database; `--out snapshot.txt` also saves the snapshot for
re-import or audit, and `--no-import` only fetches (printing the text, or a JSON summary
when `--out` is given). Every stored observation's `raw_reference.extra` records the
`query_url`, `promql`, `query_start`, `query_end` and `query_step`, so the same query is
idempotent. The API equivalent is `POST /api/v1/fetch/kepler` (JSON body `url`, `start`,
`end`, `step`, optional `metric`, `zone`, `timeout_seconds` and identity fields). The
fetcher sends one GET from the TraceCarbon process to the URL you give it, refuses
redirects and URL credentials, times out after 10 s by default (max 60 s) and caps the
response at the import size limit. Treat it as an operator action: enable
`TRACECARBON_API_TOKEN` when the API is reachable by others, and do not expose the fetch
route to untrusted callers who could point it at internal hosts. For shared deployments,
also set `TRACECARBON_FETCH_ALLOWED_HOSTS` (exact comma-separated hostnames) and/or
`TRACECARBON_FETCH_BLOCK_PRIVATE=true` (refuse targets resolving to loopback, private,
link-local, multicast, reserved or unspecified addresses and pin the validated address;
off by default so a local Prometheus keeps working). See
[docs/SECURITY.md](docs/SECURITY.md) and [.env.example](.env.example).

For one Scaphandre metric (host power is the default; host energy is a counter, host and
process power are gauges):

```powershell
tracecarbon fetch scaphandre --url http://127.0.0.1:9090 `
  --start 2026-12-29T12:00:00Z --end 2026-12-29T12:05:00Z --step 15s `
  --metric scaph_host_power_microwatts --host demo-host `
  --db data/tracecarbon.db
```

The same `--out`, `--no-import`, `--preview` and identity flags apply; there is no `--zone`.
Supported metrics are `scaph_host_power_microwatts` (measured platform telemetry, gauge),
`scaph_host_energy_microjoules` (measured hardware counter, counter) and
`scaph_process_power_consumption_microwatts` (estimated modelled share, gauge). Host series
carry no host identity label in Scaphandre, so pass `--host`/`host` (or another identity)
for host metrics; the API equivalent is `POST /api/v1/fetch/scaphandre` (JSON body `url`,
`start`, `end`, `step`, optional `metric`, `timeout_seconds` and identity fields). The
rendered snapshot's `# TYPE` line matches the metric (counter or gauge), and each stored
observation records the query URL, PromQL, range and step for idempotent re-fetches. The
same URL validation, no-redirect rule, timeout, size cap, SSRF and token guidance apply.

### Correlation and allocation

Correlation matches stored spans to observations by resource identity tier —
`container_id` > `pod` > `host_id`/`host_name` > `service_name` — and time overlap, with
strict container scoping: a container-scoped observation never falls back to host or
service, and conflicting host identities are refused rather than guessed.

Allocation policies are versioned and listed by `GET /api/v1/allocation-policies`:

* `concurrent-equal-share/v1` (default): for each half-open observation window
  `[start, end)`, its energy (power × duration) is divided equally among spans active in
  the window at the strongest matching identity tier.
* `cpu-time-weighted/v1`: the same sweep and eligibility, but each slice is divided in
  proportion to a span's weight — the positive finite `tracecarbon.cpu_time_ms` attribute
  in milliseconds when present, otherwise the span's wall-clock duration in milliseconds
  as a documented CPU-time proxy. This is a model, not a measurement; weights are only
  relative within one slice.

Overlapping windows for the same target are skipped and reported. Energy is conserved
(`Σ allocated + unattributed = matched observation energy`), uncovered time stays
explicitly unattributed, and every allocated share is capped at `medium` quality and
labelled `allocated` — a policy assumption, not a measurement. Select a policy with
`tracecarbon allocate --policy <id>` or `POST /api/v1/allocations/run` `{"policy": "<id>"}`;
a run replaces the current shares for the observations it touches (runs remain history),
so switching policy never double counts. Records carry `policy`, `policy_parameters`,
`inputs.span_weight` and `inputs.span_weight_source`. An unknown policy is refused (API
422, CLI exit 2). In the web UI, the trace detail page has an allocation-policy selector
and the Services page shows the read-only breakdown below. See
[docs/MEASUREMENT_AND_ATTRIBUTION.md](docs/MEASUREMENT_AND_ATTRIBUTION.md) §4.

`tracecarbon allocations` and `GET /api/v1/allocations/by-service` give a read-only
per-service view of the **current** shares grouped by policy and observation window, with
each window's full observation bounds, allocated/unattributed joules, conservation ratio,
run ids and policy parameters. Totals are kept separate per policy and are never summed
across policies, and `--start`/`--end` (`start`/`end`) select overlapping observation
windows while reporting each window's full bounds. Unattributed energy stays at the
observation level, and observations with allocatable energy but no current shares or
unattributed slice are listed explicitly under `unallocated_observations`.

### SCI workspace

The implementation follows the GSF **Software Carbon Intensity Specification v1.1.0**
(reference: ISO/IEC 21031:2024):

```text
O = E × I          operational emissions (energy × grid carbon intensity)
C = O + M          total carbon (operational + embodied)
SCI = C / R        carbon per functional unit
```

The UI and `POST /api/v1/sci/calculate` accept explicit values with unit, source and
evidence class (or pick a stored observation as provenance), normalise units, show every
step, list warnings and limitations, and store a report with a deterministic
`report_sha256`. Incomplete input sets return `"result": null` plus `missing_inputs`.
Reports export as Markdown or JSON. TraceCarbon performs arithmetic on declared inputs; it
does not verify them and does not certify compliance.

## Docker Compose

`docker-compose.yml` defines TraceCarbon (API + UI on 8420), an OpenTelemetry Collector
(4317/4318), the synthetic instrumented `demo-service` (8099) and a one-shot
`demo-measurements` feeder that imports the examples, drives the demo service, adds a
current-window synthetic observation, runs allocation and stores one synthetic SCI report
so every screen has data on a fresh database.

```powershell
docker compose up --build
```

Prebuilt images are published to GitHub Container Registry on every release (version,
`sha-<short>` and `latest` tags):

```powershell
docker pull ghcr.io/gaurav09x/tracecarbon:0.3.0
docker run --rm -v tracecarbon-data:/data ghcr.io/gaurav09x/tracecarbon:0.3.0 tracecarbon demo seed --db /data/tracecarbon.db --reset
docker run --rm -p 8420:8420 -v tracecarbon-data:/data ghcr.io/gaurav09x/tracecarbon:0.3.0
```

The stack was executed on 2026-12-29 with Docker Desktop: `docker build -t tracecarbon:ci .`
succeeded, a Trivy scan of the image reported zero fixable CRITICAL/HIGH vulnerabilities,
and `demo-measurements` exited 0 after 4 traces traversed the OpenTelemetry Collector into
TraceCarbon and one allocation run completed. The same stack now also runs in CI on
GitHub's Ubuntu runner as a smoke test (feeder exit 0, health counts, live traces and the
complete synthetic SCI report asserted, then teardown). The Collector exports
gzip-compressed OTLP/HTTP, which TraceCarbon accepts (`Content-Encoding: gzip`); decoded
body size is capped by `TRACECARBON_MAX_OTLP_BYTES`. Results, caveats and remaining gaps
are in [docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

## API authentication (optional)

By default the API is unauthenticated and binds to `127.0.0.1`, matching the local-first
design. To protect a shared or proxied deployment, set one **bearer token** before
starting `tracecarbon serve`:

```powershell
# generate a token (at least 16 printable ASCII characters, no whitespace; 32 bytes is better)
$env:TRACECARBON_API_TOKEN = .\.venv\Scripts\python.exe -c "import secrets; print(secrets.token_urlsafe(32))"
tracecarbon serve --db data/tracecarbon.db

curl.exe -s -H "Authorization: Bearer $env:TRACECARBON_API_TOKEN" http://127.0.0.1:8420/api/v1/health
```

When the token is set:

* Every request under `/api/` and `/v1/` — including `/api/v1/health`, the OTLP receiver
  and the Kepler/Scaphandre fetch routes - requires `Authorization: Bearer <token>`. Missing, malformed
  or wrong credentials receive `401` with `WWW-Authenticate: Bearer realm="TraceCarbon"`
  before the route runs or any body is read. Comparison is constant-time.
* `/docs`, `/redoc`, `/openapi.json` and the static UI files remain public (the OpenAPI
  document advertises the `BearerAuth` scheme). They expose no telemetry. The bundled web
  UI has an **API token** control in the sidebar: paste the token there and the tab sends
  `Authorization: Bearer <token>` on its API calls. The token is held in memory and mirrored
  to `sessionStorage` for that tab only (cleared by **Forget** or closing the tab; never put
  in URLs, logs or page text). A `401` shows an authentication prompt instead of data.
  Because the token lives in the same page process, any script executing in the page could
  read it; keep the CSP and avoid untrusted browser extensions. Other browser clients must
  send the same header, or you can put the whole site behind an authenticating proxy.
* The token must be a single printable ASCII string without whitespace, at least 16
  characters long. An unset or empty variable disables auth; a malformed or too-short value
  fails startup (`tracecarbon serve` exits 2, `create_app` raises `ValueError`) rather than
  running with a weak or unusable token.
* The Compose stack, feeder, Collector and container health checks forward
  `TRACECARBON_API_TOKEN` when it is set (the Collector sends it as a bearer header and the
  header is harmless when auth is off). CLI commands that open the SQLite file directly do
  not use HTTP and need no token.
* Rotate by generating a new token, updating every client (feeder, Collector, proxy,
  scripts) and restarting the server. There is one shared token: no users, roles, expiry
  or audit trail. Use TLS and a reverse proxy for anything beyond a trusted network. See
  [docs/SECURITY.md](docs/SECURITY.md).

Every response carries `X-Request-ID` (a safe inbound id is reused, otherwise a random
one). Set `TRACECARBON_ACCESS_LOG=text` or `json` to log one structured line per request
(method, path without query string, status, duration, client host, request id; never
headers, bodies or tokens). It is off by default; `tracecarbon serve` writes it to stderr
and disables uvicorn's plain access line while enabled.

## API

Versioned routes under `/api/v1/*`: `health`, `overview`, `adapters`, `services`, `traces`,
`traces/{trace_id}`, `measurements`, `measurements/{observation_id}`,
`correlation/summary`, `allocations`, `allocations/run`, `allocations/runs`,
`allocations/runs/{run_id}`, `allocations/summary`, `allocations/by-service`,
`allocations/{allocation_id}`,
`allocation-policies`, `import`,
`fetch/kepler`, `fetch/scaphandre`,
`sci/calculate`, `sci/reports`, `sci/reports/{report_id}`,
`sci/reports/{report_id}/export`, `export/observations`, `export/allocations`,
`export/unattributed`, `export/allocation-runs`. OTLP/HTTP is
received at `POST /v1/traces`; OpenAPI is served at `/openapi.json` and `/docs`. Measurement
detail responses include series coverage gaps and correlated traces derived from the stored
ledger.

## Tests and quality gates

```powershell
.\.venv\Scripts\python.exe -m pytest -q                 # 357 tests
.\.venv\Scripts\python.exe -m ruff check packages tests apps/demo-service deploy/demo-measurements
.\.venv\Scripts\python.exe -m ruff format --check packages tests apps/demo-service deploy/demo-measurements
.\.venv\Scripts\python.exe -m mypy packages/tracecarbon/src

cd apps\web
npm run lint; npm run typecheck; npm test -- --run; npm run build
npm run test:e2e     # Playwright + axe against a running seeded server on :8420
```

The browser check uses a locally installed Edge/Chrome when present and otherwise
Playwright's bundled Chromium. To run it in other engines, install them once with
`npx playwright install chromium firefox` and set
`TRACECARBON_BROWSERS=chromium,firefox` (or `edge`, `chrome`, or a comma-separated mix).
Pass names are prefixed with the browser name when that variable is set, so the default
local run still writes the unprefixed `desktop-*`/`mobile-*` screenshots in
`docs/screenshots/`.

Python tests use deterministic synthetic fixtures only — no live hardware, grid API or
internet access; the fetcher tests talk to an in-process HTTP stub on `127.0.0.1`. (Separate
manual validation runs against real CodeCarbon, PowerJoular and Prometheus are recorded in
[docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).) The
browser check visits all seven routes at desktop and mobile sizes, exercises
filtering, span selection, allocation, measurement detail and the incomplete/complete SCI
flow, and fails on console errors or serious/critical axe violations. CI also runs
`ruff format --check`, `pip-audit`, `npm audit`, `docker build` with a Trivy image scan,
the full Compose stack as a smoke test, browser e2e (Chromium and Firefox) against that
Compose stack, and dependency review. See [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md).

## Documentation

- [Glossary](docs/GLOSSARY.md)
- [Project status and verification record](docs/PROJECT_STATUS.md)
- [Research](docs/RESEARCH.md) · [Competitor analysis](docs/COMPETITOR_ANALYSIS.md) · [Standards and compatibility](docs/STANDARDS_AND_COMPATIBILITY.md) · [Product differentiation](docs/PRODUCT_DIFFERENTIATION.md)
- [Architecture](docs/ARCHITECTURE.md) · [Data model](docs/DATA_MODEL.md) · [Technical decisions (ADRs)](docs/TECHNICAL_DECISIONS.md)
- [Measurement and attribution](docs/MEASUREMENT_AND_ATTRIBUTION.md) · [SCI methodology](docs/SCI_METHODOLOGY.md)
- [API and CSV exports](docs/API.md) · [Tutorial](docs/TUTORIAL.md) · [Examples and expected results](docs/EXAMPLES.md) · [Trial report sheet](docs/TRIAL.md) · [Live validation runbook](docs/LIVE_VALIDATION.md) · [Scheduled retention examples](docs/RETENTION.md)
- [Security notes](docs/SECURITY.md) · [Deployment guide](docs/DEPLOYMENT.md) · [Development guide](docs/DEVELOPMENT.md) · [Release guide](docs/RELEASE.md) · [Launch kit](docs/OUTREACH.md) · [Skills and tooling](docs/SKILLS_AND_TOOLING.md)
- [Changelog](CHANGELOG.md) · [Contributing](CONTRIBUTING.md) · [Code of conduct](CODE_OF_CONDUCT.md) · [License (Apache-2.0)](LICENSE)

## Known limitations (short list)

- No TLS, multi-tenancy, per-user accounts or rate limiting; default bind is `127.0.0.1`.
  An optional single shared bearer token (`TRACECARBON_API_TOKEN`) protects `/api/*` and
  `/v1/*`; the bundled UI has a sidebar token control (sessionStorage per tab) for it, but
  there are no roles, expiry or audit trail. Use TLS and an authenticating reverse proxy if
  exposed.
- Detail CSV exports and the per-service breakdown report current state by default.
  Per-run exports and `GET /api/v1/allocations/runs/{run_id}` read one archived run's
  shares from `allocation_history`. The time series exports run summaries only.
  Exports never sum across runs, policies or observation windows, and allocation shares
  remain policy results, not measured energy. Pre-v3 runs whose per-span shares were
  overwritten before the archive migration have no archived shares (their run payload and
  unattributed slices remain).
- `tracecarbon prune` is CLI-only, deletes strictly older than the cutoff in one
  transaction, removes orphaned derived rows, and cannot be undone. SQLite `DELETE` does not
  overwrite freed pages; use `--vacuum` (and handle backups/volume copies separately) when
  physical removal matters.
- Correlation and allocation are CPU-time/energy-only models based on trace timing and
  resource identity; they do not measure per-span hardware energy. GPU, memory, embodied
  hardware and network energy are not modelled. `cpu-time-weighted/v1` divides a slice by
  a span's self-reported `tracecarbon.cpu_time_ms` when present, otherwise by its
  wall-clock duration as a CPU-time proxy; that weight is a model, not a measurement, and
  matters only relatively within one slice.
- `generic-json` trusts declared `method`/`direct_measurement` to classify evidence; it
  validates shape, not truthfulness. The same applies to SCI declarations.
- GSF SCI-for-OpenTelemetry semantic conventions are a Pre-Draft and are not adopted as a
  wire contract; see ADR-012.
- Green Metrics Tool imports support selected runtime energy metrics. Container shares overlap the machine total. Use `--metric` to select one series. Spanergy is planned.
- The Scaphandre Prometheus adapter reads timestamped text snapshots; Scaphandre's raw
  `/metrics` output has no sample timestamps and is rejected rather than given invented
  windows. The `scaphandre-json` adapter reads the JSON exporter's complete report array
  (epoch-second timestamps, top consumers per report) and requires `--host` for the host
  series. Per-process Scaphandre power is recorded as an `estimated` share of host power
  in both adapters. The Scaphandre Prometheus fetcher queries one supported metric from a
  Prometheus-compatible endpoint and renders a type-correct snapshot; it was exercised
  against a synthetic test series scraped by real Prometheus 3.17.0, not a live Scaphandre
  exporter.
- The Kepler and Scaphandre fetchers are verified against their unit stubs and a real
  Prometheus 3.17.0 range query, not against a live Kepler or Scaphandre exporter (which
  need a Linux host with RAPL/powercap, and eBPF for Kepler). Their fetch routes
  (`POST /api/v1/fetch/kepler`, `POST /api/v1/fetch/scaphandre`,
  `tracecarbon fetch kepler`, `tracecarbon fetch scaphandre`) make outbound HTTP requests
  to operator-supplied URLs. They are covered by the optional bearer token when it is
  configured; without it they are open like the rest of the API, so restrict them at the
  network/proxy layer or set `TRACECARBON_FETCH_ALLOWED_HOSTS` and/or
  `TRACECARBON_FETCH_BLOCK_PRIVATE=true` (off by default for local Prometheus use).
- CodeCarbon 3.3.3 writes CSV timestamps as local wall-clock time with no offset. Pass
  `--utc-offset` (or `utc_offset` in the API) when the producing host is not on UTC, or the
  imported window will be shifted and may not correlate with traces.
- The browser check is verified on Microsoft Edge, Playwright Chromium and Playwright
  Firefox. Safari/WebKit is not exercised by the scripted check.
- The per-service breakdown reports current stored shares only. It groups by policy and
  observation window, never sums different policies or overlapping observation windows
  together, and treats a date-range filter as selecting overlapping windows whose full
  observation bounds are reported. Unattributed energy belongs to its observation, not
  to a service; rows in `unattributed` carry the observation target's service label only
  as a grouping hint.
- Database migration v2 adds a current-state `allocation_unattributed` table backfilled
  from existing run history; migration v3 adds an append-only `allocation_history` table
  backfilled from the shares current at upgrade time. The append-only `allocation_runs`
  history is unchanged. The Services page has a read-only **Archived allocation runs**
  panel that lists archived runs and opens one run's record, stored totals and archived
  per-span shares (paginated) from the existing `GET /api/v1/allocations/runs` and
  `GET /api/v1/allocations/runs/{run_id}` endpoints. Shares are labelled as surviving
  history only, and shares or totals are never summed across runs or policies. When a
  run has no archived shares, the panel shows a warning if the run record says spans were
  allocated and an info notice if no spans were allocated; neither case is shown as a zero
  result. The
  [live validation runbook](docs/LIVE_VALIDATION.md) tracks the open Kepler/Scaphandre
  hardware check (issue #16); no live hardware validation is claimed yet.

## Roadmap

Priorities, not promises or dates. The current state and open risks are in
[docs/PROJECT_STATUS.md](docs/PROJECT_STATUS.md).

* **Shipped in v0.2.0:** PyPI package `tracecarbon-otel` 0.2.0 with the web UI bundled,
  GitHub release assets, GHCR container image and PyPI trusted publishing; landing page on
  GitHub Pages; browser e2e in CI against the Compose stack in
  Chromium and Firefox; Scaphandre Prometheus-snapshot/JSON adapters and Kepler/Scaphandre
  Prometheus fetchers; versioned allocation policies (`concurrent-equal-share/v1`,
  `cpu-time-weighted/v1`); per-service multi-window allocation breakdown; optional
  bearer-token authentication and sidebar token control; deterministic CSV exports and
  per-run allocation history; operator retention via `tracecarbon prune`.
* **Shipped in v0.2.1:** cross-run allocation CSV export
  (`tracecarbon export allocation-runs` and `GET /api/v1/export/allocation-runs`, contributed
  in PR #19); POSIX shell quick-starts alongside PowerShell; opt-in systemd/cron scheduled
  retention templates with dry-run-first guidance.
* **Shipped in v0.3.0:** read-only archived allocation-run view on the Services page with
  provenance, run-stored totals and paginated surviving-history shares (issues/PRs #14,
  #21, #22); Green Metrics Tool v5.0 runtime-energy adapter with separate measured and
  estimated series; `tracecarbon sci export`; `tracecarbon allocate --dry-run`;
  `order=asc` trace listing; `allocation_runs` count in status and health; observation CSV
  filters by `host` / `container_id`; Measurements page `host` / `container_id` filters;
  trial report sheet and issue template; live-validation bundle helper; 90 % CI coverage
  floor.
* **Next (v0.3.x / v0.4):** live validation of Scaphandre and Kepler on a Linux host with
  RAPL/powercap and BTF; Spanergy adapter decision; harden from real user feedback.
* **Later:** adopt GSF SCI-for-OTel semantic conventions if and when they reach a stable
  status; Collector-side sampling provenance; additional time-series exports and
  cloud-bill reconciliation import kept separate from measurement evidence.

## Contributing and license

See [docs/FAQ.md](docs/FAQ.md) for quick answers to common questions,
[CONTRIBUTING.md](CONTRIBUTING.md) and [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md). New
contributors can start from the
[`good first issue`](https://github.com/gaurav09x/TraceCarbon/labels/good%20first%20issue)
and [`help wanted`](https://github.com/gaurav09x/TraceCarbon/labels/help%20wanted) labels,
or open a [Discussion](https://github.com/gaurav09x/TraceCarbon/discussions). Report
security issues privately as described in [SECURITY.md](SECURITY.md).

Apache-2.0. See [LICENSE](LICENSE).
