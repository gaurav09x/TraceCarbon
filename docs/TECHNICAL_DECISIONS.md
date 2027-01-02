# Technical Decisions (ADR log)

Decisions are recorded at the time they were made. Status values: **Accepted**,
**Superseded**, **Provisional**.

---

## ADR-001 — Position as an interoperability and provenance layer, not a new collector or estimator

* **Status:** Accepted (2026-12-27)
* **Context:** CodeCarbon, Kepler, PowerJoular, Scaphandre and Green Metrics Tool already
  measure or estimate host, container or scenario energy. OpenTelemetry already carries
  distributed traces. Building another hardware agent or another estimator would duplicate
  mature tools and add a new unverifiable method.
* **Decision:** TraceCarbon ingests telemetry (OTLP/HTTP) and measurement snapshots from
  existing tools, correlates them by resource identity and time, allocates with a versioned
  policy, and calculates SCI drafts from explicit inputs. Adapters import *formats*, never
  upstream code.
* **Consequences:** Value depends on adapter coverage and on spans carrying identity
  attributes. Coverage is honest about what is available versus `planned`.

## ADR-002 — Python 3.11+ core with FastAPI and SQLite

* **Status:** Accepted
* **Context:** The team wanted one language for CLI, API, adapters and tests, low
  operational overhead, and a local-first default.
* **Decision:** A `tracecarbon` Python package with Pydantic v2 schemas, FastAPI HTTP API,
  and a single SQLite file with numbered migrations and WAL mode.
* **Consequences:** No external database is required for evaluation or small deployments.
  SQLite concurrency is adequate for single-operator or small-team use; very large ingest
  volumes would need a future storage backend behind the `Database` interface.

## ADR-003 — Use official `opentelemetry-proto` for OTLP decoding

* **Status:** Accepted
* **Context:** OTLP protobuf and JSON must be accepted from real SDKs and Collectors;
  hand-rolled protobuf parsing is error-prone, especially for `AnyValue` and JSON field
  names.
* **Decision:** Depend on `opentelemetry-proto` (proto v1.12.0 checked) and
  `protobuf`. Normalise OTLP/HTTP JSON hex trace/span IDs to bytes before `json_format`
  parsing. Protobuf is the default response for protobuf requests; JSON for JSON requests.
* **Consequences:** A small binary dependency, but real protocol compatibility and
  reproducible tests using generated OTLP messages.

## ADR-004 — Five strictly separated data categories

* **Status:** Accepted
* **Context:** Emission numbers are easily conflated across raw measurements, normalized
  values, modelled estimates, allocations and derived intensity metrics.
* **Decision:** Separate `observations` (raw + normalized value, with evidence class),
  `spans`, `allocations` (always `evidence_class="allocated"`), and `sci_reports`
  (derived, never an observation). Correlation is computed on demand and not stored as
  evidence.
* **Consequences:** No API or UI surface can show an allocated share as measured. The
  schemas forbid an `evidence_class` that contradicts `method` and `direct_measurement`.

## ADR-005 — Evidence-class derivation is rule-based, not caller-chosen

* **Status:** Accepted
* **Decision:** `synthetic_fixture` ⇒ `synthetic`. Direct measurement with
  `measured_platform_telemetry` or `measured_hardware_counter` ⇒ `measured`. Everything
  else (including `modeled_estimate`) ⇒ `estimated`. A caller-supplied class that
  contradicts the rule is rejected.
* **Consequences:** CodeCarbon is always imported as `estimated`; Kepler/PowerJoular
  snapshots as `measured` with limitations; demo data always `synthetic`.

## ADR-006 — Strongest-identity correlation with conflict refusal

* **Status:** Accepted
* **Basis:** Span-to-resource matching by container ID/pod/host/service and time overlap.
* **Decision:** Rank bases `container_id (5) > pod_name (4) > host_id/host_name (3) >
  service_name (1)`. Only the strongest matching tier is considered. A conflict on the
  same tier refuses the match. Container/pod-scoped observations never match spans without
  container/pod identity. A host-scoped observation never falls back to service name.
  Overlapping windows from the same source and measurement type at the winning tier yield
  `ambiguous`, not an arbitrary pick.
