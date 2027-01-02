# Development Guide

## Prerequisites

| Tool | Version used while building | Notes |
|---|---|---|
| Python | 3.11.9 | `requires-python >= 3.11`; 3.12 is in CI |
| Node.js / npm | 26.13.0 / 12.2.2 locally; CI uses Node 22 | Needed only to build/test `apps/web` |
| Git | any recent | Repository is not initialised by the build scripts |
| Docker (optional) | CLI 29.9.3 / Compose v5.7.0 with Docker Desktop running | Needed only for container build/Compose; the 2026-12-29 verification pass ran both |
| Browser (optional) | Edge/Chrome installed; Playwright Chromium + Firefox (`npx playwright install chromium firefox`) | Used by Playwright UI checks; the default run finds Edge/Chrome or falls back to bundled Chromium |

No live hardware, no grid API and no internet access are required for the test suite. The
Kepler fetcher tests bind a throwaway HTTP stub on `127.0.0.1` to exercise the real
`urllib` path without contacting any external endpoint.

## First-time setup (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[api,demo,dev]"
Copy-Item .env.example .env   # optional; see environment variables below
```

The editable install needs `README.md` to exist (Hatchling reads it). The distribution name
is `tracecarbon-otel`; editable installs from the repository root work with `.[extras]` as
above, and the import package/CLI remain `tracecarbon`.

## POSIX shell (Linux, macOS, WSL)

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e ".[api,demo,dev]"
python -m pytest -q
python -m ruff check packages tests apps/demo-service deploy/demo-measurements
python -m ruff format --check packages tests apps/demo-service deploy/demo-measurements
python -m mypy packages/tracecarbon/src
```

The same interpreter runs the app (`python -m tracecarbon.cli serve ...` or
`.venv/bin/tracecarbon serve --db data/tracecarbon.db`). The release workflow builds the
web UI into the package before `python -m build`, so a wheel built by hand with
`python -m build` has no bundled UI unless you copy `apps/web/dist` to
`packages/tracecarbon/src/tracecarbon/webui` first. See [RELEASE.md](RELEASE.md).

## Everyday commands

| Task | Command |
|---|---|
| Run all Python tests | `.\.venv\Scripts\python.exe -m pytest -q` |
| Run with coverage | `.\.venv\Scripts\python.exe -m pytest --cov=tracecarbon --cov-report=term-missing` |
| Lint | `.\.venv\Scripts\python.exe -m ruff check packages tests apps/demo-service deploy/demo-measurements` |
| Format check | `.\.venv\Scripts\python.exe -m ruff format --check packages tests apps/demo-service deploy/demo-measurements` |
| Type check | `.\.venv\Scripts\python.exe -m mypy packages/tracecarbon/src` |
| Run API + UI | `.\.venv\Scripts\tracecarbon.exe serve --db data/tracecarbon.db` |
| Seed synthetic demo | `.\.venv\Scripts\tracecarbon.exe demo seed --db data/tracecarbon.db --reset` |
| List adapters | `.\.venv\Scripts\tracecarbon.exe adapters` |
| Storage status | `.\.venv\Scripts\tracecarbon.exe status --db data/tracecarbon.db` |
| Online SQLite backup | `.\.venv\Scripts\tracecarbon.exe backup backups/tracecarbon.db --db data/tracecarbon.db` |

`ruff format --check` is enforced in CI over the same paths as `ruff check`. Run
`.\.venv\Scripts\python.exe -m ruff format <paths>` before opening a pull request.

## Backup and restore

Use `tracecarbon backup <destination>` to take a consistent SQLite snapshot via the SQLite
online backup API without stopping `tracecarbon serve` or copying `.db`/`.db-wal` files by hand:

```bash
tracecarbon backup backups/tracecarbon-2027-01-02.db --db data/tracecarbon.db
```

- Missing parent directories for `<destination>` are created automatically.
- Existing destination files are refused unless `--force` is passed.
- The source database is read without modification; the snapshot is written to a temporary file,
  verified with `PRAGMA integrity_check`, and atomically moved into place.
