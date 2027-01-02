# Security and Privacy Notes

See [SECURITY.md](../SECURITY.md) for the policy, supported versions, known limitations
and how to report a vulnerability privately. This document records the implementation
details behind those statements and the reasoning for the alpha threat model.

## Threat model

| Asset | Risk | Mitigation in the v0.2 line |
|---|---|---|
| Span attributes may contain secrets or personal data | Stored in SQLite and rendered in UI | Allow-list by key for span and resource attributes; sensitive-key patterns always dropped; strings truncated to 512 chars; UI renders as text only |
| API reachable from other machines | No authentication by default | Default bind `127.0.0.1`; optional shared bearer token (`TRACECARBON_API_TOKEN`) on `/api/*` and `/v1/*` with constant-time comparison; documented need for TLS and authenticating reverse proxy if exposed |
| Malicious import file / OTLP body | Parser crash, memory exhaustion | Pure parsers with explicit validation; 25 MB import cap; FastAPI/Pydantic request validation; malformed OTLP → HTTP 400 |
| SQL injection | Dynamic queries | All values bound as parameters; dynamic SQL fragments are fixed strings; column allow-lists only |
| Cross-site scripting | Telemetry rendered in browser | React escapes text; no `dangerouslySetInnerHTML`; strict CSP on API and bundled-UI responses; `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY` |
| Supply chain | Vulnerable Python/npm packages | Pinned ranges, lockfile for web, `pip-audit` and `npm audit` in CI, Dependabot, dependency review action |
| Data exfiltration | Tool phones home | The package's only outbound clients are the opt-in Kepler and Scaphandre fetchers (`fetch.py`; CLI `fetch kepler` / `fetch scaphandre`; `POST /api/v1/fetch/kepler` / `POST /api/v1/fetch/scaphandre`), each of which sends exactly one GET for one metric to the operator-supplied Prometheus URL when invoked. Nothing runs on a timer, on startup or during other routes. The UI loads no external fonts, scripts or analytics |
| Server-side request forgery (SSRF) | Calling a fetch route with an attacker-chosen URL | Fetch is an explicit route, not triggered by imported data or by spans; enable `TRACECARBON_API_TOKEN` and/or restrict `POST /api/v1/fetch/kepler` and `POST /api/v1/fetch/scaphandre` at the proxy/network layer for shared deployments, and keep the default `127.0.0.1` bind. Only `http`/`https` URLs without credentials, query strings or fragments are accepted; redirects are refused; timeout (default 10 s, max 60 s) and response size (`TRACECARBON_MAX_IMPORT_BYTES`, default 25 MiB) are bounded. Optional `TRACECARBON_FETCH_ALLOWED_HOSTS` and `TRACECARBON_FETCH_BLOCK_PRIVATE=true` restrict targets and pin the validated address. Private/loopback addresses are allowed by default because a local Prometheus is the normal target; set `TRACECARBON_FETCH_BLOCK_PRIVATE=true` when the fetch routes could be reached by untrusted callers |

## Optional API authentication

Authentication is opt-in and configured when the app is created (environment is read at
startup, so changing it needs a restart):

| Setting | Effect |
|---|---|
| `TRACECARBON_API_TOKEN` | Shared bearer token. Unset or empty (`""`) keeps the default unauthenticated local mode. Must be one printable ASCII string with no whitespace and at least 16 characters. |
| `create_app(..., api_token=...)` | Explicit override for embedders/tests; `""` disables auth, a non-empty value replaces the environment. |

A malformed token (blank-only, whitespace or control characters, non-ASCII, or shorter
than 16 characters) is a startup error: `create_app` raises `ValueError` and
`tracecarbon serve` prints the reason and exits `2` before creating the database. The
token value itself is never printed, logged, stored or echoed in responses.