* **Consequences:** Fewer matches than a permissive heuristic, but no silent
  misattribution. `unmatched` and `ambiguous` counts are exposed as first-class results.

## ADR-007 — Allocation policy `concurrent-equal-share/v1`

* **Status:** Accepted
* **Prior art:** Spanergy (arXiv:2607.24902, CCGrid 2026) describes equal-share
  allocation of power over concurrent, right-open span slices with a conservation ratio.
* **Decision:** Treat observation energy as uniform in time; sweep half-open intervals
  at every span boundary; divide each slice equally among eligible spans active in that
  slice; record slices without eligible spans as `unattributed`; never reassign.
  Stronger identity tiers take precedence; when a span could be served by both container
  and host observations, container wins. Overlapping windows for the same target are
  skipped. Quality is capped at `medium`. The run stores matched energy, allocated total,
  unattributed total and conservation ratio.
* **Consequences:** Conservation holds by construction (`allocated + unattributed =
  matched observation energy`). Equal share is a policy, not a physical claim, and is
  stated in every record's assumptions and limitations. Any behavioural change requires a
  new policy id.

## ADR-008 — SCI engine refuses incomplete inputs

* **Status:** Accepted
* **Context:** Most calculators accept missing `M` or `I` as zero. That produces a
  confident-looking number that is not the specified SCI.
* **Decision:** Require E, I and M. If any is missing, return `status="incomplete"`,
  `missing_inputs`, and `result=null`. Convert units explicitly (J/Wh/kWh, g/kg, intensity
  variants). Add evidence-class warnings (synthetic/estimated/allocated/non-measured) and
  explicit-zero warnings. Emit steps, a deterministic SHA-256 over canonical report
  content, assumptions, limitations and a non-certification disclaimer.
* **Consequences:** The engine is not an “emissions estimator”: it will refuse rather than
  guess. SCI evaluation is deliberately narrow and auditable.

## ADR-009 — Local-first security posture: allow-lists, localhost, no accounts

* **Status:** Accepted
* **Context:** Telemetry may contain personal or secret data; an alpha tool should not
  pretend to be a multi-tenant identity system.
* **Decision:** Default bind `127.0.0.1`, no auth, no unsolicited outbound network calls
  (the only outbound clients are the explicitly invoked Kepler fetcher in ADR-014 and
  Scaphandre fetcher in ADR-020), store only
  allow-listed span and resource attributes (sensitive key patterns always dropped, values
  truncated to 512 chars), cap import size at 25 MB in the API (`TRACECARBON_MAX_IMPORT_BYTES`
  documents the intent; the API constant is enforced in `api/app.py`), cap list pages at
  200, set hardening headers, keep CORS closed. Document plainly that exposure beyond
  localhost needs a proxy.
* **Consequences:** Safe default for a developer workstation; not a hosted multi-tenant
  service. `README`/`SECURITY.md` say so.

## ADR-010 — Synthetic demo with explicit, enforced labelling

* **Status:** Accepted
* **Decision:** `tracecarbon demo seed` writes deterministic spans with resource attribute
  `demo.data="synthetic"` and observations from the `synthetic.fixture` adapter
  (`evidence_class="synthetic"`). Seeding over existing spans without `--reset` is
  refused. The overview exposes `synthetic_data_present` and `synthetic_notice`; the web
  UI shows a persistent banner whenever any synthetic observation exists.
* **Consequences:** The product can be evaluated and screenshotted without hardware or
  network. Synthetic fixtures can never be mistaken for real measurements in the ledger.

## ADR-011 — React + TypeScript + Vite web UI served by FastAPI

* **Status:** Accepted
* **Context:** The UI needs to be a real application (filters, pagination, forms, charts)
  that ships locally without a separate Node server.
* **Decision:** Build `apps/web` with React 19, TypeScript and Vite, with no heavy UI
  component library. A small typed API client talks to `/api/v1/*`; the production bundle
  is written to `apps/web/dist` and mounted by `tracecarbon serve` when present. Styling is
  hand-written CSS with design tokens derived from the `ui-ux-pro-max` recommendation,
  reshaped into a calm “evidence ledger” identity.
