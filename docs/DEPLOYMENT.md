# Minimal Reverse-Proxy and TLS Deployment Guide

TraceCarbon is a local-first alpha evidence ledger, **not** a multi-tenant or production-hardened SaaS service. By default, `tracecarbon serve` binds only to loopback (`127.0.0.1:8420`) without TLS, rate limiting, user accounts, or audit logs.

If you need team or remote access over a trusted network, keep `tracecarbon serve` bound to `127.0.0.1`, enable `TRACECARBON_API_TOKEN`, terminate TLS at a local reverse proxy, and restrict write/fetch routes at the proxy boundary.

See [SECURITY.md](SECURITY.md) for the full threat model and [PROJECT_STATUS.md](PROJECT_STATUS.md) for verified scope.

---

## 1. Keep `tracecarbon serve` bound to `127.0.0.1`

Never bind `tracecarbon serve --host 0.0.0.0` directly to an untrusted network:

- TraceCarbon does not terminate TLS; bearer tokens and telemetry over plain HTTP are exposed in transit.
- There is no built-in rate limiting or connection throttling.
- Outbound Prometheus fetch routes (`POST /api/v1/fetch/kepler` and `POST /api/v1/fetch/scaphandre`) permit loopback and private-network targets by default so an operator can query a local Prometheus instance. Exposing them directly creates an SSRF primitive unless `TRACECARBON_FETCH_ALLOWED_HOSTS` or `TRACECARBON_FETCH_BLOCK_PRIVATE=true` is set and the routes are restricted.

Run TraceCarbon on loopback only:

```bash
export TRACECARBON_API_TOKEN="$(python3 -c 'import secrets; print(secrets.token_urlsafe(32))')"
tracecarbon serve --db data/tracecarbon.db --host 127.0.0.1 --port 8420
```

---

## 2. Configure `TRACECARBON_API_TOKEN`

Set `TRACECARBON_API_TOKEN` in the server's environment before starting `tracecarbon serve`:

- **Format requirements:** printable ASCII with no whitespace and **at least 16 characters** (`create_app` refuses malformed or shorter values and `tracecarbon serve` exits `2` before opening SQLite).
- **Generate a strong random secret:**
  ```bash
  python3 -c "import secrets; print(secrets.token_urlsafe(32))"
  ```
- **Scope:** when set, every request to `/api`, `/api/*`, `/v1`, and `/v1/*` requires `Authorization: Bearer <token>` (checked with `hmac.compare_digest` in the outermost HTTP middleware before body reads).
- **Single-secret limitation:** `TRACECARBON_API_TOKEN` is one shared secret with full read and write authority across the ledger. Anyone holding it can read traces/measurements, post OTLP spans, import files, trigger allocations, and call fetch endpoints (unless blocked by your proxy or fetch target policy). Keep it out of git, URLs, shell history, and span attributes.

### Optional fetch target policy and access logs

For deployments where the token is shared or the API is reachable beyond the host, also set:

- `TRACECARBON_FETCH_ALLOWED_HOSTS=prometheus.internal,127.0.0.1` — exact comma-separated hostnames (no wildcards, CIDR or port syntax).
- `TRACECARBON_FETCH_BLOCK_PRIVATE=true` — refuses fetch targets resolving to loopback, private, link-local, multicast, reserved or unspecified addresses (including IPv4-mapped/6to4/Teredo forms) and pins the validated IP for the request, ignoring proxy environment variables. Off by default so a local Prometheus keeps working.
- `TRACECARBON_ACCESS_LOG=text` or `json` — opt-in one-line-per-request log to stderr under `tracecarbon serve` with method, path (without query string), status, duration, client host and `X-Request-ID`; no headers, bodies or tokens. Every response carries `X-Request-ID`.

See [SECURITY.md](SECURITY.md) and ADR-023 in [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md).

---

## 3. Routes to restrict or block at the reverse proxy

Even when `TRACECARBON_API_TOKEN` is enabled, restrict routes that remote readers do not need:

| Route pattern | Risk if exposed | Recommended proxy policy |
|---|---|---|
| `/api/v1/fetch*` (`POST /api/v1/fetch/kepler`, `POST /api/v1/fetch/scaphandre`) | Accepts an operator-supplied Prometheus URL; private/loopback targets are permitted unless the opt-in fetch target policy blocks them (SSRF risk) | **Block (`403`)** on external listeners; run `tracecarbon fetch` from the host CLI or internal cron instead, and set `TRACECARBON_FETCH_BLOCK_PRIVATE=true` / `TRACECARBON_FETCH_ALLOWED_HOSTS` where the routes stay enabled |
| `/api/v1/import*` (`POST /api/v1/import`) | Uploads up to `TRACECARBON_MAX_IMPORT_BYTES` (default 25 MiB) into the SQLite ledger | Restrict to trusted ingestion hosts or block externally and use `tracecarbon import` locally |
| `/v1/traces` (`POST /v1/traces`) | OTLP trace ingestion up to `TRACECARBON_MAX_OTLP_BYTES` (default 25 MiB) | Keep internal between your local OpenTelemetry Collector and `127.0.0.1:8420`; block on public interfaces |
| `/docs`, `/redoc`, `/openapi.json` | Public even when `TRACECARBON_API_TOKEN` is set, and exempt from the strict UI CSP because Swagger/ReDoc load CDN assets | Block (`403`) on shared/external listeners unless actively needed |

---

## 4. Reverse-proxy examples with TLS

Both configurations below terminate TLS, block high-risk ingestion/fetch/docs paths on the external listener, enforce a request-body cap, and forward `Authorization` headers unmodified to `127.0.0.1:8420`.

### Option A: Caddy (`Caddyfile`)

```caddyfile
tracecarbon.internal.example {
    request_body {
        max_size 10MB
    }

    @restricted {
        path /api/v1/fetch* /api/v1/import* /v1/traces /docs* /redoc* /openapi.json
    }
    respond @restricted 403

    reverse_proxy 127.0.0.1:8420
}
```

Caddy preserves the incoming `Authorization` header by default when proxying to `127.0.0.1:8420`.

### Option B: nginx

```nginx
server {
    listen 443 ssl http2;
    server_name tracecarbon.internal.example;

    ssl_certificate     /etc/ssl/certs/tracecarbon.crt;
    ssl_certificate_key /etc/ssl/private/tracecarbon.key;
    ssl_protocols       TLSv1.2 TLSv1.3;

    client_max_body_size 10m;

    location ~ ^/(api/v1/fetch|api/v1/import|v1/traces|docs|redoc|openapi\.json) {
        return 403;
    }

    location / {
        proxy_pass http://127.0.0.1:8420;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header Authorization $http_authorization;
    }
}
```

---

## 5. Backups and operator-controlled retention

- **Retention and deletion:** TraceCarbon has no automatic TTL and no HTTP delete route. Schedule `tracecarbon prune --db data/tracecarbon.db --older-than <DURATION>` from host cron or systemd timers (always test with `--dry-run` first; see [RETENTION.md](RETENTION.md) and [SECURITY.md](SECURITY.md#data-retention-and-deletion)). Use `--vacuum` during a maintenance window while `tracecarbon serve` is stopped if freed SQLite pages must be compacted.
- **Backups and restore:** Take consistent snapshots of `data/tracecarbon.db` while stopped (or via SQLite's online `.backup` API — see [SECURITY.md](SECURITY.md#data-retention-and-deletion) and [DEVELOPMENT.md](DEVELOPMENT.md)). Store backups with the same access controls as the live ledger, and remove stale `-wal`/`-shm` sidecars before restoring a snapshot while `tracecarbon serve` is stopped.

---

## 6. What this setup still does not provide

Even behind TLS and a reverse proxy, TraceCarbon remains a single-node alpha tool and **does not** provide:

- Multi-tenancy, per-user accounts, RBAC, or read-only vs. read-write token scopes.
- Token expiry, token rotation overlap windows, or audit logging of reads and writes.
- Encryption at rest for the SQLite database file, WAL/SHM sidecars, or backups.
- Built-in rate limiting or DDoS protection (configure rate limits in Caddy/nginx or your network firewall if needed).
- Any guarantee against same-origin script access to the token entered in the web UI (`sessionStorage` under `tracecarbon.api_token`; see [SECURITY.md](SECURITY.md#optional-api-authentication)).