- The command prints a JSON summary (`source`, `destination`, `bytes`, `integrity_check`,
  `table_counts`) and never prints `TRACECARBON_API_TOKEN` or other secrets.

To restore from a verified backup:

1. Stop any running `tracecarbon serve` process using the target database.
2. Replace `data/tracecarbon.db` with the backup file and remove any stale `data/tracecarbon.db-wal`
   and `data/tracecarbon.db-shm` sidecar files left from the old database.
3. Verify the restored file with `tracecarbon status --db data/tracecarbon.db`, then restart
   `tracecarbon serve`.

## Web UI (`apps/web`)

```powershell
cd apps/web
npm install
npm run dev        # Vite dev server on 5173, proxies /api and /v1 to 127.0.0.1:8420
npm run lint
npm test -- --run  # Vitest + Testing Library
npm run build      # writes apps/web/dist, served by tracecarbon serve
```

During development run the API in one terminal:

```powershell
.\.venv\Scripts\tracecarbon.exe demo seed --db data/tracecarbon.db --reset
.\.venv\Scripts\tracecarbon.exe serve --db data/tracecarbon.db
```

and the Vite dev server in another. The production bundle is served at `/` by FastAPI.

## Browser/UI checks

Playwright is installed as a dev dependency of `apps/web`. By default the check uses a
locally installed Edge or Chrome executable (no browser download needed), falling back to
Playwright's bundled Chromium. To exercise other engines, install them once and choose them
with `TRACECARBON_BROWSERS`:

```powershell
cd apps/web
npx playwright install chromium firefox        # once per machine (CI uses --with-deps on Linux)
npm run test:e2e                               # local Edge/Chrome or bundled Chromium
$env:TRACECARBON_BROWSERS = "chromium,firefox"
npm run test:e2e                               # runs each engine in turn
```