* **Consequences:** A Node toolchain is needed only for development. The served app is a
  static bundle with no telemetry or external fonts required at runtime.

## ADR-012 — SCI for OpenTelemetry conventions are not adopted yet

* **Status:** Provisional (2026-12-27)
* **Context:** The GSF `sci-otel` project is Pre-Draft; only Topic 1 has a consensus
  candidate. Attribute names may change before ratification.
* **Decision:** Do not emit or depend on draft `sci.*` attributes. Use stable OTel
  semantic conventions for identity and a versioned internal schema. Revisit when the
  specification stabilises.
* **Consequences:** No false claim of SCI-for-OTel conformance. Adapters and the
  `ResourceIdentity` mapping isolate the change when stable conventions arrive.

## ADR-013 — Docker Compose for local stack, daemon not required for development

* **Status:** Accepted
* **Context:** Docker CLI was available during development, but the daemon was not
  running, so container builds could not be executed locally.
* **Decision:** Provide a `Dockerfile`, `docker-compose.yml`, OTel Collector example and
  CI jobs that run `docker build` and `docker compose config`. Document local validation
  honestly; do not claim a container run that did not occur.
* **Consequences:** CI is the first place the image is actually built, unless a developer
  has Docker running locally.

## ADR-014 — Keep adapters pure; fetch Prometheus snapshots in a separate bounded client

* **Status:** Accepted (2026-12-29)
* **Context:** Kepler and Scaphandre energy counters live behind Prometheus, so operators
  want a live query instead of hand-exported snapshots. Putting HTTP calls inside adapters
  would make parsing depend on the network, complicate tests and blur provenance.
* **Decision:** Adapters remain pure text parsers. A separate `fetch.py` uses the standard
  library (`urllib`) to send exactly one `GET /api/v1/query_range` with an explicit range and
  step for one metric and one zone, validates the Prometheus matrix response, and renders
  the timestamped Prometheus text snapshot the existing Kepler adapter already parses. The
  CLI (`tracecarbon fetch kepler`) and API (`POST /api/v1/fetch/kepler`) call it and import
  through `service.import_kepler_fetch`. The query URL, PromQL, range and step are added to
  `ImportOptions.raw_extra` and stored deterministically in `raw_reference.extra` so a
  repeated fetch is idempotent. Redirects, URL credentials, non-HTTP(S) schemes, invalid
  steps, oversized responses and long timeouts are refused.
* **Consequences:** Fetching reuses the tested parser and its evidence-class rules
  (`measured`, `measured_hardware_counter`), and no test needs a real network. The fetch
  route expands the local-first threat model: it is unauthenticated like the rest of the
  API and can reach operator-supplied HTTP hosts, so private-address blocking is not applied
  (a local Prometheus is the normal case) and shared deployments must restrict the route at
  a proxy. See [SECURITY.md](SECURITY.md) and [MEASUREMENT_AND_ATTRIBUTION.md](MEASUREMENT_AND_ATTRIBUTION.md).

## ADR-015 - Pluggable allocation policies with versioned ids and a single current share per observation

* **Status:** Accepted (2026-12-30)
* **Context:** `concurrent-equal-share/v1` (ADR-007) is a defensible default but ignores
  that concurrent spans may consume different amounts of CPU. Operators asked for an
  alternative weighting without changing the meaning or reproducibility of the default.
  Storing shares from several policies at once would also let summaries sum overlapping
  policies and double count energy.
* **Decision:** Introduce a registry of frozen `AllocationPolicy` entries keyed by a
  versioned id (`concurrent-equal-share/v1` remains the default and keeps its id, basis,
  assumptions and behaviour; `cpu-time-weighted/v1` is added). Policies share the sweep
  and differ only in the per-slice weights (`w_i / sum w_active`). For
  `cpu-time-weighted/v1` the weight is the positive finite `tracecarbon.cpu_time_ms` span
  attribute in milliseconds when present, otherwise the span's wall-clock duration in
  milliseconds as a documented CPU-time proxy; weights are relative within one slice and
  are not energy. The effective `policy_parameters` and per-span `span_weight` /
  `span_weight_source` are recorded on the run and every record. Unknown policy ids are
  refused (API `422`, CLI exit `2`). `replace_allocations` deletes current shares for
  every touched observation regardless of policy, so only the latest policy's shares
  remain to be summed; runs stay append-only. Existing stored records without
  `policy_parameters` validate with an empty mapping. Registry is exposed via
  `GET /api/v1/allocation-policies`; `--policy` is available on `tracecarbon allocate`.
