# Changelog

All notable changes to TraceCarbon are documented here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project adheres to
[Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

* Deterministic trace-summary CSV export via `GET /api/v1/export/traces` and
  `tracecarbon export traces` (#88), supporting `start`, `end`, `service`, `status`,
  `search`, `order` (`asc`/`desc`) and `--out`, with formula-injection neutralization on
  string cells and current policy-allocated energy totals labelled as
  `current_allocated_joules` / `current_allocated_kwh`.

### Added

* `tracecarbon backup <destination>` CLI command using the SQLite online backup API with
  `--force`, automatic parent-directory creation, atomic write, and `PRAGMA integrity_check`
  verification (#78).
* Optional outbound fetch target restrictions: `TRACECARBON_FETCH_ALLOWED_HOSTS`
  (exact comma-separated hostnames) and `TRACECARBON_FETCH_BLOCK_PRIVATE=true`
  (refuse targets resolving to loopback, private, link-local, multicast, reserved,
  unspecified or IPv4-mapped/6to4/Teredo forms, and pin the validated IP for the
  request, ignoring proxy environment variables). Defaults stay permissive for local
  Prometheus use; see `docs/SECURITY.md` and ADR-023.
* Every HTTP response now includes `X-Request-ID` (safe inbound id reused, otherwise a
  random 32-hex id). New opt-in `TRACECARBON_ACCESS_LOG=text|json` (default `off`)
  emits one structured line per request to the `tracecarbon.access` logger without
  query strings, headers, bodies or tokens; invalid values fail startup.
* Added ADR-023 recording the security-boundary decision.
* Minimal reverse-proxy and TLS deployment guide (`docs/DEPLOYMENT.md`, PR #84) covering
  loopback binding, `TRACECARBON_API_TOKEN`, fetch target policy, Caddy/nginx route
  restrictions, backups/retention and alpha boundaries (#79).
* Seeded randomized allocation-conservation tests across all policies (PR #83), covering
  run-level and per-observation conservation, determinism, provenance and invalid policy
  names (#80).

## [0.3.0] - 2027-01-02

### Added

* Import Green Metrics Tool v5.0 runtime energy from saved JSON responses (#70). Machine
  readings and estimated container shares are separate observations.
* Measurements page filters for `host` and `container_id`, matching the existing
  `GET /api/v1/measurements` query parameters, with Vitest coverage.
* `docs/TRIAL.md` and a **Trial report** issue template for external testers, with
  sanitization rules and a fill-in report sheet.
* `scripts/collect-live-validation-bundle.sh` gathers host facts, tool versions and an
  optional status snapshot for issue #16; it does not sanitize snapshots and says so.
* A docs-hygiene test now checks that the README status version, README install pins and
  the dated CHANGELOG entry match `pyproject.toml`. The CI coverage floor was raised from
  75 % to 90 % (current suite coverage is above 96 %).

* Read-only archived allocation-run view on the Services page (issue #14): lists archived
  runs from `GET /api/v1/allocations/runs`, opens one run and its archived per-span shares
  from `GET /api/v1/allocations/runs/{run_id}` (paginated), shows run provenance
  (`run_id`, `created_at`, window, policy, parameters, warnings) and the run's own stored
  totals, labels shares as surviving history only, keeps runs with missing archived
  history visible, and never sums shares across runs or policies. Loading, empty, 401
  token-required, 404 unknown-run and API-failure states are covered by Vitest tests.
  No backend, schema or export change was needed: the panel reads only the two existing
  endpoints.
* `scripts/validate-posix-quickstart.sh`: repeatable clean-container check of the README
  POSIX PyPI quick-start (`python:3.12-slim`, published `tracecarbon-otel` wheel).
* `docs/LIVE_VALIDATION.md`: runbook and evidence checklist for the open live
  Kepler/Scaphandre validation (issue #16), with host prerequisites, exact fetch commands,
  sanitization rules and a fill-in record template; no live validation is claimed yet.
* `GET /api/v1/traces` can return oldest-first results with `order=asc`. The default remains
  newest first (PR #57).
* `tracecarbon status` and `GET /api/v1/health` report the number of stored allocation runs (PR #58).
* `tracecarbon allocate --dry-run` previews allocation results and the number of planned records
  without storing the run or its allocation rows (PR #60).
* A [Docker Compose tutorial](docs/TUTORIAL.md) walks through the synthetic demo from setup to an
  SCI report (PR #62).
* `tracecarbon sci export` exports a saved SCI report as Markdown or JSON (PR #63).
* Observation CSV exports can filter by host name or ID and by container ID in the CLI and API (PR #65).

### Changed

* The Services page archived allocation-runs panel now tells two empty-share cases apart
  (PR #21): a run with allocated spans and no archived shares shows a warning that its
  history is missing, while a run with no allocated spans shows an info notice. The run
  record and stored totals stay visible in both cases.
* README records that the POSIX PyPI quick-start was executed in a clean
  `python:3.12-slim` container on 2027-01-01, distinct from a bare-metal Linux/macOS run.
* `.table-wrap` is now a positioned containing block, so a screen-reader-only table
  caption or column label can no longer widen the whole page past the viewport. This was
  found by the browser check of the new Services panel: the page scrolled horizontally at
  1440 px and 390 px before the fix.
* The #14 panel quality column now shows only the quality grade and a warning count
  (for example `3 warnings`), not the full warning paragraphs for every share row.

### Fixed

* Pressing Escape closes the Measurements detail panel and returns focus to the observation row's
  button (PR #59).
* Dismissing the mobile navigation returns keyboard focus to the menu button (PR #61).

### Verified

* Added regression checks for missing screenshots in Markdown and for web token storage, API error
  messages, request updates and background polling (PRs #52, #54, #55 and #56).
* Archived allocation-run UI pass, 2027-01-01: web `npm run lint`, `npm run typecheck`,
  `npm test -- --run` (**32 passed**, 2 files) and `npm run build` clean. A Chromium
  Playwright check against a freshly seeded demo database (desktop 1440×900 and mobile
  390×844) found no console errors and no axe violations. It found two layout problems,
  both fixed: share rows were ~408 px tall because the full quality warning text wrapped
  in a narrow column, and the page had horizontal overflow. After the fix rows are compact
  and `scrollWidth` equals the viewport at both widths. Docs hygiene and packaging tests
  (`pytest -q tests/test_docs_hygiene.py tests/test_packaging.py`) passed (7 passed) after
  the README, CHANGELOG and PROJECT_STATUS updates.
* PR #22 merged on 2027-01-01 as merge commit `408830e` (branch
  `feat/14-archived-allocation-runs`, head `16ec308`); issue #14 is closed. CI run
  `53150655461` on `408830e` passed all six active jobs (Dependency review skipped on
  push) and Pages build and deployment run `53150654274` succeeded. Issue #16 received a
  host-blocker comment and stays open (no RAPL/powercap or BTF on the build host).

## [0.2.1] - 2027-01-01

### Added

* Opt-in scheduled retention examples in `docs/RETENTION.md` and `deploy/retention/`:
  systemd service/timer and cron templates (dry-run first, logs, explicit `--vacuum`
  caveat), plus container and Windows Task Scheduler guidance. TraceCarbon still has no
  built-in scheduler, HTTP prune/delete route or hidden background job; examples are opt-in
  and tested for drift with `tests/test_retention_examples.py`.
* README install and source quick-starts now show both Windows PowerShell and Linux/macOS/WSL
  POSIX shell commands, using `.venv/bin/python` and `.venv/bin/tracecarbon` for the POSIX
  paths. The POSIX commands are clearly marked as not executed by the maintainer on Linux or
  macOS; the PowerShell commands and the Ubuntu CI suite were executed. Packaging metadata
  tests now assert both shell variants stay present.
* `tracecarbon export allocation-runs` and `GET /api/v1/export/allocation-runs`
  export a deterministic [time series of allocation runs](docs/API.md#allocation-runs-over-time)
  with policy provenance and the availability of archived shares.

## [0.2.0] - 2027-01-01

### Added

* **Distribution, discoverability and release readiness (v0.2).** The Python distribution
  is now `tracecarbon-otel` (the import package and CLI stay `tracecarbon`; the plain
  `tracecarbon` name on PyPI is an unrelated project). The release workflow builds the
  React UI before packaging, copies it into the ignored
  `packages/tracecarbon/src/tracecarbon/webui` directory, verifies the wheel contains
  `tracecarbon/webui/index.html`, and `tracecarbon serve` falls back to that bundled UI when
  no local `apps/web/dist` exists. The release workflow also publishes
  `ghcr.io/gaurav09x/tracecarbon` (`<version>`, `sha-<short>`, `latest`; OCI source/revision
  labels and no provenance attestations so the final GHCR manifest is accepted), publishes a
  non-draft GitHub release, and publishes to PyPI through a trusted-publishing job
  (`vars.PYPI_PUBLISH_ENABLED == 'true'`, environment `pypi`, OpenID Connect) with no
  stored token; `tracecarbon-otel` 0.2.0 is live at <https://pypi.org/project/tracecarbon-otel/0.2.0/>. Adds a
  standalone landing page (`docs/index.html` with `docs/.nojekyll`) for GitHub Pages,
  `docs/RELEASE.md`, `docs/OUTREACH.md`, POSIX setup commands, corrected issue-template
  links, project URLs and classifiers in `pyproject.toml`, and packaging/docs-hygiene tests
  (including broken relative Markdown link detection and bundled-UI resolution).
* **Archived per-run allocation shares and per-run CSV exports (v0.2).** SQLite migration
  v3 adds append-only `allocation_history` (same columns and full `AllocationRecord`
  payload as `allocations`, indexed by run/observation/trace/span/service), backfilled
  from the shares current at upgrade time. `Database.replace_allocations` now writes every
  new record to both current `allocations` and `allocation_history` in one transaction
  (`INSERT OR IGNORE`, idempotent for identical record ids), so reruns and policy switches
  no longer lose an earlier run's per-span shares. New read-only access:
  `Database.get_allocation_run`, `Database.query_allocation_history`,
  `service.allocation_run_detail` (with `AllocationRunNotFound`) and
  `GET /api/v1/allocations/runs/{run_id}` (paginated run payload + archived shares,
  `404` for unknown runs, empty shares for pre-v3 runs whose shares were overwritten
  before upgrade); `tracecarbon export allocations|unattributed --run-id` and
  `GET /api/v1/export/{allocations,unattributed}?run_id=...` (per-run shares from
  `allocation_history`, per-run unattributed slices from the run payload, unknown run
  CLI exit `2` / API `404`, header-only allocations CSV when no archive exists);
  defaults remain current-state and CSV columns/serialization are unchanged. Retention
  (`tracecarbon prune`) now also deletes `allocation_history` rows when their observation
  or run is old or missing. Adds 6 backend tests (341 total; 96.09 % coverage), ADR-021,
  and updates to DATA_MODEL, ARCHITECTURE, MEASUREMENT_AND_ATTRIBUTION, EXAMPLES, SECURITY,
  README and PROJECT_STATUS.
* **Scaphandre live Prometheus fetch (v0.2).** New explicit one-shot fetcher available as
  `tracecarbon fetch scaphandre` and `POST /api/v1/fetch/scaphandre`, plus a **Fetch a
  Scaphandre snapshot** form on the Integrations page (Kepler/Scaphandre source switch).
  Each invocation sends exactly one bounded `GET <base>/api/v1/query_range` for one
  explicitly selected metric — `scaph_host_power_microwatts` (default, gauge, measured
  platform telemetry), `scaph_host_energy_microjoules` (counter, measured hardware counter)
  or `scaph_process_power_consumption_microwatts` (gauge, estimated modelled share) — with
  no `zone` and no implicit multi-metric fan-out; unsupported names are rejected before any
  network I/O. The rendered timestamped snapshot carries the matching `# TYPE` and is
  imported through the unchanged `scaphandre-prometheus` adapter, with `query_url`,
  `promql`, `query_start`, `query_end` and `query_step` merged into `raw_reference.extra`.
  Both fetchers share URL validation, no-redirect, timeout and size-cap rules; the CLI
  accepts `--out`, `--no-import`, `--preview` and identity flags (no `--zone`), and the API
  takes identity fields with `process_pid`. Validated against real Prometheus 3.17.0
  scraping a synthetic test series (2026-12-31), not a live Scaphandre exporter; live
  Scaphandre still needs RAPL/powercap. Adds 17 backend fetch tests (335 total),
  `test_auth.py` coverage for the protected fetch route, two web tests (24 total), an
  updated Integrations page, ADR-020 and documentation updates. The earlier
  `scaphandre-json` entry's "live Prometheus querying remains not implemented" note is
  superseded by this entry.
* **`scaphandre-json` adapter (v0.2).** Imports the JSON array written by Scaphandre
  v1.0.3's JSON exporter (`src/exporters/json.rs`, checked 2026-12-31) through
  `tracecarbon import scaphandre-json <file>` and the existing `POST /api/v1/import`
  (`adapter=scaphandre-json`). Each report is a gauge: `host.consumption` in microwatts
  becomes host power over `[t_i, t_i+1)` recorded as `measured` /
  `measured_platform_telemetry` (quality medium); `consumers[].consumption` becomes
  per-process power recorded as `estimated` / `modeled_estimate` (quality low) because
  Scaphandre splits host power by CPU-usage share. Consumer `container.id`/`name` map to
  container identity and `pid`/`exe` to process identity; Kubernetes labels are absent from
  this exporter and require explicit identity options. The final report's samples are
  dropped, consumers missing from a report simply have no window for that interval (top N
  only, default 10), and `cmdline` is always stored as `[redacted]`. Requires one complete
  JSON array (a file still being appended to is rejected as invalid JSON). Optional
  `--metric` selects `scaph_host_power_microwatts` or
  `scaph_process_power_consumption_microwatts`; omitting it or passing `all` imports both.
  Adds the synthetic fixture `examples/scaphandre/scaphandre_export.json`, adapter tests
  and an API import test. At the time of this pass, Scaphandre live Prometheus querying was
  not yet implemented; the entry above adds it.
* **Deterministic CSV exports (v0.2).** New `tracecarbon.export` module with fixed
  `OBSERVATION_COLUMNS`, `ALLOCATION_COLUMNS` and `UNATTRIBUTED_COLUMNS`, exposed as
  `tracecarbon export {observations,allocations,unattributed}`
  (`--db`, `--start`, `--end`, `--source`, `--service`, `--policy`, `--measurement-type`,
  `--evidence-class`, `--out`; stdout when `--out` is omitted or `-`, JSON summary when
  writing a file) and `GET /api/v1/export/{observations,allocations,unattributed}` (`text/csv;
  charset=utf-8` attachment, same filters). Exports are read-only current-state views:
  observations carry reported value/unit plus provenance and evidence class; allocation
  rows are current shares joined to their observation with policy/run/basis/inputs; the
  unattributed export is a separate observation-level table. Formats are fixed: UTF-8 without
  BOM, LF line endings, minimal quoting, `repr` floats, compact sorted JSON cells, UTC
  ISO-8601 datetimes, deterministic ordering. Window filters select overlapping observations
  while exporting their full stored bounds; sources/policies/services/types never sum across
  policies or windows. Invalid dates, inverted windows, unknown policies or unknown enum
  filters return API `422` / CLI exit `2`. Documented in
  [docs/DATA_MODEL.md](docs/DATA_MODEL.md), [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md),
  [docs/EXAMPLES.md](docs/EXAMPLES.md) and ADR-018; tests in `tests/test_export.py`.
* **Operator retention tooling: `tracecarbon prune` (v0.2).** New `tracecarbon.retention`
  (`parse_duration`, `cutoff_from_now`, `RetentionError`, `DURATION_HELP`) and
  `Database.prune(cutoff, dry_run=False, vacuum=False)` exposed only as a CLI command:
  `tracecarbon prune --db ... --older-than DURATION [--now ISO] [--dry-run] [--vacuum]`.
  `--older-than` accepts one positive integer with unit `s`, `m`, `h`, `d` or `w`;
  fractional/compound/zero/negative values and bad `--now` exit `2` with `error:` on stderr.
  Deletion is a single transaction, strictly older than the UTC cutoff (`period_end`,
  `end_time`, `window_end`, `created_at`), in child-before-parent order: current
  allocations and unattributed slices whose observation is old or missing, then
  observations, spans, allocation runs and SCI reports. `--dry-run` returns identical
  per-table counts without mutation; `--vacuum` rebuilds the file after commit. A non-dry-run
  prints a stderr NOTE about SQLite `secure_delete`, file shrinkage and backups. No HTTP
  route and no automatic schedule. Documented in [README.md](README.md),
  [docs/SECURITY.md](docs/SECURITY.md), [docs/DATA_MODEL.md](docs/DATA_MODEL.md) and
  ADR-018; tests in `tests/test_retention.py`.
* **Web UI: allocation policy selector, by-service breakdown, Kepler fetch form and API
  token handling (v0.2).**
  * Trace detail loads `GET /api/v1/allocation-policies` into an accessible **Allocation
    policy** select and posts `{"policy": "<id>"}` to `/api/v1/allocations/run`; the success
    notice names the policy from the response.
  * Services adds an **Allocation by service and window** panel fed by
    `GET /api/v1/allocations/by-service` (filters: UTC window start/end, service, policy;
    inverted or malformed windows rejected client-side before any request). It lists
    per-policy totals in separate rows with an explicit mixed-policy notice and never shows
    a combined grand total; per-service rows show each observation window's full bounds,
    allocated/unattributed energy, coverage, run ids and policy parameters; unattributed
    slices remain observation-level, unallocated observations are listed with reasons, and
    policy assumptions/limitations are expandable. The existing service ledger now labels
    its allocated column "(all policies)" with a caveat pointing to the breakdown.
  * Integrations adds the **Fetch a Kepler snapshot** form (`POST /api/v1/fetch/kepler`):
    URL, UTC start/end, step, metric, zone, timeout and optional identity fields with
    client-side validation, a summary table (query URL, PromQL, window, series/samples) and
    `422`/`502` errors; copy now states this explicit query is the only network-calling
    feature. Overview copy no longer hardcodes `concurrent-equal-share/v1`.
  * New `auth.ts` (token in memory mirrored to tab `sessionStorage`), `TokenControl` in the
    sidebar on every route, bearer header injection in `apiGet`/`apiSend`, a single
    authentication-required message on `401`, and `useApi` refetch on token change with
    stale requests aborted. The token is validated to the 16-character minimum client-side
    and never rendered after saving. Documented in ADR-019 and
    [docs/SECURITY.md](docs/SECURITY.md); web tests expanded from 14 to 22.
* **Optional API bearer-token authentication (v0.2).** Set `TRACECARBON_API_TOKEN` (or
  pass `api_token=` to `create_app`) to require `Authorization: Bearer <token>` on every
  `/api`, `/api/*`, `/v1` and `/v1/*` request, including `/api/v1/health`, imports,
  allocation/SCI writes, `POST /api/v1/fetch/kepler` and the OTLP receiver
  `POST /v1/traces`. Unset/empty keeps the default local-first unauthenticated behaviour.
  Tokens must be a single printable-ASCII string without whitespace and at least 16
  characters; malformed values fail startup (`create_app` raises `ValueError`, `tracecarbon
  serve` prints an error without the value and exits 2 before creating the database).
  The gate runs in the outermost HTTP middleware before routing, body reading or database
  access, compares with `hmac.compare_digest`, returns the same `401`
  `{"detail": "authentication required"}` with `WWW-Authenticate: Bearer
  realm="TraceCarbon"` and the normal security headers for missing/malformed/wrong
  credentials, and never logs or echoes the token. `/docs`, `/redoc`, `/openapi.json` and
  static UI files stay public; OpenAPI adds a `BearerAuth` security scheme and top-level
  security requirement when auth is on. New `tracecarbon.api.auth` module
  (`resolve_api_token`, `bearer_credential`, `token_matches`,
  `AuthConfigurationError`). The Compose Collector exporter, feeder and TraceCarbon health
  checks (also the Dockerfile `HEALTHCHECK`) forward `TRACECARBON_API_TOKEN` when set. The
  bundled web UI has a sidebar token control (see the web UI entry above) that sends the
  bearer header on its API calls. Documented in [README.md](README.md),
  [SECURITY.md](SECURITY.md), [docs/SECURITY.md](docs/SECURITY.md), `.env.example` and
  ADR-017. One shared secret only: no users, roles, expiry, revocation list or audit log.
* **Per-service multi-window allocation breakdown (v0.2).** Read-only
  `service.allocation_by_service`, exposed as `GET /api/v1/allocations/by-service`
  (filters `service`, `policy`, `start`, `end`) and `tracecarbon allocations`. It groups the
  **current** stored shares by `(service, policy)` and observation window, reporting per
  window the full observation bounds, allocated joules/kWh, observation energy, share
  fraction, unattributed joules, conservation ratio, `fully_attributed`, run ids, target
  bases and quality grades, plus per-window and per-service policy provenance/parameters.
  Totals are kept separate per policy (`totals_by_policy`, `mixed_policies`) and never
  summed across policies; unattributed energy is listed at the observation level under
  `unattributed`; allocatable observations with neither current shares nor a current
  unattributed slice appear under `unallocated_observations`; date-range filters select
  overlapping observation windows while reporting their full bounds. Added SQLite
  migration v2 with a current-state `allocation_unattributed` table maintained
  transactionally by `Database.replace_allocations` (so reruns leave no stale slice) and
  backfilled from stored run history on upgrade (observations with current shares take the
  slice only from the run that produced them). Unknown policy or inverted window is API
  `422` / CLI exit `2`. CLI output is JSON with `evidence_class: "allocated"` and a `note`
  explaining it is a summary of policy results, not measurements. Documented in
  [docs/MEASUREMENT_AND_ATTRIBUTION.md](docs/MEASUREMENT_AND_ATTRIBUTION.md) §4 and ADR-016.
* **Pluggable allocation policies (v0.2).** A versioned policy registry in
  `tracecarbon.allocation` with frozen `AllocationPolicy` entries, `register_policy`,
  `get_policy`, `allocation_policies` and `policy_registry_info`. The default remains
  `concurrent-equal-share/v1` (unchanged id, version, basis, assumptions and equal-share
  behaviour). Added `cpu-time-weighted/v1`: each slice's energy is divided among active
  eligible spans in proportion to their weight; the weight is the positive finite
  `tracecarbon.cpu_time_ms` span attribute in milliseconds when present, otherwise the
  span's wall-clock duration in milliseconds as a documented CPU-time proxy. Weights are a
  model, not a measurement, and are only relative within one slice. `AllocationRun` and
  `AllocationRecord` now carry `policy_parameters` (e.g. `cpu_time_attribute`,
  `weight_unit`, `fallback_weight_basis`) and each record's `inputs` includes
  `span_weight` and `span_weight_source` (`cpu_time_attribute` or `duration_proxy`).
  Unknown policy ids raise `AllocationPolicyError` (API `422`, CLI exit `2`).
  `GET /api/v1/allocation-policies` lists the registry; `tracecarbon allocate --policy
  <id>` and `POST /api/v1/allocations/run` with `{"policy": "<id>"}` select a policy;
  `GET /api/v1/allocations?policy=<id>` filters stored shares. Stored records without
  `policy_parameters` still validate (default `{}`). Documented in
  [docs/MEASUREMENT_AND_ATTRIBUTION.md](docs/MEASUREMENT_AND_ATTRIBUTION.md) §4 and
  ADR-015.
* **`utc_offset` import option** (`--utc-offset` on `tracecarbon import`, `utc_offset` form
  field on `POST /api/v1/import`, `ImportOptions.utc_offset`; `Z`, `±HH:MM` or `±HHMM`,
  range −14:00..+14:00) for timezone-less timestamps in CodeCarbon, PowerJoular ISO and
  generic JSON imports. Verified against a real CodeCarbon 3.3.3 row written on a UTC+05:30
  host: `2026-12-29T16:12:02` imported with `--utc-offset +05:30` becomes the window ending
  `2026-12-29T10:42:02Z`, matching the run; without the option naive timestamps stay UTC as
  before. Timestamps that already carry an offset are never rewritten; invalid values fail
  with API `422` / CLI exit 2 before parsing.
* **Browser e2e in CI on Chromium and Firefox.** `apps/web/e2e/ui-check.mjs` now accepts
  `TRACECARBON_BROWSERS=chromium,firefox` (or `edge`, `chrome`, or a mix), launches
  Playwright's bundled Chromium/Firefox or a local executable per engine, prefixes
  screenshots with the browser name when several are requested, and ignores Firefox's
  `NS_BINDING_ABORTED` for requests cancelled by navigation (as it already did Chromium's
  `net::ERR_ABORTED`). The `Docker build` CI job now installs Node 22, web dependencies and
  Playwright's Chromium and Firefox (`--with-deps`) and runs the e2e check against the live
  Compose stack on port 8420, uploading the screenshots as the `e2e-screenshots` artifact.
* **Kepler HTTP snapshot fetcher** (`tracecarbon fetch kepler` and `POST /api/v1/fetch/kepler`)
  for Prometheus-compatible `/api/v1/query_range` endpoints. It queries
  `kepler_container_cpu_joules_total{zone="package"}` over an explicit ISO-8601 range and
  step, renders the matrix as a timestamped Prometheus text snapshot (non-finite samples
  skipped and counted), and imports it through the unchanged pure `kepler-prometheus`
  parser — adapters still make no network calls. Each observation's `raw_reference.extra`
  gains deterministic provenance: `query_url`, `promql`, `query_start`, `query_end`,
  `query_step`. Request validation rejects bad URLs (non-HTTP(S), credentials, query
  string, fragments), invalid/zero steps, steps larger than the range, inverted ranges and
  timeouts above 60 s before any network call. The fetcher refuses redirects, caps the
  response at `TRACECARBON_MAX_IMPORT_BYTES`, and reports HTTP/query/JSON/shape failures as
  `502` in the API (exit 2 in the CLI) and empty or all-NaN results as `422`. Added
  `--out` to save the snapshot and `--no-import` for fetch-only use; re-fetching the same
  range is idempotent. Response format checked against Prometheus `docs/querying/api.md`
  (v3.17.0, 2026-12-11) and Kepler `docs/user/metrics.md` on 2026-12-29.
* `ImportOptions.raw_extra` so callers can attach extra deterministic provenance that
  adapters that support it (Kepler) merge into `raw_reference.extra`.
* **`scaphandre-prometheus` adapter** (Scaphandre v1.0.3, Apache-2.0; format import only) for
  Prometheus text snapshots with explicit millisecond timestamps:
  `scaph_host_energy_microjoules` counter deltas → joules (`measured`),
  `scaph_host_power_microwatts` and `scaph_process_power_consumption_microwatts` gauges →
  left-sample power windows in watts (host power `measured`; per-process power `estimated`,
  `modeled_estimate`, quality `low`, because Scaphandre derives it from CPU-usage share).
  Labels map to `container_id`/`container_name`, Kubernetes pod/namespace/node, and process
  `pid`; explicit importer options override labels. `cmdline` and credential-like label
  values are stored as `[redacted]`. At least two timestamped samples per series are
  required; Scaphandre's raw `/metrics` output carries no timestamps and is refused with an
  explanatory error. `--metric` is optional (omit or `all` for every supported metric
  present; otherwise one supported metric name). New synthetic example
  `examples/scaphandre/scaphandre_snapshot.txt` and tests; the Compose feeder imports it and
  the CI smoke assertion is raised to `observations >= 30`.
* CI `docker` job now runs a **Compose smoke test** on the GitHub runner: `docker compose
  up -d --build`, wait for the one-shot `demo-measurements` container, assert through the
  API that 20 spans / 30 observations / 20 allocations / 1 complete SCI report and 4
  `checkout-demo` traces are stored, then `docker compose down -v --remove-orphans`.
* The Compose feeder now stores one **synthetic SCI report** (`POST /api/v1/sci/calculate`,
  R = 4 driven checkout requests, energy 0.5 kWh, intensity 200 gCO2e/kWh, embodied
  150 gCO2e → `62.5 gCO2e per synthetic checkout request`), with every input labelled
  synthetic, so the SCI screen and the browser e2e script work on a fresh database.

### Fixed

* **PowerJoular 2.0.0 process CSV sentinel rows.** A real Windows run wrote `-1.0000` in both
  `CPU Usage` and `CPU Power` for every second after the monitored process could no longer be
  read, and the adapter refused the whole file as negative power. Process-file `-1.0000`
  samples are now treated as sentinels: intervals touching them are skipped and counted in a
  warning, a file whose intervals are all sentinel is refused with an explanatory error, and
  other negative power values are still rejected.
* **CodeCarbon 3.3.3 local-time timestamps.** CodeCarbon writes its CSV `timestamp` as local
  wall-clock time with no offset (`datetime.now()`), so on a UTC+05:30 host a real row was
  stored 5 h 30 min after the run and could not correlate with traces. The new `utc_offset`
  option (see Added) lets the importer supply the producing host's offset; documented in the
  adapter limitations, README and [docs/MEASUREMENT_AND_ATTRIBUTION.md](docs/MEASUREMENT_AND_ATTRIBUTION.md).
* Fixed Prometheus label unescaping in the Kepler adapter to decode `\\`, `\"` and `\n` in a
  single pass, so a label value containing a literal backslash followed by `n` round-trips
  correctly instead of turning into a newline (latent bug surfaced by the fetcher rendering
  label values back into text).

### Changed

* **Compose and Collector can forward the optional API token.** `docker-compose.yml` passes
  `TRACECARBON_API_TOKEN` to the TraceCarbon service, the Collector, the feeder and the
  health checks; `deploy/otel/collector.yaml` always sends an `Authorization: Bearer` header
  (ignored when auth is off); `deploy/demo-measurements/send_examples.py` adds the header
  when the variable is set; the Dockerfile and Compose health checks include it. With the
  variable unset the stack behaves exactly as before.
* **Database migration v2.** `allocations` stays the current-share table; a new
  `allocation_unattributed` table stores the current unattributed slice per observation.
  `Database.replace_allocations` clears stale slices for touched observations; existing v1
  databases are upgraded and backfilled on `migrate()`. `clear_demo_data` also clears the
  new table. `/api/v1/health` storage now reports `schema_version: 2`.
* **Allocation replacement is policy-independent.** `Database.replace_allocations` now
  deletes the current allocation rows for every observation a run touches, regardless of
  which policy produced them, so switching policy (for example from
  `concurrent-equal-share/v1` to `cpu-time-weighted/v1`) replaces shares instead of
  adding a second set that would double count in totals. Windowed runs affect only the
  observations they touch. Allocation runs stay append-only history; records carry their
  own `policy` and `policy_parameters`.
* `ImportOptions.metric` now defaults to `None` instead of a Kepler metric name. Kepler
  still defaults to `kepler_container_cpu_joules_total` inside its parser; the CLI and API
  pass `--metric` through unchanged so Scaphandre can import all supported metrics present.
  Kepler `--zone` still defaults to `package`.
* The feeder's `_wait_for_traces` now waits until every driven trace reports all five
  spans before running allocation. The demo service exports spans in a batch, so a trace
  could previously appear with only its root span and the allocation missed later
  children (17 instead of 20 spans in one local run).

### Verified

* GitHub Actions run `53111328645` (commit `b46ef52`): all six jobs green (Python 3.11/3.12
  on Ubuntu and Windows, Web UI, Docker build with Trivy + Compose smoke test +
  Chromium/Firefox e2e), Dependency review skipped on push. First run including SQLite
  migration v3, append-only `allocation_history`, `GET /api/v1/allocations/runs/{run_id}`,
  per-run CSV exports and allocation-history retention pruning.
* Allocation-history pass, 2027-01-01: local **341 Python tests passed**, 1 warning,
  **96.09 %** coverage; ruff check/format (`47 files already formatted`) and mypy clean;
  wheel built (`tracecarbon-0.1.0-py3-none-any.whl`, 124,866 bytes). No web source files
  changed and the web gates were not re-run. No live adapter or Prometheus run this pass.
* GitHub Actions run `53108434394` (commit `b27095c`): all six jobs green (Python 3.11/3.12
  on Ubuntu and Windows, Web UI, Docker build with Trivy + Compose smoke test +
  Chromium/Firefox e2e), Dependency review skipped on push. First run including the
  Scaphandre live Prometheus fetch (`tracecarbon fetch scaphandre`,
  `POST /api/v1/fetch/scaphandre`), its tests and the Integrations Scaphandre form. Earlier
  documentation-only follow-ups: run `52921031885` (commit `89733bf`) and run `52920633003`
  (commit `77caa99`), all six jobs green.
* Scaphandre live fetch pass, 2026-12-31: local **335 Python tests passed**, 1 warning,
  **96.04 %** coverage; ruff check/format and mypy clean; web **24 Vitest tests passed**,
  lint/typecheck/build clean. The Scaphandre fetcher was exercised against a real
  Prometheus 3.17.0 container scraping a synthetic `scaph_host_power_microwatts` test
  series (1 series / 5 samples to 4 measured one-second windows), not a live Scaphandre
  exporter (no RAPL/powercap on this WSL2 host).
* GitHub Actions run `52919343367` (commit `efc1622`): all six jobs green (Python 3.11/3.12
  on Ubuntu and Windows, Web UI, Docker build with Trivy + Compose smoke test +
  Chromium/Firefox e2e), Dependency review skipped on push. First run including the
  `scaphandre-json` adapter and its synthetic JSON fixture. Earlier documentation-only
  follow-ups: run `52920633003` (commit `77caa99`), run `52916961315` (commit `ee82250`)
  and run `52916541522` (commit `8064fca`), all six jobs green.
* Scaphandre JSON exporter pass, 2026-12-31: local **320 Python tests passed**, 1 warning,
  **95.95 %** coverage; ruff check/format and mypy clean. The synthetic fixture
  `examples/scaphandre/scaphandre_export.json` imports 9 observations through
  `tracecarbon import scaphandre-json` (3 host measured power windows, 3 container process
  windows, 3 plain process windows) and exports 9 observation rows with no occurrence of
  the fixture's synthetic secret command-line value. Not run against a live Scaphandre
  daemon (no RAPL/powercap on this WSL2 host).
* GitHub Actions run `52916541522` (commit `8064fca`): all six jobs green, documentation-only
  follow-up recording run `52916032532`.
* GitHub Actions run `52916032532` (commit `23ced8d`): all six jobs green (Python 3.11/3.12
  on Ubuntu and Windows, Web UI, Docker build with Trivy + Compose smoke test +
  Chromium/Firefox e2e against the Compose stack), Dependency review skipped on push.
  Includes deterministic CSV exports and `tracecarbon prune`, plus the allocation-policy
  selector, Services allocation breakdown view, Kepler fetch form and sidebar API token
  control.
* CSV export, retention and web UI pass, 2026-12-31: local **313 Python tests passed** (11
  new in `tests/test_export.py`, 26 in `tests/test_retention.py`), **96.16 %** coverage,
  ruff check/format and mypy clean; web **22 Vitest tests passed**, lint/typecheck/build
  clean and `npm audit` found 0 vulnerabilities; Chromium+Firefox Playwright+axe e2e passed
  against a freshly seeded server after adding keyboard-accessible table wrappers flagged
  by the first run; CLI smoke exported observations/allocations/unattributed CSVs and ran
  `prune --dry-run`/`--vacuum`.
* GitHub Actions run `52715135420` (commit `060f4cb`): all six jobs green,
  documentation-only follow-up recording run `52714675812`.
* GitHub Actions run `52714675812` (commit `aa26ef9`): all six jobs green, documentation-only
  follow-up recording run `52714256098`.
* GitHub Actions run `52714256098` (commit `2d22409`): all six jobs green (Python 3.11/3.12
  on Ubuntu and Windows, Web UI, Docker build with Trivy + Compose smoke test +
  Chromium/Firefox e2e), Dependency review skipped on push. Records the optional bearer-token
  API authentication pass and Compose/Collector/feeder/health-check forwarding.
* Optional API authentication pass, 2026-12-30: local **276 Python tests passed** (25 new
  auth tests in `tests/test_auth.py`), ruff check/format and mypy clean. Tests cover token
  validation (empty/disabled, minimum length, whitespace/control/non-ASCII rejection),
  header parsing, constant-time comparison helper, 401s with security headers for missing,
  malformed, wrong-scheme and wrong tokens on API and OTLP routes with nothing stored,
  valid-token access to API/OTLP/breakdown/policy routes, public docs/OpenAPI/static UI and
  the OpenAPI `BearerAuth` scheme, explicit `api_token` precedence and `""` disabling,
  startup failure without creating the database, and the `serve` CLI error path. The
  bundled web UI was not changed.
* GitHub Actions run `52709806054` (commit `ca6bbb6`): all six jobs green,
  documentation-only follow-up recording run `52709288911`.
* GitHub Actions run `52709288911` (commit `73fc669`): all six jobs green (Python
  3.11/3.12 × Ubuntu/Windows, Web UI, Docker build with Trivy + Compose smoke test +
  Chromium/Firefox e2e); Dependency review skipped on push. First run including the
  per-service multi-window allocation breakdown, migration v2 and `allocation_unattributed`.
* Multi-window allocation breakdown pass, 2026-12-30: local **251 Python tests passed**,
  95.72 % coverage, ruff check/format (`41 files already formatted`) and mypy clean. New
  tests cover per-service/per-window sums and conservation, mixed policies after a partial
  rerun (separate rows and totals, filtered queries, full rerun replacement), overlapping
  and unallocated observations, window/service/policy filters and empty windows, v1 → v2
  migration and backfill, stale unattributed slice cleanup on rerun, API route/filters and
  422s, and CLI `allocations` output/filters/exit codes. The web UI was not changed.
* Allocation-policy pass, 2026-12-30: local **241 Python tests passed**, 95.61 % coverage,
  ruff check/format and mypy clean. Tests cover registry metadata, weighted split
  arithmetic with the CPU-time attribute and the duration proxy, invalid attribute
  fallback (`0`, negatives, strings, booleans, `NaN`, `Inf`, `None`), equal-duration
  equivalence with equal share, conservation and determinism for both policies,
  cross-policy storage replacement without double counting, legacy payload loading,
  CLI `--policy` and unknown-policy exit 2, and API policy listing/filter/run. The demo's
  default-policy allocations (806 records) were replaced by a `cpu-time-weighted/v1` run
  with the same allocated total. The web UI was not changed and has no policy selector yet.
* GitHub Actions run `52699985657` (commit `a899a4a`, including `7143614`): all six jobs
  green (Python 3.11/3.12 × Ubuntu/Windows, Web UI, Docker build with Trivy + Compose smoke
  test + Chromium/Firefox e2e); Dependency review skipped on push.
* GitHub Actions run `52703365680` (commit `7c5bbb8`): all six jobs green on the first run
  including the allocation policy registry and `cpu-time-weighted/v1` (Python
  3.11/3.12 × Ubuntu/Windows, Web UI, Docker build with Trivy + Compose smoke test +
  Chromium/Firefox e2e); Dependency review skipped on push.
* Real-tool validation, 2026-12-29/30: CodeCarbon 3.3.3 `emissions.csv` from a real tracked
  run imported as `estimated` (37.352441 J; timestamp fixed with `--utc-offset +05:30`);
  PowerJoular 2.0.0 official Windows build: system CSV imported 5 measured intervals, and the
  `-1.0000` process-file sentinel rows observed when the monitored process exited are now
  skipped; Kepler fetcher ran against a real Prometheus 3.17.0 (`/api/v1/query_range`, 1 s
  step): 2 series / 12 samples / 10 measured delta observations at 12.39–12.60 J per second
  against a 12.5 J/s test exporter, `zone="core"` excluded. Scaphandre 1.0.2 and the Kepler
  exporter could not run on this host (WSL2 kernel lacks powercap/RAPL and BTF) and were not
  validated live. Local: **229 Python tests passed**, 95.51 % coverage; ruff check/format and
  mypy clean.
* Browser e2e (`npm run test:e2e`), local 2026-12-29: passed with
  `TRACECARBON_BROWSERS=chromium,firefox` against a seeded server on port 8422 using
  Playwright Chromium 161.0.8219.4 and Firefox 162.0.1 (44 screenshots), and in the default
  local-Edge mode (exit 0, 22 unprefixed screenshots). Lint, typecheck and Vitest (14) also
  passed.
* GitHub Actions run `52498285690` (commit `a8fd08e`): all six jobs green. First run with
  browser e2e against the live Compose stack on `ubuntu-latest` in Playwright Chromium and
  Firefox: smoke `health=ok spans=20 observations=30 allocations=20 sci_reports=1`,
  `smoke ok: traces=4 sci=62.5 gCO2e`, e2e *"routes rendered, interactions worked, no
  console errors, no serious/critical axe violations."* for both browsers, and the 44
  screenshots uploaded as the `e2e-screenshots` artifact (18,139,483 bytes).
* GitHub Actions run `52493864739` (commit `af93eee`): all six jobs green, documentation-only
  follow-up recording the Kepler fetcher run.
* GitHub Actions run `52498868427` (commit `97742bb`): all six jobs green, documentation-only
  follow-up recording the browser e2e pass and CI run `52498285690`.
* Local: **220 Python tests passed**, 95.39 % coverage (62 new fetcher tests, using an
  in-process HTTP stub only — no real Prometheus or internet call); ruff check/format clean
  (`40 files already formatted`) and `mypy` clean (`23 source files`); wheel
  `tracecarbon-0.1.0-py3-none-any.whl` 94,414 bytes. The fetcher was exercised against the
  stub for success, NaN/Inf, escaped labels, HTTP errors, query errors, invalid JSON,
  non-matrix results, oversized bodies, timeouts, dropped connections, refused redirects,
  provenance, idempotent re-fetch, CLI and API error codes.
* GitHub Actions run `52482514976` (commit `21852a4`): all six jobs green — Web UI,
  Docker build with Trivy scan and Compose smoke test, and Python 3.11/3.12 on Ubuntu and
  Windows (Dependency review skipped on push, as expected). First run including the Kepler
  HTTP snapshot fetcher and its 220-test suite.
* Local (Scaphandre pass): **158 Python tests passed**, 95 % coverage; ruff check/format
  and mypy clean; Vitest 14 passed; web lint/build/audit clean; feeder run on a fresh
  database stored 30 observations (12 from Scaphandre) with no documented secret value in
  the stored rows.
* GitHub Actions run `52474826502` (commit `83ebc89`): all six jobs green, including the
  Compose smoke test on `ubuntu-latest` with the Scaphandre fixture (feeder exit 0; imported
  CodeCarbon 1, PowerJoular 10, Kepler 2, Scaphandre 12, generic 3; allocation run
  `alr_b1ef8fdcaab94eeb` with 20 spans, 50.205 J allocated, 12,499.795 J unattributed,
  conservation 0.0040; SCI report `sci_6646eb4f286d4bec` complete at 62.5 gCO2e; health
  `spans=20 observations=30 allocations=20 sci_reports=1`).
* GitHub Actions run `52471234247` (commit `b8d7887`): all six jobs green, including the
  Compose smoke test on `ubuntu-latest` (feeder exit 0; allocation run
  `alr_f362931ddfce4d09` with 6/18 observations, 20 spans, 50.250 J allocated, 11,009.750 J
  unattributed, conservation 0.0045; SCI report `sci_0d781e1d2eff486c` complete at
  62.5 gCO2e; health `spans=20 observations=18 allocations=20 sci_reports=1`). First smoke
  run `52470483565` (commit `4775d77`) also passed.
* Browser e2e passed against a fresh, unseeded database populated only by the feeder
  (local processes, 22 screenshots, no console errors, no serious/critical axe
  violations).

## [0.1.0] - 2026-12-29

First public alpha release.

### Added

* Research and standards groundwork: GSF SCI Specification v1.1.0, ISO/IEC 21031:2024
  reference, GSF SCI for OpenTelemetry Pre-Draft status, and capability/licence checks for
  CodeCarbon, Kepler, PowerJoular, Scaphandre and Green Metrics Tool (see `docs/`).
* Deterministic core: units, versioned schemas, evidence-class derivation, OTLP protobuf
  and JSON decoding with redaction policy, identity-based span-to-measurement correlation,
  the `concurrent-equal-share/v1` allocation policy with conservation accounting, and the
  SCI calculation engine with SHA-256 report hashing and Markdown export.
* SQLite storage with numbered migrations (schema v1) and idempotent import of spans and
  observations.
* Measurement adapters: CodeCarbon `emissions.csv`, PowerJoular CSV (format only),
  Kepler Prometheus text snapshots, generic JSON, and a synthetic.fixture generator.
  Planned entries for Scaphandre, Green Metrics Tool and Spanergy are listed honestly
  with status `planned`.
* FastAPI service under `/api/v1/*`, an OTLP/HTTP trace receiver at `POST /v1/traces`,
  OpenAPI documentation at `/docs`, multipart file import, SCI calculation and export.
* CLI: `serve`, `import`, `correlate`, `allocate`, `sci calculate`, `adapters`,
  `demo seed`, `status`.
* Deterministic synthetic demo dataset, clearly labelled synthetic in every surface.
* Web UI (`apps/web`, React + TypeScript + Vite) with seven routes: Overview, Services,
  Traces, Trace detail, Measurements, SCI workspace and Integrations.
* Instrumented demo service (`apps/demo-service`, FastAPI + OpenTelemetry SDK), OpenTelemetry
  Collector example, Dockerfile and Docker Compose stack, example fixtures and GitHub
  Actions CI/release workflows.
* Security hardening tests for the Content-Security-Policy header (API/UI on, `/docs`
  exempt) and the `TRACECARBON_MAX_IMPORT_BYTES` import cap in both API and CLI.
* Test suite covering units, schemas, OTLP, correlation, allocation, SCI, adapters,
  storage, demo, API, CLI and browser UI/accessibility checks.
* Configurable redaction: `TRACECARBON_REDACT_PATTERNS` adds literal (never regex)
  case-insensitive key substrings to drop, and `TRACECARBON_EXTRA_SPAN_ATTRIBUTES` extends
  the span attribute allow-list. Both are also arguments to `create_app(...)`.
* Measurement detail now includes two read-only projections: `coverage` (merged half-open
  windows of the same source, type and exact target; internal gaps only, capped at 20 with
  totals) and `correlation` (traces currently correlating with the observation, ambiguous
  candidates counted, up to 20 traces). The Measurements UI renders a gap notice and
  clickable correlated-trace links.
* `GET /api/v1/allocations/{allocation_id}` returns one stored allocation record.
* Adapter `sample_command`s for CodeCarbon, Kepler, PowerJoular and generic JSON now import
  cleanly with each adapter's own id; a regression test runs every available one.
* Research addendum covering cloud carbon interfaces (AWS, Azure, GCP), prior art
  (Perf Sentinel), upstream activity, licence rationale and an explicit proceed decision.
* Security documentation for data retention/deletion, redaction configuration and
  least-privilege permissions for measurement agents.
* Integration / measurement-source issue template; CI format gate (`ruff format --check`)
  and a Trivy container image scan for fixable HIGH/CRITICAL vulnerabilities.
* OTLP/HTTP receiver accepts `Content-Encoding: gzip` (the OpenTelemetry Collector's
  default export encoding) with bounded decompression. New `TRACECARBON_MAX_OTLP_BYTES`
  setting (default 25 MiB) caps both the raw and decoded request body; unsupported
  encodings return 400, oversized bodies 413, corrupt gzip 400.
* Correlation docs and tests spell out that observations sharing the strongest matching
  basis but declaring different targets are `ambiguous` even when their time windows do
  not overlap.

### Changed

* Compose demo uses its own container ID (`ctr-checkout-demo`) for `demo-service` and the
  feeder's live observation target, so live spans no longer conflict with the bundled
  `storefront` fixture on `ctr-storefront-01`.
* `deploy/otel/collector.yaml` uses the `otlp_http` exporter with exporter-level batching
  (`sending_queue.batch`) instead of the deprecated `otlphttp` alias and `batch` processor.
* `Database.allocation_runs` orders by `created_at DESC, rowid DESC`, so two runs that share
  a clock tick are still listed newest-inserted first (a regression test forces equal
  timestamps). This was found by the first GitHub Actions run on a Windows runner.
* Dependency floors raised to the current releases (pydantic 2.14.4, protobuf 7.37.1,
  OpenTelemetry 1.46.2, FastAPI 0.168.5, uvicorn 0.58.0, pytest 9.2.0, pytest-cov 7.1.0,
  httpx 0.29.0, ruff 0.17.8, mypy 2.5.0).
* GitHub Actions bumped to Node-24 majors: `actions/checkout@v7`,
  `actions/setup-python@v7`, `actions/setup-node@v7`, `actions/upload-artifact@v7`,
  `actions/download-artifact@v8`, `actions/dependency-review-action@v5`,
  `softprops/action-gh-release@v3`; the Docker web build stage uses `node:26-alpine`
  (runtime stays `python:3.12-slim`).
* CI upgrades `pip` and `setuptools` before installing and auditing; the previous runner
  image's bundled setuptools 79.0.1 was flagged by `pip-audit`.
* Dependabot ignores TypeScript majors (blocked by `typescript-eslint`'s peer range) and
  Python base-image majors (reviewed manually; `python:3.15-slim` shipped a vulnerable
  setuptools).

### Verified

* Docker image build (`docker build -t tracecarbon:ci .`), Trivy image scan (0 fixable
  CRITICAL/HIGH findings), full `docker compose up` with the real collector forwarding
  gzip OTLP (4 traces / 20 spans / 20 allocations), Python suite (150 tests, 95.05 %
  coverage), ruff, mypy, pip-audit, Vitest and the seeded-database UI e2e run.
* GitHub Actions on <https://github.com/gaurav09x/TraceCarbon>: CI green on `main`
  (runs `52467634059` and `52469021495`) and on pull requests #9, #10, #11 and #12 (all
  7 jobs including Dependency review), after fixing the two defects exposed by the first
  run (run `52466927646`). The release workflow (run `52469348969`) built the wheel, sdist
  and web bundle from tag `v0.1.0`, and the release was published as a pre-release.