Supported names are `chromium`, `firefox`, `edge` and `chrome`; a comma-separated list runs
each in turn. `TRACECARBON_BROWSER_EXECUTABLE` overrides the Chromium-engine executable
(firefox always uses Playwright's build). When `TRACECARBON_BROWSERS` is set, screenshots
and failure labels are prefixed with the browser name so runs never overwrite each other.

It expects a server at `TRACECARBON_BASE_URL` (default `http://127.0.0.1:8420`) seeded
with the synthetic demo, visits all seven routes (six sections; traces and trace detail are
separate routes) at desktop and mobile widths, fails on console errors or unlabelled
controls, checks the synthetic banner and saves screenshots to `docs/screenshots/` (or
`TRACECARBON_SCREENSHOT_DIR`). CI's `Docker build` job runs the check against the live
Compose stack on port 8420 in Chromium and Firefox and uploads the screenshots as the
`e2e-screenshots` artifact. See [PROJECT_STATUS.md](PROJECT_STATUS.md) for what was
actually run during this build.

## Environment variables

| Variable | Default | Effect |
|---|---|---|
| `TRACECARBON_DB` | `data/tracecarbon.db` | SQLite path used by `create_app` / `tracecarbon serve` (the `--db` flag on the CLI takes precedence when passed) |
| `TRACECARBON_STORE_ALL_ATTRIBUTES` | unset | `1`/`true`/`yes` stores non-sensitive span and resource attributes beyond the allow-lists. Sensitive key patterns are still dropped. |
| `TRACECARBON_REDACT_PATTERNS` | unset | Comma-separated literal, case-insensitive key substrings to drop from span and resource attributes (escaped, never treated as regex). Applied in addition to built-in patterns. |
| `TRACECARBON_EXTRA_SPAN_ATTRIBUTES` | unset | Comma-separated extra span attribute keys to keep beyond the built-in allow-list (lower-cased). Resource attributes are not extended. |
| `TRACECARBON_MAX_IMPORT_BYTES` | `26214400` (25 MiB) | Maximum measurement snapshot size accepted by the API and the CLI `import` command |
| `TRACECARBON_MAX_OTLP_BYTES` | `26214400` (25 MiB) | Maximum decoded OTLP request body accepted at `POST /v1/traces`; gzip `Content-Encoding` is decompressed with this bound (compressed and decoded bodies over the cap are rejected with 413/400, bad gzip with 400) |
| `TRACECARBON_BASE_URL` | `http://127.0.0.1:8420` | Server the browser e2e check targets |
| `TRACECARBON_BROWSERS` | unset (local Edge/Chrome, else bundled Chromium) | Comma-separated browser engines for the e2e check: `chromium`, `firefox`, `edge`, `chrome` |
| `TRACECARBON_BROWSER_EXECUTABLE` | unset | Explicit Chromium-engine executable for the e2e check |
| `TRACECARBON_SCREENSHOT_DIR` | `docs/screenshots` | Where the e2e check writes screenshots |
| `TRACECARBON_E2E_STRICT_A11Y` | unset | `1` treats moderate axe findings as e2e failures too |

An `.env.example` documents these values; nothing loads `.env` automatically except your
shell or process manager.

## Repository layout

```
packages/tracecarbon/src/tracecarbon/   Python package (core, adapters, API, CLI)
tests/                                  pytest suite (349 tests as of the v0.2.0 release pass)
apps/web/                               React + TypeScript + Vite UI and its tests
apps/demo-service/                      Instrumented FastAPI service exporting OTLP/HTTP
deploy/otel/collector.yaml              Example OpenTelemetry Collector config
examples/                               Synthetic fixture files for imports, OTLP JSON, SCI requests
docs/                                   Research, architecture, methodology, security, status
.github/                                Issue/PR templates, CI, release workflow, Dependabot
Dockerfile, docker-compose.yml          Container build and local stack
screenshots/                            Working screenshots (docs/screenshots holds curated ones)
```

## CI

`.github/workflows/ci.yml` runs on pushes to `main` and pull requests:

* **python** matrix (Ubuntu/Windows × Python 3.11/3.12): upgrade `pip` and `setuptools`
  (the runner image's bundled setuptools is audited too), install extras, `ruff check`,
  `ruff format --check`, `mypy`, `pytest` with coverage threshold 90 %,
  `pip-audit --skip-editable`.
* **web**: `npm ci`, lint, Vitest, build, `npm audit --audit-level=high`, upload dist.
* **docker**: `docker build -t tracecarbon:ci .`, a Trivy image scan failing on fixable
  HIGH/CRITICAL OS or library vulnerabilities (`aquasecurity/trivy-action@v0.36.0`),
  `docker compose config --quiet`, and a **Compose smoke test**: `docker compose up -d
  --build`, wait for the one-shot `demo-measurements` container to exit 0, assert through
  `GET /api/v1/health` and the list endpoints that 20 spans / 30 observations / 20
  allocations / 1 complete SCI report and 4 `checkout-demo` traces are stored; while the
  stack is still up it installs the web dependencies and Playwright's Chromium and Firefox,
  runs `npm run test:e2e` against `http://127.0.0.1:8420` with
  `TRACECARBON_BROWSERS=chromium,firefox` (uploading the screenshots as the
  `e2e-screenshots` artifact), then `docker compose down -v --remove-orphans`
  (`if: always()`).
* **dependency-review** on pull requests.

`.github/workflows/release.yml` runs on `v*.*.*` tags: builds sdist/wheel, builds the web
bundle, and creates a draft GitHub release with generated notes and `CHANGELOG.md` body.

## Docker and Compose

The image and Compose stack were executed on Docker Desktop on 2026-12-29:

```powershell
docker build -t tracecarbon:ci .
docker compose config --quiet
docker compose up --build
```

`docker build` produces a 211 MB image based on `python:3.12-slim` with the built web UI;
the runtime stage runs as uid 10001. If you have Trivy installed, the CI-equivalent scan is:

```powershell
trivy image --exit-code 1 --ignore-unfixed --vuln-type os,library `
  --severity CRITICAL,HIGH tracecarbon:ci
```

The Compose stack starts the OTel Collector (4317/4318), TraceCarbon (8420), the
instrumented demo service (8099) and a one-shot synthetic measurement exporter that posts
fixture snapshots via the API. The feeder's `demo-service` uses container ID
`ctr-checkout-demo` (see `DEMO_CONTAINER_ID` in `docker-compose.yml`), deliberately
separate from the bundled `storefront` fixture's `ctr-storefront-01`, so live traces and
static examples never declare conflicting targets under one container ID. The Collector
exports OTLP/HTTP with gzip by default; TraceCarbon decodes `Content-Encoding: gzip` and
bounds the decoded body with `TRACECARBON_MAX_OTLP_BYTES`. `deploy/otel/collector.yaml`
uses the `otlp_http` exporter with exporter-level batching (`sending_queue.batch`), the
replacement for the deprecated `batch` processor in Collector 0.167.0.

After `docker compose up -d`, the feeder exits 0 and the stack is ready; tear it down with
`docker compose down -v` (removes the SQLite volume). The feeder also stores one clearly
labelled synthetic SCI report (R = 4 driven checkout requests, 62.5 gCO2e per synthetic
checkout request), so the SCI screen and the browser e2e script work on a fresh database;
the script was run against a feeder-populated database and passed. The same stack runs as
a CI smoke test on the GitHub `ubuntu-latest` runner. Details are in
[EXAMPLES.md](EXAMPLES.md) and [PROJECT_STATUS.md](PROJECT_STATUS.md).

## Adding features

See [CONTRIBUTING.md](../CONTRIBUTING.md) for the adopter checklist, the honesty rules
and how to add a measurement adapter. Allocation policies are versioned and registered in
`allocation.py`; changes to an existing policy require a new version id (or new registered
policy), conservation and determinism tests, and recorded parameters. Changes to the SCI
arithmetic require new tests for units, missing-input behaviour and hash stability.

## Troubleshooting

Commands below are marked **not run** unless they repeat a command already
documented above; verify them on your machine before relying on them.

### Install name: `tracecarbon` vs `tracecarbon-otel`

- **Symptom:** `pip install tracecarbon` installs the wrong thing, or imports fail after installing by that name.
- **Cause:** the distribution name is `tracecarbon-otel`; `tracecarbon` is the import package and CLI name.
- **Fix (not run):** from the repository root, install the editable checkout with extras: `python -m pip install -e ".[api,demo,dev]"`, then check `python -c "import tracecarbon"`.

### Missing `[api,demo,dev]` extras

- **Symptom:** the API/demo/test commands fail with missing-module errors even though the package imports.
- **Cause:** a bare editable install does not include the optional API, demo and dev dependencies.
- **Fix (not run):** reinstall with all three extras: `python -m pip install -e ".[api,demo,dev]"` using the virtual-environment interpreter.

### Port 8420 already in use

- **Symptom:** `tracecarbon serve` exits because it cannot bind port 8420, or the browser shows an older instance.
- **Cause:** another local server or the Docker Compose stack is already listening on 8420.
- **Fix (not run):** stop the other instance first (for Compose: `docker compose down`), confirm nothing is listening on 8420, then start `tracecarbon serve` again.

### Node version for `apps/web`

- **Symptom:** `npm install`, lint, tests or the Vite build fail with engine/syntax errors in `apps/web`.
- **Cause:** the local Node.js is older than the versions used by the project (CI uses Node 22).
- **Fix (not run):** check `node --version` and `npm --version`, switch to Node 22 or newer, then rerun `npm ci` in `apps/web`.

### Old `apps/web/dist` hiding a fresh build

- **Symptom:** the served UI still shows old behaviour after changing web code.
- **Cause:** `tracecarbon serve` serves the previously built bundle, and a stale `apps/web/dist` (or a copy under the package `webui` directory) shadows the new build.
- **Fix (not run):** rebuild with `npm run build` in `apps/web`, recopy `apps/web/dist` to `packages/tracecarbon/src/tracecarbon/webui` if you copied it there before, restart the server, and hard-refresh the browser.

## Release checklist

1. Update `CHANGELOG.md`, `packages/tracecarbon/src/tracecarbon/__init__.py` (`__version__`)
   and `apps/web/package.json` version together.
2. Run Python and web checks; run the browser check against a freshly built UI.
3. Re-tag and push `vX.Y.Z`; the release workflow creates a draft release for review.
4. Update `docs/PROJECT_STATUS.md` with anything that changed in what is verified.