**Scope.** When a token is configured, every request whose path is `/api`, `/api/*`,
`/v1` or `/v1/*` requires `Authorization: Bearer <token>` — this includes
`/api/v1/health`, `/api/v1/fetch/kepler`, `/api/v1/fetch/scaphandre`, `/api/v1/import`, allocation/SCI writes and the
OTLP receiver `POST /v1/traces`. The check runs in the outermost HTTP middleware before
routing, dependency resolution or body reading; a rejected OTLP/import request cannot
store or parse anything. `/docs`, `/redoc`, `/openapi.json` and the static UI files under
`/` stay public because they contain no telemetry; the generated OpenAPI document
advertises the `BearerAuth` scheme and top-level security requirement when auth is on.

**Responses.** Missing, malformed, wrong-scheme or wrong credentials all return the same
`401` with `{"detail": "authentication required"}` and the header
`WWW-Authenticate: Bearer realm="TraceCarbon"`; the response also carries the normal
security headers and `Cache-Control: no-store`. There is no distinction between "no token"
and "wrong token". The credential is compared with `hmac.compare_digest` on UTF-8 bytes.

**Limits and operations.** This is a single shared secret, not a user system: no roles,
scopes, per-client tokens, expiry, revocation list, rate limiting or audit log. Anyone
holding it can read all data, write OTLP/imports, rewrite allocations and call the fetch
route. Generate random tokens with
`python -c "import secrets; print(secrets.token_urlsafe(32))"`, keep them out of source
control and logs, and send them only over TLS (terminate TLS at a reverse proxy — see [DEPLOYMENT.md](DEPLOYMENT.md);
TraceCarbon itself has none). To rotate, generate a new token, update all clients (feeder,
Collector, proxy, scripts, browser tabs) and restart the server; there is no overlap
window.

**Bundled UI token handling.** The served React UI has an **API token** control in the
sidebar (all routes). The entered token is held in module memory and mirrored to
`sessionStorage` under `tracecarbon.api_token` for that tab only, so a reload keeps
working and closing the tab clears it; **Forget** clears both. It is never rendered,
logged, put in a URL or included in error text. `apiGet`/`apiSend` attach
`Authorization: Bearer <token>` only when a token is stored, and a `401` shows
"Authentication required" instead of data. Saving or clearing the token makes mounted
data hooks refetch. Because the token lives in the same page process, any script running
in the page (or a malicious browser extension) could read it; the strict CSP limits
injected scripts, but the token is not isolated from the page. Do not put the token in a
URL or query string.

## Attribute redaction

Implemented in `tracecarbon.otlp.RedactionPolicy`.

**Span attributes.** Only keys in `DEFAULT_SPAN_ATTRIBUTE_ALLOWLIST` are stored by
default. The list covers HTTP method/route/status/URL scheme/path/host, RPC system/
service/method, DB system/operation/collection, messaging system/destination/operation,
code function/namespace, error and exception types, `peer.service`, plus TraceCarbon
demo hints (`tracecarbon.cpu_time_ms`, `tracecarbon.workload`). Set
`TRACECARBON_STORE_ALL_ATTRIBUTES=true` (or pass `store_all_attributes=True`) to keep
other non-sensitive keys.

**Resource attributes.** Only keys in `DEFAULT_RESOURCE_ATTRIBUTE_ALLOWLIST` are stored by
default: the mapped identity attributes (`service.*`, `host.*`, `container.*`, `k8s.*`,
`process.*`, `cloud.*`, `deployment.environment.name`), `telemetry.sdk.*`,
`telemetry.auto.version` and `demo.data` (demo marker).

**Always dropped.** Regardless of allow-list mode, keys matching sensitive patterns are
removed: password/passwd, secret, token, api_key, authorization, cookie, session id,
credit card, ssn, email, `set-cookie`, private key. Keys are lower-cased and checked for these
substrings. This is defence in depth, not a guarantee: configure SDK processors/Collector
redaction as well.

**Operator configuration** (`create_app` arguments or environment variables, read at startup):