* **Consequences:** Conservation, determinism and unattributed accounting are unchanged
  for both policies. CPU-time weighting is explicitly a model, not a measurement, and is
  labelled as such in assumptions and limitations. Adding a policy is a code change that
  registers a new versioned id; behavioural changes to an existing id require a new id.

## ADR-016: Per-service allocation summaries are current-state, policy-aware and window-aware

* **Status:** Accepted (v0.2).
* **Context:** The existing `allocation_summary` aggregates `allocations` rows and samples
  one record's policy, so it can mislead after partial policy reruns; it also cannot show
  per-window conservation or unattributed energy, which existed only inside historical
  `allocation_runs` payloads. A multi-window service summary must never sum shares from
  different policies or overlapping observation windows, and must keep unattributed energy
  distinct from service allocations.
* **Decision:** Add migration v2 with a current-state `allocation_unattributed` table
  (observation id primary key, run id, policy, policy version, service label, window,
  joules, payload), maintained transactionally by `Database.replace_allocations` (delete
  for touched observations, then insert the run's slices) and backfilled from stored run
  payloads on upgrade. Add read-only `service.allocation_by_service`, exposed as
  `GET /api/v1/allocations/by-service` and `tracecarbon allocations`. Group current shares
  by `(service, policy)` and observation window; report per-policy totals only; read
  unattributed energy from the current-state table rather than history; list allocatable
  observations with neither current shares nor a current slice under
  `unallocated_observations`. Filters: `service`, `policy`, and `start`/`end` selecting
  overlapping observation windows while reporting each window's full bounds. The Services
  page renders this endpoint directly (per-policy totals never combined, mixed-policy
  notice, full window bounds, unattributed and unallocated tables).
* **Consequences:** Summaries reflect the current stored state and cannot double count
  across policies or observation windows. Unattributed energy stays at the observation
  level with the target's service label only as a grouping hint. Historical policy results
  remain available through append-only runs. The endpoint is read-only and computes no
  carbon or SCI. Migration v2 is additive and safe
  for existing databases (`schema_version` 1 → 2).

## ADR-017: Optional shared bearer token, disabled by default

* **Status:** Accepted (v0.2).
* **Context:** The local-first default (bind `127.0.0.1`, no authentication) is right for a
  single trusted operator, but deployments that share the API or run it behind a proxy
  need a built-in gate, especially for the OTLP receiver, imports, allocation runs and the
  operator-only Kepler fetch route. Introducing user accounts, OAuth/OIDC, sessions or a
  reverse proxy inside the package would add substantial surface for an alpha tool and
  duplicate what real deployments already run.
* **Decision:** Add an opt-in shared bearer token configured by `TRACECARBON_API_TOKEN` or
  `create_app(api_token=...)`. Unset/empty keeps the current unauthenticated behaviour. A
  configured token must be one printable-ASCII string without whitespace and at least 16
  characters; malformed values fail startup instead of running half-configured. The
  outermost HTTP middleware requires `Authorization: Bearer <token>` for every path under
  `/api`/`/api/*` and `/v1`/`/v1/*` (including `/api/v1/health`, imports, allocation runs,
  fetch and OTLP), before routing or reading the body, comparing with
  `hmac.compare_digest`. Failures return the same `401` detail with
  `WWW-Authenticate: Bearer realm="TraceCarbon"` and normal security headers.
  `/docs`, `/redoc`, `/openapi.json` and static UI files stay public (no telemetry); the
  OpenAPI document advertises `BearerAuth` when enabled. The Compose Collector, feeder and
  health checks forward the variable. Tokens are read only at startup and never logged.
* **Consequences:** A shared deployment can be gated without changing the local default or
  storing accounts. The model has no per-user identity, roles/scopes, expiry, revocation,
  rate limiting or audit trail, and one token grants full read/write/fetch access. The
  bundled React UI asks for the token in its sidebar, keeps it in memory mirrored to
  `sessionStorage` for that tab only, sends it as a bearer header on its API calls, and
  shows an authentication prompt on `401`; it is still a single shared secret readable by
  any script in that page, so TLS and any per-user access remain the reverse proxy's job.
  Config changes require a restart, which is also the rotation mechanism.

## ADR-018: Deterministic current-state CSV exports and age-based retention are separate operator surfaces

* **Status:** Accepted (v0.2).
* **Context:** Operators need data out of the ledger for spreadsheets/audit and a supported
  way to age data out for privacy and disk limits, without turning exports into a flattened
  "measurements" table or exposing a destructive delete route on an API that is
  unauthenticated by default.
* **Decision:** Add `tracecarbon.export` with fixed column tuples (`OBSERVATION_COLUMNS`,
  `ALLOCATION_COLUMNS`, `UNATTRIBUTED_COLUMNS`) and three separate CSV kinds exposed as
  `tracecarbon export {observations,allocations,unattributed}` and
  `GET /api/v1/export/{kind}`. Exports are read-only, current-state, deterministically
  ordered, UTF-8 without BOM, LF-terminated, minimally quoted, with `repr` floats, compact
  sorted JSON cells and UTC ISO datetimes. Window filters select overlapping observations
  but report each observation's full stored window; unattributed energy is exported only as
  its own observation-level table, never folded into a service total. Add
  `tracecarbon.retention` (`parse_duration`, `cutoff_from_now`, `DURATION_HELP`) and
  `Database.prune(cutoff, dry_run, vacuum)` exposed only as `tracecarbon prune --older-than
  DURATION [--now] [--dry-run] [--vacuum]`. Prune deletes rows strictly older than the
  cutoff in one transaction in child-before-parent order: allocations and unattributed
  slices whose observation is old or missing, observations, spans, allocation runs and SCI
  reports; dry-run counts use the identical predicates; `VACUUM` runs only after commit.
* **Consequences:** Exports are stable to diff and never merge raw observations, derived
  shares, unattributed energy or SCI results into one unlabelled table; they reflect only
  the current shares, so historical runs are not exported per policy. Prune is explicit,
  irreversible, CLI-only, and does not guarantee physical erasure without `--vacuum`, file
  hygiene and backup handling; there is no automatic schedule or per-trace delete API.
  Schema is unchanged by both features.

## ADR-019: Bundled UI token is a per-tab browser credential with in-page visibility

* **Status:** Accepted (v0.2).
* **Context:** With optional API auth, the served React UI needs a way to authenticate
  without a reverse proxy, while the token must not leak into URLs, logs, rendered text or
  error messages.
* **Decision:** `apps/web/src/auth.ts` holds the token in module memory mirrored to
  `sessionStorage` (`tracecarbon.api_token`), subscribes with `useSyncExternalStore`, and
  exposes `getAuthToken`/`setAuthToken`/`useAuthToken`. `api.ts` attaches
  `Authorization: Bearer <token>` only when a token is set and maps any `401` to a single
  user-facing authentication-required message. `useApi` keys its settled result on
  `(path, token)` so saving or forgetting a token aborts stale requests and refetches.
  `TokenControl` in the sidebar validates the 16-character minimum client-side and offers
  Save/Forget; the stored token is never rendered (the password input is cleared on save).
* **Consequences:** Reloads keep working for the tab and closing the tab clears the token;
  `localStorage` is avoided so the credential does not persist across browser sessions.
  Because the token is in the page's memory, same-page scripts could read it, so CSP still
  matters and this does not replace TLS or per-user identity. Users who share a browser
  profile should use **Forget** when done.

## ADR-020: Scaphandre live fetch queries one explicit metric and leaves evidence to the adapter

* **Status:** Accepted (v0.2).
* **Context:** Scaphandre v1.0.3 exposes host energy (counter), host power (gauge) and
  per-process power (gauge) on one `/metrics` endpoint, with overlapping meanings and
  different evidence strength: host energy and host power are platform measurements while
  per-process power is Scaphandre's modelled CPU-share estimate. A live fetch that pulled
  every metric or auto-selected one could silently mix those classes, double-count host
  and process energy, or store a different metric than the operator asked for. The Kepler
  fetcher (ADR-014) already established the bounded one-query pattern and snapshot
  rendering that the pure adapters consume.
* **Decision:** Add `fetch_scaphandre_snapshot` beside the Kepler fetcher using the same
  shared validation and bounded HTTP client. Each invocation issues exactly **one**
  `GET <base>/api/v1/query_range` for exactly one metric selected by the operator, with no
  label selector and no `zone` argument; only `scaph_host_power_microwatts` (default),
  `scaph_host_energy_microjoules` and `scaph_process_power_consumption_microwatts` are
  accepted. `SCAPHANDRE_METRIC_TYPES` maps them to Prometheus `gauge`/`counter` and
  `render_prometheus_snapshot` stamps the matching `# TYPE`; any other name (including
  `all`, `*` or Kepler metrics) raises `FetchRequestError` before any network I/O.
  `ScaphandreFetchResult.provenance()` records the same five query fields as Kepler, and
  `service.import_scaphandre_fetch` pins `metric`, merges the provenance into the adapter's
  `raw_extra`, and then calls the unchanged pure `scaphandre-prometheus` adapter; the
  adapter merges `raw_extra` into each observation's `raw_reference.extra` and remains the
  sole owner of evidence classification and identity resolution. CLI `fetch scaphandre`
  takes identity flags (no `--zone`); API `POST /api/v1/fetch/scaphandre` takes the same
  fields in snake_case (`process_pid`) and returns `{"fetch", "import"}`, mapping request or
  adapter refusal to `422` and upstream failure to `502`.
* **Consequences:** Operators cannot fetch multiple Scaphandre metrics in one call or sum
  overlapping host/process series implicitly; they choose the metric explicitly and any
  aggregation stays a separate, labelled operation. Host series still need an explicit host
  identity option (or another identity), and Prometheus must already store scrape
  timestamps because raw Scaphandre `/metrics` has none. A range that yields fewer than two
  samples per series fetches successfully but fails import without storing rows. The route
  shares the Kepler fetcher's SSRF boundary and optional bearer-token gate. It was exercised
  against a real Prometheus 3.17.0 server scraping a synthetic test series on 2026-12-31,
  not against a live Scaphandre exporter (this environment lacks RAPL/powercap).

## ADR-021: Archive per-run allocation shares and export one run at a time

* **Status:** Accepted (v0.2).
* **Context:** `allocation_runs` kept each run's window, totals and unattributed slices,
  but the per-span shares lived only in `allocations`, which is replaced whenever a run
  touches an observation. After a rerun (or a switch to another policy), the earlier run
  could no longer be inspected at share level or exported, even though its run summary
  remained in the history. The CSV exports and `GET /api/v1/allocations/runs` were
  therefore current-state or summary-only, and the README/status docs listed historical
  per-run allocation exports as a known limitation.
* **Decision:** Add SQLite migration v3 with an append-only `allocation_history` table
  mirroring the `allocations` columns (`allocation_id` primary key, indexes on run,
  observation, trace, span and service) and backfill it from the rows current at upgrade
  time. `Database.replace_allocations` writes every new `AllocationRecord` to both tables
  in one transaction (`INSERT OR IGNORE` into the archive, so retrying the same record ids
  is idempotent; `allocate()` mints fresh ids per run). Add `Database.get_allocation_run`
  and `Database.query_allocation_history`, `service.allocation_run_detail` (with
  `AllocationRunNotFound`), `GET /api/v1/allocations/runs/{run_id}` (paginated, declared
  before `/api/v1/allocations/{allocation_id}`), and an optional `run_id`/`--run-id` on
  the `allocations` and `unattributed` CSV exports. Per-run unattributed slices come from
  the run payload's `unattributed` list because `allocation_unattributed` holds only the
  current state; they are joined to surviving observations like current exports. Unknown
  run ids are `404` in the API and exit `2` in the CLI. Retention deletes
  `allocation_history` rows when their observation or their run is old or missing. CSV
  column sets, serialization rules and default current-state exports are unchanged.
* **Consequences:** Each run's shares stay inspectable and exportable without ever summing
  across runs, policies or observation windows; consumers must still name the run and
  treat shares as policy results, not measurements. The migration cannot recover
  per-span shares that earlier runs had already replaced before upgrade: those runs keep
  their payloads and unattributed slices and yield a header-only allocations export and an
  empty `allocations` list in run detail. History grows with every run until `prune`
  removes runs/observations past the cutoff. There is no web UI for run history in this
  increment; the existing APIs are the interface.

## ADR-022: Export one summary per allocation run

* **Status** Accepted (implemented in PR #19, 2027-01-01).
* **Context** Run detail answers questions about one policy decision. Comparing
  reruns from the current shares can lose earlier decisions, and the recent runs
  list has a row limit.
* **Decision** Give `allocation-runs` its own [fixed column order](API.md#allocation-runs-over-time).
  Read the retained `allocation_runs` payloads in ascending `(created_at, run_id)`
  order. Filter on overlap with the run window, policy id and optional run id.
  Keep original totals, policy parameters, engine version and warnings. Count
  archived shares by run and list their surviving observations' evidence classes.
  Neither the current shares nor the order of inserts determine the result.
* **Consequences** Repeated runs stay separate even when they cover identical
  windows. An old run that allocated spans but lost its share history still has
  a row marked `missing`. A nonzero archive count shows that some shares survive.
  It cannot establish completeness. Existing CSV layouts and retention stay unchanged.

## ADR-023: Optional fetch target policy and structured access logs (security boundary)

* **Status:** Accepted (implemented 2027-01-02, unreleased).
* **Context:** The local-first defaults are deliberate: a Prometheus on `127.0.0.1`
  is the normal fetch target and the API binds loopback with no token. For shared or
  proxied deployments, though, the explicit fetch routes could be pointed at internal
  addresses (SSRF), and there was no request correlation id or opt-in access line for an
  operator or reverse proxy to use. Raising the defaults was rejected because it would
  break the local workflow, and adding an auth/audit platform was rejected as out of
  scope for an evidence ledger.
* **Decision:** Keep the permissive local-first defaults and document them as the
  supported default. Add two opt-in controls read from the environment:
  `TRACECARBON_FETCH_ALLOWED_HOSTS` (exact comma-separated hostnames; case and trailing
  dot normalised; no wildcards/CIDR/ports) and `TRACECARBON_FETCH_BLOCK_PRIVATE`
  (`1`/`true`/`yes`). With the private block on, the hostname is resolved once before
  any request; every returned address must be globally routable unicast (IPv4-mapped,
  6to4 and Teredo forms rejected or unwrapped), and the request then connects to the
  validated IP through pinned HTTP/HTTPS connection classes with proxy environment
  variables ignored. Checks run before query construction and before any socket is
  opened; failures are `FetchRequestError` (API `422`, CLI exit `2`). The policy is
  injected into `create_app(fetch_policy=...)`, stored on `app.state`, and read from the
  environment by the CLI and direct fetcher functions. Separately, every HTTP response
  carries `X-Request-ID` (safe inbound value matching `[A-Za-z0-9._-]{1,64}` or a random
  32-hex id) and `TRACECARBON_ACCESS_LOG=text|json` (default `off`) emits one line per
  request to the `tracecarbon.access` logger with method, path (never query string),
  status, duration, client host and request id. `tracecarbon serve` attaches a stderr
  handler and turns off uvicorn's plain access line; invalid access-log values fail
  startup like a malformed token.
* **Consequences:** Default behaviour is unchanged; operators who expose the API must
  still set the token/TLS or the new controls. The block treats any private answer for
  a hostname as fatal (no partial resolution), and pinned connections bypass
  `HTTP_PROXY`/`HTTPS_PROXY`, which an operator relying on an egress proxy must know.
  Access logs record client host and path but never headers, bodies, tokens or query
  strings; there is no rotation or retention built in, and embedders using `create_app`
  directly must configure logging themselves. The allowlist matches hostnames only, not
  ports, so it does not restrict which port is contacted on an allowed host.