| Setting | Effect |
|---|---|
| `TRACECARBON_STORE_ALL_ATTRIBUTES=true` | Store non-sensitive attributes beyond the allow-lists. Alias: `store_all_attributes=True`. Built-in and extra sensitive patterns still drop keys. Note: this stores all *resource* attributes too, not only span attributes. |
| `TRACECARBON_REDACT_PATTERNS=a,b` | Extra literal, case-insensitive key substrings to drop (escaped before matching; never interpreted as regex). Alias: `extra_sensitive_patterns=[...]`. |
| `TRACECARBON_EXTRA_SPAN_ATTRIBUTES=key1,key2` | Extra **span** attribute keys to keep beyond the default allow-list (lower-cased). Alias: `extra_span_attributes=[...]`. |

Changes require a restart of the API process. Existing rows are not retroactively
redacted by these settings; see "Data retention and deletion".

**Value hygiene.** Strings longer than 512 characters are cut and suffixed
`…[truncated]`. Nested maps/lists are cleaned recursively (depth-limited). Non-finite
numbers are not expected from protobuf and are rejected by JSON parsing.

**Trace/span ids.** OTLP/HTTP JSON commonly sends hex ids; protobuf JSON normally uses
base64. `normalise_json_ids` accepts 32-hex trace ids and 16-hex span/parent ids and
converts them to raw bytes before protobuf JSON parsing, so both encodings work.

## API hardening

* `X-Content-Type-Options: nosniff`, `Referrer-Policy: no-referrer`,
  `X-Frame-Options: DENY` on all responses.
* `Cache-Control: no-store` on `/api/*` and `/v1/*` responses.
* Strict CSP on every response except Swagger/ReDoc (`/docs`, `/redoc`, `/openapi.json`,
  which load assets from a CDN):
  `default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'`.
  Fonts are bundled as local asset files (no data: font inlining), inline styles are allowed
  for React `style` attributes, and inline scripts are not allowed.
* No CORS middleware is added: browser calls from another origin are blocked by default.
* Optional bearer-token authentication (`TRACECARBON_API_TOKEN`) guards `/api/*` and
  `/v1/*` before routing or body reads, returns `401` with constant-time comparison, and is
  described in "Optional API authentication" above.
* Every response carries an `X-Request-ID` header. A caller-supplied id is reused only when
  it matches `[A-Za-z0-9._-]{1,64}`; otherwise a random 32-hex id is generated. The id is
  available to handlers as `request.state.request_id` and appears in access logs.
  `TRACECARBON_ACCESS_LOG=text|json` (default `off`) logs one line per request to the
  `tracecarbon.access` logger at INFO with method, path (never the query string), status,
  duration in ms, client host and request id. Headers, bodies and tokens are never logged.
  `tracecarbon serve` is the only path that auto-configures a stderr handler; embedders
  configure logging themselves. Invalid values fail startup like a malformed token.
* Import size cap: `TRACECARBON_MAX_IMPORT_BYTES` (default 25 MiB) enforced by the API
  multipart handler and by the CLI before reading a file.
* OTLP body cap: `TRACECARBON_MAX_OTLP_BYTES` (default 25 MiB) bounds both the raw request
  and its gzip-decoded payload at `POST /v1/traces`; gzip is decompressed incrementally up
  to the cap (oversized or corrupt gzip returns 400), unsupported encodings return 400 and
  oversized bodies 413. The body is still read in memory after that bound; put a
  request-size limit on any proxy in front of TraceCarbon for public exposure.
* List endpoints cap `limit` at 200; search strings cap at 120 characters and escape LIKE
  metacharacters.
* Outbound fetch (`POST /api/v1/fetch/kepler` / `tracecarbon fetch kepler`, and
  `POST /api/v1/fetch/scaphandre` / `tracecarbon fetch scaphandre`): each invocation sends
  one `GET` to a validated `http`/`https` URL (no credentials in the URL, no query string
  or fragment on the base, no redirects followed), for one metric, with the HTTP timeout
  bounded to 60 s and the response body capped at `TRACECARBON_MAX_IMPORT_BYTES` (checked
  via `Content-Length` and while reading). The JSON is parsed in memory and validated as a
  Prometheus matrix before anything is stored. Error messages from upstream include at most
  a 300-character body snippet. The request URL, PromQL, range and step are stored as
  provenance on each imported observation (the URL is stored without credentials, which
  are refused). Unsupported Scaphandre metric names are rejected before any request is
  made.
* Fetch target restrictions (opt-in, read at startup by the API and at call time by the
  CLI/direct fetcher functions):
  * `TRACECARBON_FETCH_ALLOWED_HOSTS=prometheus.internal,127.0.0.1` accepts only URLs whose
    normalised hostname exactly equals one of the comma-separated entries (case and a
    trailing dot are ignored; no wildcards, CIDR ranges or port syntax).
  * `TRACECARBON_FETCH_BLOCK_PRIVATE=true` (also `1`/`yes`) resolves the hostname before
    any request and refuses it if any returned address is non-global (loopback, RFC 1918
    private, link-local, shared/CGNAT, multicast, reserved, unspecified, or IPv4-mapped /
    6to4 / Teredo forms of these). When it passes, the connection is pinned to the
    validated address and proxy environment variables are ignored, so a second DNS lookup
    cannot redirect the request. A host with a mix of public and private answers is
    rejected. Resolution failures are request errors (API `422`, CLI exit `2`).
  * Both checks run only for the explicit fetch commands/routes; adapters still never touch
    the network. The default remains permissive for local Prometheus use, so keep the
    default `127.0.0.1` bind or configure one of these settings when exposing the API.

## Known gaps (deliberate for alpha)

* Authentication is off by default and, when enabled, is only one shared bearer token: no
  per-user accounts, authorisation/roles, multi-tenancy, expiry, revocation or audit log of
  who read what. `/docs` has no login, and the bundled UI token control stores the shared
  token in `sessionStorage` where same-page scripts could read it.
* No TLS.
* SQLite file is not encrypted at rest.
* No rate limiting (the API is intended for local/trusted-network use).
* The OTLP receiver checks the shared bearer token when configured but does not verify
  which SDK or sender produced a span.
* When the token is disabled (the default), the fetch route does not authenticate callers.
  Unless `TRACECARBON_FETCH_BLOCK_PRIVATE=true` or `TRACECARBON_FETCH_ALLOWED_HOSTS` is set,
  it does not block private/loopback/link-local target addresses (SSRF boundary), so it is
  intended for local/trusted-network use or for callers holding the token only. Proxy
  environment variables are honoured in the default mode and ignored only when the private
  block pins a validated address.
* Access logging is off by default; when enabled the log records client host, path and
  status but no query string, body or headers. There is no log rotation or retention.
* Redaction is heuristic on key names; values inside allow-listed keys are not inspected.
* CSP `style-src` allows `'unsafe-inline'` because the React UI uses inline style
  attributes. Swagger/ReDoc under `/docs` and `/redoc` are exempt from CSP and should be
  disabled or protected by a proxy if the API is exposed beyond localhost.

## Data retention and deletion

There is **no automatic retention limit and no delete endpoint**. Data stays in the SQLite
database until the operator runs the CLI pruning tool or removes the database. There is no
"delete one trace" API, and the web UI exposes no deletion control.

**Age-based pruning: `tracecarbon prune`.**

```powershell
tracecarbon prune --db data/tracecarbon.db --older-than 30d --dry-run
tracecarbon prune --db data/tracecarbon.db --older-than 30d
tracecarbon prune --db data/tracecarbon.db --older-than 12h --now 2026-12-30T00:00:00Z --vacuum
```

* `--older-than DURATION` is required: one positive integer and unit — `s`, `m`, `h`, `d`
  or `w` (for example `90s`, `45m`, `12h`, `30d`, `2w`). Compound or fractional values such
  as `1d2h` or `1.5h` are rejected (`error:` on stderr, exit `2`).
* The cutoff is `now - duration` (naive or offset-aware `--now` is normalised to UTC;
  default is the current UTC time). Rows are deleted only when **strictly older** than the
  cutoff: a row exactly at the cutoff is kept. The summary prints `cutoff`, `older_than`,
  `now`, `dry_run`, `vacuumed`, per-table `counts` and `total_rows`.
* Per-table age predicates (schema in [DATA_MODEL.md](DATA_MODEL.md)):
  * `allocations` and `allocation_unattributed`: the parent observation's `period_end <
    cutoff` — and also any orphan row whose observation no longer exists. These are deleted
    before `observations`.
  * `allocation_history`: the parent observation's `period_end < cutoff`, any orphan
    observation row, the run's `window_end < cutoff`, or any orphan run row. Deleted before
    `observations` and `allocation_runs`.
  * `observations`: `period_end < cutoff`.
  * `spans`: `end_time < cutoff`.
  * `allocation_runs`: `window_end < cutoff` (append-only run history is aged separately
    from current shares).
  * `sci_reports`: `created_at < cutoff`. SCI reports are stored snapshots of declared
    inputs and are not recomputed.
* All deletes run in one SQLite transaction; a failure rolls the whole prune back. A
  non-dry-run prints a note to stderr that rows were removed, the file is not shrunk unless
  `--vacuum` is passed, and secure-delete/backups/volume copies are outside its control.
  `--dry-run` computes the identical predicates and per-table counts read-only, so its
  counts match what the real run deletes.
* `--vacuum` runs SQLite `VACUUM` after the delete transaction commits to rebuild the file.
  Without it, freed pages remain in the file and may still contain deleted bytes.
* `prune` is deliberately CLI-only and is not exposed over HTTP (an unauthenticated network
  delete route would be too easy to misuse). Stop `tracecarbon serve` and other writers
  before a large prune; SQLite's busy timeout/WAL still protects concurrent readers, but
  `VACUUM` needs exclusive access and can fail while the server holds a connection. Run it
  on a schedule from the host's task scheduler/cron, not from the API; copy-pastable
  opt-in examples are in [RETENTION.md](RETENTION.md).

**Full deletion and backups.**

1. **Start clean.** Use a dedicated database file per environment (`--db` /
   `TRACECARBON_DB`) and treat it as the unit of retention. To discard all data, stop the
   server and delete the database file plus its WAL/SHM sidecars (`tracecarbon.db`,
   `tracecarbon.db-wal`, `tracecarbon.db-shm`). Re-running `tracecarbon serve` recreates an
   empty schema; `tracecarbon demo seed` repopulates synthetic demo data.
2. **Selective SQLite edits** remain possible while the server is stopped if a retention
   policy needs a different rule than age (for example delete one trace id or redact a
   value); schema and tables are in [DATA_MODEL.md](DATA_MODEL.md). Delete derived rows
   (current allocations, archived `allocation_history` shares, unattributed slices, runs,
   reports) you no longer want alongside the source rows unless you accept previously
   computed snapshots remaining.
3. **Back up** with `tracecarbon backup` to take a consistent SQLite snapshot while the
   server is running:

   ```bash
   tracecarbon backup backups/tracecarbon-2027-01-02.db --db data/tracecarbon.db
   ```

   You can also use `sqlite3 <db> ".backup <dest>"`. To copy the database file directly,
   shut down the server and any other writers cleanly first. See
   [Backup and restore](DEVELOPMENT.md#backup-and-restore) for backup and restore steps.

Notes:

* SQLite `DELETE` (including `prune`) does not overwrite freed pages. `PRAGMA
  secure_delete` is off by default; `--vacuum` rebuilds a compact file but is not a
  guarantee against forensic recovery on flash/SSD or copy-on-write filesystems. For
  physical removal of sensitive data, delete the database (and snapshots/backups) entirely
  or enable `PRAGMA secure_delete = ON` / full-disk encryption outside TraceCarbon.
* Backups, copies, WAL/SHM sidecars and Docker volumes inherit the same data and the same
  obligations under GDPR/CCPA or internal policy. A prune does not touch earlier backups.
* Retroactive redaction of already-stored rows is a manual `UPDATE`/re-import on your
  side; the startup redaction settings only apply to newly ingested data, and `prune`
  removes rows by age, not by content.
* Container users: the Compose stack mounts a named volume; run `tracecarbon prune` inside
  the container against the same volume or with `docker compose exec`/`run`, and delete the
  volume (for example `docker compose down -v`) to remove all stored data.

## Measurement agents: permissions and least privilege

TraceCarbon itself needs only a writable SQLite path. The agents that **produce** the
measurements it imports often need more. TraceCarbon never starts these agents and does
not recommend running any of them privileged without the following controls.

| Source | What it needs | Why | Least-privilege guidance |
|---|---|---|---|
| Kepler | A privileged DaemonSet on each node (Linux, eBPF, typically mounted `/sys/fs/cgroup`, `/proc`, and host paths) plus readable power meters. | eBPF programs observe container CPU scheduling; energy is derived from hardware meters. | Run only on nodes that have usable meters; scope the DaemonSet with a `nodeSelector`; keep RBAC read-only and namespace-scoped; do not grant `hostPID`/`hostNetwork` unless the deployment requires it. It will not work on most VMs or non-Linux hosts. |
| Scaphandre | Linux; read access to powercap/RAPL (`/sys/class/powercap`) or MSR devices, and `/proc` for process attribution. | Reads hardware energy counters. | Prefer a read-only bind mount of `/sys/class/powercap`; avoid full `--privileged` containers; run as a dedicated user or sidecar per host. The Prometheus exporter emits full `cmdline` labels and container labels; TraceCarbon stores `cmdline` and credential-like label values as `[redacted]` and keeps `exe`/`pid`, so prefer limiting scrape access and avoid passing secrets in process arguments. Import only timestamped snapshots (raw `/metrics` is refused). |
| PowerJoular | Linux with readable RAPL/powercap or supported OS interfaces; root is commonly needed for `/proc` and powercap access. | Samples platform/process power. | Run as root only where required, write CSV to a restricted directory, and import on the operator's schedule; do not expose the agent port remotely. |
| CodeCarbon | No elevation normally; reads CPU/GPU counters or falls back to models. | Best-effort estimation inside the process. | Run inside the application process or environment; it is an estimator and should be labelled `estimated`. |
| File imports in general | Read access to the exported file; write access to the database is via the TraceCarbon process only. | Adapters parse text; no code from the file is executed. | Keep exports on a path only the collector and TraceCarbon can read; check file provenance; imports are size-capped by `TRACECARBON_MAX_IMPORT_BYTES`. |

For the Kepler fetcher, use a Prometheus/Thanos/VictoriaMetrics endpoint that is reachable
from the TraceCarbon host but not exposed publicly, and preferably a read-only or scoped
datasource account if your Prometheus front end supports one; the fetcher itself needs no
credentials and refuses URLs that embed them. Prometheus scrapes of Kepler may contain
`pod_id` and `container_id` labels, which are stored in `raw_reference.extra.labels`; keep
the Prometheus datasource access restricted accordingly.

General rules: the default TraceCarbon API has no authentication, so agents should post
OTLP to a local Collector (see `deploy/otel/collector.yaml` and
[DEVELOPMENT.md](DEVELOPMENT.md)) rather than exposing TraceCarbon directly, or set
`TRACECARBON_API_TOKEN` and give each writer only the shared bearer header needed. The
Compose stack forwards `TRACECARBON_API_TOKEN` to the TraceCarbon service, the Collector
exporter, the feeder and the health checks, so the same stack works in either mode; the
Collector forwards over the private Compose network, not through a public port. Never
mount Docker's socket or host root filesystem into TraceCarbon; rotate measurement
credentials outside TraceCarbon and keep the API token out of span attributes, command
lines and logs.

## Dependency and release hygiene

* Python dependencies limited to pydantic, opentelemetry-proto, protobuf (plus FastAPI,
  uvicorn, python-multipart in the `api` extra).
* Node dependencies for the UI are build-time only; the production bundle is static.
* CI runs `pip-audit --skip-editable`, `npm audit --audit-level=high`, dependency review
  on PRs and Dependabot updates.
* Release workflow builds Python sdist/wheel and the web bundle on version tags, publishes
  a non-draft GitHub release and the GHCR container image, and publishes to PyPI through
  OpenID Connect trusted publishing (environment `pypi`, no stored PyPI token). It does not
  publish to npm.
