# Project Status

Snapshot date: **2027-01-02**. Version: **0.3.0 (alpha)**. The repository is published at
<https://github.com/gaurav09x/TraceCarbon> (branch `main`, public), with releases at
<https://github.com/gaurav09x/TraceCarbon/releases> (latest `v0.3.0`; earlier `v0.2.1`,
`v0.2.0`, `v0.1.0`). GitHub Actions CI is green on `main` and on pull requests; the
`v0.3.0` release workflow built and published the Python distributions, web UI bundle,
GitHub release and GHCR container image, and `tracecarbon-otel` 0.3.0 is published on PyPI
through trusted publishing (see section 14). The packaged distribution is
`tracecarbon-otel` (import package and CLI remain `tracecarbon`). The landing page is
<https://gaurav09x.github.io/TraceCarbon/>. Release verification for `v0.3.0` is recorded
in section 14; work merged after `v0.2.1` is recorded in section 13.

This document records what was **actually executed** in the build environment, what was
only written or statically reviewed, and what remains open. Counts and command outputs
below are copied from real runs, not projections.

## 1. Build environment

| Component | Observed |
|---|---|
| OS / shell | Windows, PowerShell |
| Python | 3.11.9 in `E:\TraceCarbon\.venv` |
| Node / npm | v26.13.0 / 12.2.2 |
| Browser for UI checks | Microsoft Edge (installed at the default Windows path); Playwright-bundled Chromium (Chrome Headless Shell 161.0.8219.4) and Firefox 162.0.1 downloaded to the local Playwright cache for this pass; CI `ubuntu-latest` installs the same Playwright Chromium and Firefox builds |
| Docker CLI / Compose | 29.9.3 / v5.7.0 — daemon started via Docker Desktop for the 2026-12-29 verification pass (`docker info` returned server 29.9.3); containers run on WSL2 kernel `6.18.58.1-microsoft-standard-WSL2`, which has no `/sys/class/powercap` and no `/proc/sys/kernel/btf/vmlinux` (blocks RAPL/eBPF tools, see §3 real-world validation) |
| Trivy (local image scan) | 0.77.0 (official Windows release downloaded to a temp directory; not added to the project) |
| Network | Available (PiPy/npm installs and research fetches worked) |

## 2. Phase status

| Phase | Status | What was done | Evidence / caveat |
|---|---|---|---|
| 0 — Environment and skills | Done | Inspected the runtime, skill catalogue and existing files; recorded findings in [SKILLS_AND_TOOLING.md](SKILLS_AND_TOOLING.md) | Only `ui-ux-pro-max` and `no-ai-design-slop` skill files were present to read; other catalogue skills were not on disk and are recorded honestly |
| 1 — Research and product validation | Done (with caveat) | Primary-source research on GSF SCI v1.1.0, ISO/IEC 21031:2024, GSF `sci-otel` Pre-Draft, OTel semantic conventions, and CodeCarbon / Kepler / Scaphandre / PowerJoular / Green Metrics Tool / Spanergy / Perf Sentinel; cloud provider carbon interfaces; licence, upstream activity, demand and proceed decision | [RESEARCH.md](RESEARCH.md) (incl. §6 addendum), [COMPETITOR_ANALYSIS.md](COMPETITOR_ANALYSIS.md), [STANDARDS_AND_COMPATIBILITY.md](STANDARDS_AND_COMPATIBILITY.md), [PRODUCT_DIFFERENTIATION.md](PRODUCT_DIFFERENTIATION.md). **Caveat:** demand validation is indirect only — no user interviews or usage data; see RESEARCH.md §6.4 |
| 2 — Architecture and schemas | Done | Boundaries, five separate data categories, evidence-class rules, correlation tiers, allocation policies, incomplete-SCI refusal, 21 ADRs | [ARCHITECTURE.md](ARCHITECTURE.md), [DATA_MODEL.md](DATA_MODEL.md), [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md) |
| 3 — Deterministic core | Done | Units, schemas, redaction-aware OTLP decoding, correlation, versioned allocation policy registry (`concurrent-equal-share/v1` default + `cpu-time-weighted/v1`) with conservation, SCI engine with hashing and Markdown export | Unit + integration tests in `tests/`; deterministic fixtures only |
| 4 — End-to-end integration | Done (local processes, Compose and CI Compose smoke test) | SQLite storage with migration v3 (v2 adds current-state `allocation_unattributed` backfilled from run history; v3 adds append-only `allocation_history` backfilled from current shares), six working adapters + synthetic generator + two honestly listed planned adapters, Kepler and Scaphandre HTTP snapshot fetchers (CLI `fetch kepler` / `fetch scaphandre`, `POST /api/v1/fetch/kepler` / `POST /api/v1/fetch/scaphandre`), import API/CLI, OTLP receiver (protobuf/JSON, optional gzip), instrumented demo service, Collector config, Compose stack, one-shot feeder (now also stores a synthetic SCI report), served web UI. Every adapter's `sample_command` is tested to import with its own id | The complete pipeline ran as **local processes**, as the **Docker Compose** stack (local), and in the CI `docker` job's **Compose smoke test** on GitHub's Ubuntu runner with the real Collector forwarding gzip-compressed OTLP. The local run exposed and fixed two integration bugs (see §3). Real CodeCarbon 3.3.3 and PowerJoular 2.0.0 output was also imported, and the Kepler fetcher was run against a real Prometheus 3.17.0 (see *Real-world validation* in §3), which exposed and fixed a CodeCarbon timestamp-offset trap and a PowerJoular sentinel-row bug. The Collector config uses the 0.167.0 exporter-level batching replacement for the deprecated `batch` processor |
| 5 — UI | Done | React 19 + TypeScript + Vite app in `apps/web`: Overview, Service explorer, Traces, Trace detail, Measurements, SCI workspace, Integrations. "Evidence ledger" design system, local fonts, responsive, reduced-motion, keyboard skip link, axe checks. Measurement detail shows series coverage gaps and clickable correlated traces | Lint, typecheck, Vitest, build, `npm audit` and Playwright+axe e2e passed on Edge, Playwright Chromium and Playwright Firefox (the last two both locally and in CI against the Compose stack); 24 screenshots in `docs/screenshots/` (48 per Chromium+Firefox run) |
| 6 — Hardening | Done | Threat model, CSP middleware, import body cap and decoded OTLP body cap (`TRACECARBON_MAX_IMPORT_BYTES`, `TRACECARBON_MAX_OTLP_BYTES`), bounded gzip decompression, attribute allow-lists and sensitive-key dropping, configurable redaction (`TRACECARBON_REDACT_PATTERNS`, `TRACECARBON_EXTRA_SPAN_ATTRIBUTES`), request-scoped DB access, CSP and body-cap tests, input validation, error paths, UI accessibility test, retention/deletion and measurement-agent least-privilege docs | [SECURITY.md](../SECURITY.md), [docs/SECURITY.md](SECURITY.md). CSP applies to everything except `/docs`, `/redoc`, `/openapi.json`. Environment changes require a restart and are not applied retroactively to stored rows. The explicitly invoked Kepler and Scaphandre fetchers are the only outbound HTTP clients in the package: no redirects, no URL credentials, bounded timeout and response size (see §7) |
| 7 — OSS release preparation | Done | README (including Architecture, API and Roadmap), LICENSE, CONTRIBUTING, CODE_OF_CONDUCT, SECURITY, CHANGELOG, 14 docs, bug/feature/integration-proposal issue templates, PR template, Dependabot (with ignore rules for TypeScript majors and Python base-image majors), CI (lint, format check, Python matrix, web, Trivy image scan, Compose smoke test, browser e2e on Chromium and Firefox against the Compose stack, dependency review) and release workflows, `.env.example`, clean-wheel install check, public GitHub repository with vulnerability alerts, Dependabot security updates and secret scanning + push protection enabled | CI green on `main` (latest run `52498285690`; earlier `52482514976`, `52474826502`, `52467634059`, `52469021495`, `52470483565`, `52471234247`, `52471755723`) and on merged PRs #9–#12, each including dependency review. The Docker job now also runs the full Compose stack on the runner and the browser e2e check against it (§3). The first CI run exposed two failures that were fixed (see §3) |

## 3. Commands actually run (final pass)

### Python

| Command | Result |
|---|---|
| `python -m pytest -q --cov=tracecarbon --cov-report=term --cov-precision=2` | **341 passed**, 1 warning, **96.09 %** coverage (after the allocation-history pass; before it: 335 passed / 96.04 % after the Scaphandre live fetch pass; 320 passed / 95.95 % after the Scaphandre JSON exporter pass; 313 passed / 96.16 % after the export/retention/UI pass; optional API authentication pass: 276 passed / 96.02 %; multi-window allocation breakdown pass: 251 passed / 95.72 %; allocation-policy pass: 241 passed / 95.61 %; real-world validation pass: 229 passed / 95.51 %; Kepler fetcher pass: 220 passed / 95.39 %; Scaphandre pass: 158 passed / 95 %; v0.1.0: 150 passed / 95.05 %) |
| `python -m ruff check packages tests apps/demo-service deploy/demo-measurements` | Clean (`All checks passed!`). CI runs the same paths |
| `python -m ruff format --check packages tests apps/demo-service deploy/demo-measurements` | Clean (`47 files already formatted`). Enforced in CI |
| `python -m mypy packages/tracecarbon/src` | `Success: no issues found in 26 source files` |
| `python -m pip_audit --skip-editable` | `No known vulnerabilities found`. Note: the first run flagged the venv's bundled `setuptools 65.5.0` (a pre-existing toolchain package, not a project dependency); after upgrading `setuptools` in the local venv the audit was clean |
| `python -m pip wheel . --no-deps` | Built `tracecarbon-0.1.0-py3-none-any.whl` (124,866 bytes after the allocation-history pass; 122,124 bytes after the Scaphandre live fetch; 94,414 bytes after the Kepler fetcher; 87,299 bytes after the Scaphandre adapter); the wheel contains every package module (core, adapters incl. `scaphandre.py`, `fetch.py`, API, CLI, demo). The v0.1.0 pass built an 80,268-byte wheel |
| Clean-install check | Installed the rebuilt wheel with `[api,demo]` extras into a **fresh venv** under the temp directory. `tracecarbon --version` (0.1.0) and `demo seed` worked. An earlier pass on the same wheel layout also started `serve` and got `GET /api/v1/health` (`status: ok`, 5,602 spans, 10 observations); the earlier pass imported a Kepler snapshot as well |

The single pytest warning is the upstream Starlette/httpx deprecation notice for
`TestClient`; it is not from TraceCarbon code.

### GitHub Actions

The repository was pushed to <https://github.com/gaurav09x/TraceCarbon> on 2026-12-29.
Workflow runs observed through the GitHub API:

| Run | Trigger | Result |
|---|---|---|
| CI `52466927646` (commit `c8b189d`) | push to `main` | **Failure** on two jobs — exported two real defects (below) |
| CI `52467634059` (commit `e754cc0`) | push to `main` | **Success** — all 6 jobs green (Python 3.11/3.12 × Ubuntu/Windows, Web UI, Docker build + Trivy, compose config; dependency review skipped on push) |
| CI `52468401778` (PR #10) | pull_request | **Success** — 7 jobs incl. Dependency review |
| CI `52468460508` (PR #9) | pull_request | **Success** — 7 jobs incl. Dependency review |
| CI `52469021495` (commit `26c59dc`) | push to `main` | **Success** — all 6 jobs green |
| CI on PRs #11, #12 | pull_request | **Success** — 7 jobs each incl. Dependency review (both merged) |
| Release `52469348969` | tag `v0.1.0` | **Success** — built `tracecarbon-0.1.0-py3-none-any.whl`, `tracecarbon-0.1.0.tar.gz`, `tracecarbon-web-v0.1.0.tar.gz` and created the GitHub release |
| CI `52469765503` (commit `0bd07b7`) | push to `main` | **Success** — all 6 jobs green |
| CI `52470483565` (commit `4775d77`) | push to `main` | **Success** — first run with the **Compose smoke test** in the `docker` job; stack green on the GitHub Ubuntu runner |
| CI `52471234247` (commit `b8d7887`) | push to `main` | **Success** — Compose smoke test with the race-free feeder (waits for all five spans per trace) |
| CI `52471755723` (commit `a702f17`) | push to `main` | **Success** — all six jobs green |
| CI `52474826502` (commit `83ebc89`) | push to `main` | **Success** — all six jobs green (Python 3.11/3.12 × Ubuntu/Windows, Web UI, Docker build with Trivy + Compose smoke test); first run including the Scaphandre adapter and fixture |
| CI `52482514976` (commit `21852a4`) | push to `main` | **Success** — all six jobs green (Web UI, Docker build with Trivy + Compose smoke test, Python 3.11/3.12 × Ubuntu/Windows; Dependency review skipped on push); first run including the Kepler HTTP snapshot fetcher and its 62 tests |
| CI `52493864739` (commit `af93eee`) | push to `main` | **Success** — all six jobs green; documentation-only follow-up recording the Kepler fetcher run |
| CI `52498285690` (commit `a8fd08e`) | push to `main` | **Success** — all six jobs green; first run with **browser e2e in CI (Chromium + Firefox) against the live Compose stack**. Docker job: smoke `health=ok spans=20 observations=30 allocations=20 sci_reports=1`, `smoke ok: traces=4 sci=62.5 gCO2e`, e2e *"routes rendered, interactions worked, no console errors, no serious/critical axe violations."* for both browsers, `e2e-screenshots` artifact uploaded (18,139,483 bytes, artifact ID `18135930137`) |
| CI `52498868427` (commit `97742bb`) | push to `main` | **Success** — all six jobs green; documentation-only follow-up recording the browser e2e pass and run `52498285690`. (This table itself was updated in the next docs-only commit.) |
| CI `52499368545` (commit `3306e94`) | push to `main` | **Success** — all six jobs green; documentation-only follow-up recording run `52498868427` |
| CI `52699985657` (commit `a899a4a`, includes `7143614`) | push to `main` | **Success** — all six jobs green (Python 3.11/3.12 × Ubuntu/Windows, Web UI, Docker build with Trivy + Compose smoke test + Chromium/Firefox e2e); Dependency review skipped on push. First run including the `utc_offset` option, PowerJoular sentinel handling and the real-world validation docs |
| CI `52703365680` (commit `7c5bbb8`) | push to `main` | **Success** — all six jobs green (Python 3.11/3.12 × Ubuntu/Windows, Web UI, Docker build with Trivy + Compose smoke test + Chromium/Firefox e2e); Dependency review skipped on push. First run including the versioned allocation policy registry and `cpu-time-weighted/v1` |
| CI `52703939111` (commit `fe98c91`) | push to `main` | **Success** — all six jobs green; documentation-only follow-up recording run `52703365680` |
| CI `52709288911` (commit `73fc669`) | push to `main` | **Success** — all six jobs green (Python 3.11/3.12 × Ubuntu/Windows, Web UI, Docker build with Trivy + Compose smoke test + Chromium/Firefox e2e); Dependency review skipped on push. First run including the per-service multi-window allocation breakdown, migration v2 and `allocation_unattributed` |
| CI `52709806054` (commit `ca6bbb6`) | push to `main` | **Success** — all six jobs green; documentation-only follow-up recording run `52709288911` |
| CI `52714256098` (commit `2d22409`) | push to `main` | **Success** — all six jobs green (Python 3.11/3.12 × Ubuntu/Windows, Web UI, Docker build with Trivy + Compose smoke test + Chromium/Firefox e2e); Dependency review skipped on push. First run including optional bearer-token API authentication and Compose/Collector/feeder/health-check forwarding |
| CI `52714675812` (commit `aa26ef9`) | push to `main` | **Success** - all six jobs green; documentation-only follow-up recording run `52714256098` |
| CI `52715135420` (commit `060f4cb`) | push to `main` | **Success** - all six jobs green; documentation-only follow-up recording run `52714675812` |
| CI `52916032532` (commit `23ced8d`) | push to `main` | **Success** - all six jobs green (Python 3.11/3.12 x Ubuntu/Windows, Web UI, Docker build with Trivy + Compose smoke test + Chromium/Firefox e2e); Dependency review skipped on push. First run including deterministic CSV export API/CLI, operator retention pruning, policy selector, allocation breakdown view, explicit Kepler fetch form and sidebar API token control |
| CI `52916541522` (commit `8064fca`) | push to `main` | **Success** - all six jobs green; documentation-only follow-up recording run `52916032532` |
| CI `52916961315` (commit `ee82250`) | push to `main` | **Success** - all six jobs green; documentation-only follow-up recording run `52916541522` |
| CI `52919343367` (commit `efc1622`) | push to `main` | **Success** - all six jobs green (Python 3.11/3.12 x Ubuntu/Windows, Web UI, Docker build with Trivy + Compose smoke test + Chromium/Firefox e2e); Dependency review skipped on push. First run including the `scaphandre-json` adapter, its synthetic JSON fixture and tests |
| CI `52920633003` (commit `77caa99`) | push to `main` | **Success** - all six jobs green; documentation-only follow-up recording run `52919343367` |
| CI `52921031885` (commit `89733bf`) | push to `main` | **Success** - all six jobs green; documentation-only follow-up recording run `52920633003` |
| CI `53108434394` (commit `b27095c`) | push to `main` | **Success** - all six jobs green (Python 3.11/3.12 x Ubuntu/Windows, Web UI, Docker build with Trivy + Compose smoke test + Chromium/Firefox e2e); Dependency review skipped on push. First run including the Scaphandre live Prometheus fetch, its tests and the Integrations Scaphandre form |
| CI `53111328645` (commit `b46ef52`) | push to `main` | **Success** - all six jobs green (Python 3.11/3.12 x Ubuntu/Windows, Web UI, Docker build with Trivy + Compose smoke test + Chromium/Firefox e2e); Dependency review skipped on push. First run including SQLite migration v3, append-only `allocation_history`, `GET /api/v1/allocations/runs/{run_id}`, per-run CSV exports and allocation-history retention pruning |

Release <https://github.com/gaurav09x/TraceCarbon/releases/tag/v0.1.0> was reviewed and
published as a **pre-release** (alpha) from the workflow's draft, with the three assets
attached. The final `main` commits after the tag (`4690094`, `e904900`) are the two
remaining Dependabot action bumps (PRs #11, #12); their CI runs were green.

The first run's failures and fixes:

* **Python 3.11 on `windows-latest` — test failure.**
  `test_allocations_replace_previous_records_for_same_observations` saw the two allocation
  runs come back oldest-first when both shared the same `created_at` tick (the Windows
  clock resolution is coarser). `Database.allocation_runs` now orders by
  `created_at DESC, rowid DESC`, so the most recently inserted run is always first; a
  regression test forces equal timestamps.
* **Python 3.11 on `ubuntu-latest` — `pip-audit` failed.** The runner image's bundled
  `setuptools 79.0.1` (not a project dependency) was flagged for PYSEC-2026-3447 and
  GHSA-xmj3-9gf7-h52w. CI now runs `python -m pip install --upgrade pip setuptools`
  before installing the project.

Dependabot opened nine PRs on first push; five action bumps and the Node build-stage bump
were consolidated into PR #10 (merged), and the python-deps PR #9 was updated on `main`
and merged after its full CI run passed. PRs #1–#8 were closed as superseded or blocked
(TypeScript 7.1.2 is rejected by `typescript-eslint 8.77.0`; `python:3.15-slim` ships
setuptools 70.3.0 that Trivy flags as HIGH), and `dependabot.yml` now skips TypeScript
majors and Python base-image majors. Its next run opened PRs #11 (`actions/setup-node`
v4 → v7) and #12 (`actions/download-artifact` v4 → v8), both green and merged, and their
stale branches plus the closed-PR Dependabot branches were deleted. Pull-request runs on
the original Dependabot branches before the rebase also failed on "Dependency review is
not supported on this repository"; the dependency graph was enabled during setup and
Dependency review then passed. Repository settings enabled during setup: vulnerability
alerts, Dependabot security updates, secret scanning with push protection, and
`dependency_graph` for Dependency review.

### Web UI

Commands run in `apps/web` after the last source edit:

| Command | Result |
|---|---|
| `npm run lint` | exit 0 |
| `npm run typecheck` | exit 0 |
| `npm test -- --run` | **24 passed** (Vitest, jsdom; 18 in `pages.test.tsx`, 6 in `ui.test.tsx`) |
| `npm run build` | `tsc --noEmit && vite build` succeeded |
| `npm audit --audit-level=high` | `found 0 vulnerabilities` |
| `npm run test:e2e` | Passed against a seeded server on `127.0.0.1:8420` using Microsoft Edge (Playwright + axe): *"routes rendered, interactions worked, no console errors, no serious/critical axe violations."* Passed again against a fresh, **unseeded** database populated only by the Compose feeder (temp server on `127.0.0.1:8421`), 22 screenshots in a temp directory (§3, Compose section). Passed on 2026-12-29 with `TRACECARBON_BROWSERS=chromium,firefox` against a seeded server on port 8422 (bundled Chromium 161.0.8219.4 and Firefox 162.0.1; 44 screenshots, same verdict), and the default local-Edge mode was re-run on port 8422 (exit 0, 22 screenshots). In CI, the same Chromium+Firefox run passed against the live Compose stack (§3). On 2026-12-31 the same Chromium+Firefox command passed against a freshly seeded database on port 8423 after adding keyboard-accessible wrappers (`tabIndex`, `role="group"`, `aria-label`) to the new breakdown and Kepler summary tables, which the first run had flagged as serious `scrollable-region-focusable` axe violations |

The e2e run regenerated the 22 screenshots the script wrote then in `docs/screenshots/`
(11 desktop + 11 mobile, including the selected span, measurement detail with coverage
gaps and correlated trace links, SCI incomplete/result states and Integrations). It was
run after reseeding `data/ui-check.db` with the default synthetic demo, so the SCI history
contains only the reports created during that run.

On 2027-01-01 the script also captures the Services page's archived allocation-runs panel
(`desktop-archived-runs.png`, `mobile-archived-runs.png`; top 1600 px of the panel, because
the paginated share table is many screens tall). A default local-Edge run against a freshly
seeded demo passed and regenerated all 24 screenshots (12 desktop + 12 mobile) in
`docs/screenshots/`.

What the e2e script exercises: loading all seven routes at desktop and mobile widths;
filtering/searching traces; selecting a span to reveal its correlation and allocation;
running the allocation policy; opening a measurement detail; reading the archived
allocation-runs panel; submitting an incomplete SCI
request (expects no result and listed missing inputs) and a complete one (expects a
stored report); checking the synthetic banner; failing on console/page errors, unlabelled
controls, or serious/critical axe violations. Vitest covers the measurement detail's
coverage-gap notice, coverage ratio and correlated-trace link, as well as the API client
and formatting helpers.

The e2e script expects a database with demo history. An early attempt against the bare
Compose database failed at the SCI page's `.history-item` selector because the feeder then
created no SCI reports; the feeder now posts a synthetic SCI report, and CI runs the browser
check against the live Compose stack (§3). Locally the seeded database on port 8422 was
used for the Chromium/Firefox pass so the running demo server on 8420 was left untouched.

With `TRACECARBON_BROWSERS` set, screenshots are prefixed by browser name
(`chromium-desktop-overview.png`, `firefox-mobile-sci.png`, …) so engines do not overwrite
each other. Firefox reports requests cancelled by fast navigation as
`NS_BINDING_ABORTED`; the e2e script now ignores that alongside Chromium's
`net::ERR_ABORTED` (the first Firefox run failed on exactly these two console entries, one
at desktop and one at mobile width, and passed once they were filtered).

### End-to-end local run of the demo service and feeder

The Compose topology was first exercised as **local processes** (without the Collector,
whose binary is not installed on this machine), and was later exercised for real under
Docker Compose — see "End-to-end Compose run" below.

1. `tracecarbon serve --db data/ui-check.db --port 8420` (seeded synthetic demo).
2. `python apps/demo-service/app.py` with `OTEL_EXPORTER_OTLP_ENDPOINT=http://127.0.0.1:8420`,
   `DEMO_CONTAINER_ID=ctr-storefront-01`, `DEMO_HOST_NAME=demo-host`,
   `OTEL_BSP_SCHEDULE_DELAY=1000`.
3. `python deploy/demo-measurements/send_examples.py` with the matching env vars.

Observed on the second (clean) feeder run:

* The demo service emitted real OTLP/HTTP spans with the OpenTelemetry Python SDK 1.46.2.
  `GET /checkout` returned HTTP 200 and `GET /checkout?fail=1` returned HTTP 402; the
  resulting traces showed **5 spans each** (one server span + `validate_cart`,
  `reserve_inventory`, `charge_payment`, `fraud_score`), with 2 error spans on the
  declined payment. FastAPI's own native tracing (0.168+) had to be disabled explicitly
  because it otherwise added `fastapi.*` spans; the first live run exposed this and the
  demo was fixed.
* The feeder reported: example snapshots `inserted=0 duplicates_skipped=...` (already
  present from the first run — idempotency in action), 9 `checkout-demo` traces visible
  in TraceCarbon, 2 current-window synthetic observations inserted, and allocation run
  `alr_e7c02a3791f84243`: 16 of 28 observations allocated, **5,437 spans allocated**,
  47,703.241 J allocated, 53,456.164 J unattributed, conservation ratio 0.4716.
  Most "unattributed" energy comes from the bundled static examples whose fixed
  2026-03-01 windows contain no spans in the live database, plus the deliberately
  uncovered second window — exactly the behaviour the policy documents.
* The feeder's first run had failed with HTTP 422 because the `adapter` form field was not
  sent; that bug was fixed and the rerun passed.

This run wrote to `data/ui-check.db` *before* the database was reseeded for the final UI
e2e run, so the shipped demo database does not contain the feeder's live rows.

### End-to-end Compose run (2026-12-29)

Run on Docker Desktop (client 29.9.3, server 29.9.3, Compose v5.7.0) from a clean state
(`docker compose down -v` before and after):

1. `docker build -t tracecarbon:ci .` → exit 0; image 211 MB, built from
   `python:3.12-slim` with the Node-built `apps/web/dist`. The runtime stage runs as the
   unprivileged `tracecarbon` user (uid 10001).
2. `trivy image --format table --exit-code 1 --ignore-unfixed --vuln-type os,library
   --severity CRITICAL,HIGH tracecarbon:ci` (Trivy 0.77.0) → exit 0, **zero fixable
   CRITICAL/HIGH findings** in OS packages and libraries.
3. `docker compose up -d` → exit 0; `demo-measurements` exited 0 with:
   * imported snapshots: CodeCarbon `inserted=1`, PowerJoular CSV `inserted=10`,
     Kepler Prometheus `inserted=2`, generic JSON `inserted=3`;
   * 4 `/checkout` calls (3 confirmed, 1 synthetic decline); **4 `checkout-demo` traces**
     arrived through the real OpenTelemetry Collector, which gzip-compressed its
     OTLP/HTTP export — the first attempt failed with HTTP 400 because TraceCarbon could
     not decode gzip, which is why the receiver now accepts `Content-Encoding: gzip`
     (see CHANGELOG and §3);
   * current-window synthetic observation inserted twice (one covered window, one gap);
   * allocation run `alr_1024875488284d93`: **6 of 18 observations allocated, 20 spans
     allocated, 50.305 J allocated, 11,009.695 J unattributed** (static 2026-03-01
     examples have no matching spans in the live database), conservation ratio 0.0045.
4. `GET /api/v1/health` reported `spans=20 observations=18 allocations=20`. The live
   covered observation showed `correlated_spans=20 ambiguous=0 traces=4`; the four
   traces each had 5 spans and an allocation of 12.459–12.757 J. The uncovered window
   correlated 0 spans and reported one coverage gap.

Two integration bugs were found by this run and fixed before the recorded pass:
the gzip receiver bug above, and an **ambiguous-correlation bug** caused by the Compose
environment assigning the demo service the same container ID as the bundled
`storefront` fixture (`ctr-storefront-01`) while declaring a different service name.
The Compose demo now uses its own container ID `ctr-checkout-demo` for both the demo
service and the feeder's live observation target; different declared targets under the
same strongest-basis ID remain `ambiguous` by design and are covered by
`test_correlate_span_ambiguous_when_top_basis_targets_conflict`.

The Collector config (`deploy/otel/collector.yaml`) was also updated to the 0.167.0
generation of components: `otlp_http` exporter with exporter-level batching
(`sending_queue.batch`) instead of the now-deprecated `otlphttp` alias and `batch`
processor. The recorded pass ran with this config and trace export succeeded.

At that point the e2e UI script stopped on the SCI page of the Compose stack because the
feeder created no SCI reports. The feeder now posts a complete, clearly labelled
**synthetic** SCI report (`POST /api/v1/sci/calculate`: R = 4 driven checkout requests,
energy 0.5 kWh, intensity 200 gCO2e/kWh, embodied 150 gCO2e → `SCI = 62.5 gCO2e per
synthetic checkout request`), so the SCI history is populated on a bare Compose database.
The browser e2e script was then run against a fresh database populated by the feeder
(local processes on ports 8421/8109, outside Docker): exit 0, 22 screenshots, *"routes
rendered, interactions worked, no console errors, no serious/critical axe violations."*
That run also showed a timing race in the feeder — the demo service exports spans in a
batch, so a trace could be visible with only its root span and the allocation missed the
late children (17 instead of 20 spans in one run). `_wait_for_traces` now waits until every
driven trace reports all five spans before the allocation runs.

### Scaphandre adapter pass (2026-12-29)

The `scaphandre-prometheus` adapter was added and the feed re-run on a fresh database with
local processes (server `8421`, demo service `8109`, outside Docker; output read from the
API and the SQLite file afterwards):

* feeder exit 0: imported snapshots CodeCarbon 1, PowerJoular 10, Kepler 2,
  **Scaphandre 12**, generic 3; 4 `checkout-demo` traces (20 spans);
  current-window synthetic observation inserted 2;
* allocation run `alr_ab776fac1a73433a`: the feeder reported `observations=15/30 allocated`
  (15 of the 30 stored observations had a window overlapping at least one span) and
  **20 spans allocated** across the 4 traces — all 20 allocations came from the current
  live-window synthetic `compose-demo-fixture` observation (59.074 J; 0.851–7.728 J per
  span), because the 2026-03-01 example fixtures (including the Scaphandre snapshot,
  12:00:00–12:00:30Z) do not overlap the live trace window; 12,490.926 J of the
  considered observations was unattributed, conservation ratio 0.0047;
* stored Scaphandre rows: 6 `measured` (host energy counter deltas and host power gauge
  windows) and 6 `estimated` (per-process power gauge windows), 6 targeted at
  `ctr-storefront-01` and 6 at Kubernetes pod `checkout-7c9d8f` / `node-a`;
* stored synthetic SCI report `sci_cbc9dfa46f2145d2`: `complete`,
  `62.5 gCO2e per synthetic checkout request` (R = 4);
* the fixture's `--api-key=synthetic-secret-value` string did not appear anywhere in the
  stored observations (the `cmdline` label is stored as `[redacted]`).

The committed v0.1.0 Compose run figures above (`18 observations`, `6 of 18`, allocations
`alr_1024875488284d93` / `alr_f362931ddfce4d09`) are kept as the historical record of that
pass; with the Scaphandre example the feeder now stores 30 observations and the smoke
assertion is `observations >= 30`.

### Scaphandre JSON exporter pass (2026-12-31)

The `scaphandre-json` adapter was added against Scaphandre v1.0.3's JSON exporter schema
(`src/exporters/json.rs`, checked 2026-12-31): the exporter writes one JSON array of report
objects with `host` (`consumption` in microwatts, epoch-second `timestamp`, `components`),
`consumers` (`exe`, `cmdline`, `pid`, optional `container`, `consumption` in microwatts,
`timestamp`, optional `resources_usage`) and `sockets`. Results of this pass:

* `tracecarbon.adapters.scaphandre.parse_scaphandre_json` parses the complete array,
  holds each report's left gauge sample over `[sample_i, sample_i+1)` and drops the final
  sample. Host power is `measured` / `measured_platform_telemetry` (quality medium);
  consumer power is `estimated` / `modeled_estimate` (quality low, `direct_measurement=false`).
* Container metadata maps to `container_id` / `container_name`; `pid` maps to
  `process_pid`; explicit identity options override derived values. Kubernetes labels are
  not present in this exporter and require explicit options.
* `cmdline` is always stored as `[redacted]`; a fixture value of
  `--api-key=synthetic-secret-value` was verified absent from all serialized observations.
* Series with fewer than two reports are skipped with a warning, duplicate/non-increasing
  timestamps are skipped, and long gaps are flagged; null/non-finite samples are skipped.
  An incomplete array (file still being appended) is rejected as invalid JSON, and a host
  series without `--host` or another identity option is refused.
* `examples/scaphandre/scaphandre_export.json` is a **synthetic** four-report fixture that
  imports 9 observations through `tracecarbon import scaphandre-json ... --host demo-host`:
  3 host power windows (40, 42, 38 W) and two consumer series of 3 windows each
  (storefront container 6.0, 7.5, 5.0 W; `/srv/checkout` process 3.0, 4.0, 3.5 W). The
  existing import API forwards `metric` to the adapter for a process-only or host-only
  import; re-importing the same snapshot is idempotent.
* **Not executed:** this adapter has not been run against output from a live Scaphandre
  daemon (no RAPL/powercap on this WSL2 host); it is verified against the v1.0.3 exporter
  source schema and the synthetic fixture only. Scaphandre live Prometheus querying was not
  yet implemented at the end of this pass; the live fetch pass below adds it.

### Scaphandre live Prometheus fetcher pass (2026-12-31)

Added the explicit one-shot Scaphandre fetcher (`fetch.fetch_scaphandre_snapshot`),
`tracecarbon fetch scaphandre`, `POST /api/v1/fetch/scaphandre`, and a **Fetch a Scaphandre
snapshot** panel on the Integrations page (Kepler/Scaphandre source switch; only one form
is mounted at a time). Existing `render_prometheus_snapshot` accepts a validated
`metric_type` so rendered `# TYPE` lines are `counter` or `gauge`; Kepler request shape,
`User-Agent: tracecarbon-kepler-fetch`, provenance and tests are unchanged (Scaphandre uses
`User-Agent: tracecarbon-scaphandre-fetch`).

* **One explicit metric per fetch:** `DEFAULT_SCAPHANDRE_METRIC` is
  `scaph_host_power_microwatts`; `SCAPHANDRE_METRIC_TYPES` accepts only
  `scaph_host_energy_microjoules` (counter), `scaph_host_power_microwatts` (gauge) and
  `scaph_process_power_consumption_microwatts` (gauge). `build_scaphandre_query` rejects
  `all`, `*`, Kepler names and unknown names with `FetchRequestError` before any network
  I/O; there is no implicit multi-metric fan-out and no `zone` field or `--zone` flag.
* **One bounded request:** exactly one `GET <base>/api/v1/query_range` with
  `query=<metric>`, RFC 3339 UTC `start`/`end`, explicit `step` and the same URL rules, no
  redirects, timeout cap (60 s), size cap (`TRACECARBON_MAX_IMPORT_BYTES`) and matrix
  validation as Kepler. Non-finite samples are skipped and counted; `series` counts series
  with finite samples and `samples` counts rendered raw samples.
* **Adapter-owned evidence:** `service.import_scaphandre_fetch` pins
  `metric=fetched.metric`, records `source_file` when a snapshot was saved, merges
  `raw_extra` (including the two provenance keys) and calls `import_text(...,
  "scaphandre-prometheus", ...)`. The adapter now merges `options.raw_extra` into
  `raw_reference.extra` for all three branches (its own keys win on clash); evidence stays
  `measured` for host power/energy and `estimated` for process power, and `cmdline` labels
  are redacted exactly as in file import. Provenance keys are `query_url`, `promql`,
  `query_start`, `query_end`, `query_step`.
* **Identity and errors:** host metrics still require `--host`/`--host-id` (CLI) or
  `host`/`host_id` (API); process metrics can derive identity from `pid`/`exe` or explicit
  options (API field is `process_pid`). Invalid requests, unsupported metrics and adapter
  refusals (for example fewer than two samples per series, or a missing host identity)
  return API `422` / CLI exit 2 without storing rows; upstream failures return API `502` /
  CLI exit 2. `--out`, `--no-import`, `--preview` and their JSON shapes mirror Kepler.
* **Tests:** 17 Scaphandre fetch tests appended to `tests/test_fetch.py` (77 in that file,
  335 Python tests total) cover gauge/counter rendering, one-request range round trip,
  estimated process power with cmdline redaction, rejected metrics/requests without
  network, upstream/redirect/size/timeout failures, missing host identity, provenance
  merge/idempotent re-import, CLI paths and API paths; `tests/test_auth.py` checks the
  route is gated before validation. Two web tests bring Vitest to 24, covering form switch,
  client validation, payload, summary, process metric selection and upstream error.
* **Real Prometheus check (2026-12-31):** a `prom/prometheus` **3.17.0** container
  (`revision 09044a3c117f4690a75518ae0ef591a9c7181939`) scraped a temporary synthetic test
  exporter serving `scaph_host_power_microwatts` = 50,000,000 µW at 1 s intervals. Running
  `tracecarbon fetch scaphandre --metric scaph_host_power_microwatts --step 1s --host
  prom-test-host` for a 8 s window returned 1 series / 5 samples, rendered `# TYPE ...
  gauge`, and imported 4 one-second **measured** power windows into a temporary database;
  the saved snapshot re-imported idempotently. The series was synthetic, the server was
  not a Scaphandre exporter and no RAPL hardware was involved.
* **Not executed:** no live Scaphandre exporter run (this WSL2 host has no RAPL/powercap to
  produce those metrics). `POST /api/v1/fetch/scaphandre` was not exercised through the
  Compose stack or a live external Prometheus beyond the CLI check above.
* **Docs:** README, `docs/EXAMPLES.md`, `docs/MEASUREMENT_AND_ATTRIBUTION.md`,
  `docs/ARCHITECTURE.md`, `docs/SECURITY.md`, `SECURITY.md`,
  `docs/STANDARDS_AND_COMPATIBILITY.md`, `docs/RESEARCH.md`, ADR-020 and `CHANGELOG.md`
  updated.

### Allocation-history pass (2027-01-01)

SQLite migration v3 adds an append-only `allocation_history` table, so rerunning allocation
or switching policies no longer destroys an earlier run's per-span shares.

* **Storage:** `allocation_history` mirrors the `allocations` columns and full
  `AllocationRecord` payload, with indexes on `run_id`, `observation_id`, `trace_id`,
  `span_id` and `service_name`; migration v3 backfills it from the rows current at upgrade
  time. `replace_allocations` writes the same record objects to both `allocations` (current
  state) and `allocation_history` (`INSERT OR IGNORE` on `allocation_id`, idempotent) in
  one transaction. New helpers `get_allocation_run` and `query_allocation_history` (filters:
  run, service, policy; deterministic order; limit/offset).
* **Read and export:** `service.allocation_run_detail` (raises `AllocationRunNotFound`),
  `GET /api/v1/allocations/runs/{run_id}` (declared before `/allocations/{allocation_id}`,
  paginated run payload plus archived shares, `422` on bad paging, `404` on unknown run),
  and optional `run_id` / `--run-id` on the `allocations` and `unattributed` CSV exports
  (shares from `allocation_history`, unattributed slices from the run payload joined to
  surviving observations; unknown run is API `404` / CLI exit `2`; a pre-v3 run without
  archived shares yields a header-only allocations CSV and an empty `allocations` list in
  run detail). Default exports remain current state with unchanged columns, serialization
  and ordering.
* **Retention:** `Database.prune` / `prune_counts` also delete `allocation_history` rows
  when their observation is old/missing **or** their run is old/missing (same named-cutoff
  predicates for dry-run and real prune).
* **Backfill caveat:** per-span shares from runs that had already been replaced before the
  v3 migration cannot be recovered; those runs keep their `allocation_runs` payload
  (including unattributed slices) but have no archived shares.
* **Tests:** 6 backend tests added (341 Python tests total, 96.09 % coverage): migration
  v1→v3 backfill, archive append/idempotence and per-run policy isolation, history
  pagination/filters, per-run exports (runs kept separate after a policy switch, filter
  validation, header-only missing archive), run detail, history pruning when only the run
  is old/missing, API run detail/export/404/auth and CLI `--run-id` success/unknown exit
  `2`. Web UI is unchanged this pass (the existing 24 Vitest tests were not re-run as no
  web file changed).
* **Docs:** ADR-021 in `docs/TECHNICAL_DECISIONS.md`; README, `docs/DATA_MODEL.md`,
  `docs/ARCHITECTURE.md`, `docs/MEASUREMENT_AND_ATTRIBUTION.md`, `docs/EXAMPLES.md`,
  `docs/SECURITY.md` and `CHANGELOG.md` updated.

### Kepler HTTP snapshot fetcher pass (2026-12-29)

Added `tracecarbon/fetch.py`, the CLI `tracecarbon fetch kepler` command and
`POST /api/v1/fetch/kepler`. All fetcher tests (62 cases in `tests/test_fetch.py`) ran
against an in-process `ThreadingHTTPServer` stub bound to `127.0.0.1`; **no live
Prometheus, Kepler exporter or internet endpoint was called**. What the stub-based tests
and the parser round-trip established:

* the request is a single `GET <base>/api/v1/query_range` with
  `query=kepler_container_cpu_joules_total{zone="package"}`, RFC 3339 UTC `start`/`end` and
  the caller's explicit `step`;
* the rendered Prometheus text snapshot (sorted labels, escaped values, integer ms
  timestamps, `# TYPE ... counter`, non-finite samples skipped and counted) parses through
  the existing pure `parse_kepler` adapter unchanged, yielding `measured` energy deltas;
* provenance (`query_url`, `promql`, `query_start`, `query_end`, `query_step`) is stored on
  every observation's `raw_reference.extra`, alongside `raw_extra` supplied by the caller;
* re-running the same fetch stores zero new rows (deterministic observation id includes
  the provenance);
* invalid inputs are rejected before any request; HTTP errors, Prometheus query errors,
  invalid JSON, non-matrix results, oversized bodies, timeouts, dropped connections and
  redirects surface as upstream failures (`502` in the API, exit 2 in the CLI); empty or
  all-NaN results are `422`; a response the Kepler parser refuses (for example one sample
  per series) is `422` and stores nothing.

GitHub Actions run `52482514976` (commit `21852a4`, push to `main`) passed all six jobs —
Web UI, Docker build with Trivy scan and Compose smoke test, and Python 3.11/3.12 on Ubuntu
and Windows — on the first run including the fetcher and its 220 tests. The Compose smoke
assertions were unchanged (`observations >= 30`, since the fetcher is not part of the
feeder), so that run confirms the new module installs and tests cleanly on both runners,
not that a live Prometheus was queried.

Documentation research recorded for this pass: Prometheus `docs/querying/api.md` (release
v3.17.0 published 2026-12-11, checked 2026-12-29) for the `/api/v1/query_range` request and
matrix response shape, and Kepler `docs/user/metrics.md` (checked 2026-12-29) for the
counter's labels and overlapping `zone` values. The fetcher and its routes were **not**
exercised in the Compose stack or in CI beyond the unit/integration suite.

### Real-world validation pass: CodeCarbon, PowerJoular, Prometheus (2026-12-29/30)

Goal: stop relying only on synthetic fixtures and run the adapters/fetcher against output
from the real tools where this machine can. Runs used temporary databases under the OS temp
directory; the live demo server on port 8420 was not touched.

**CodeCarbon 3.3.3 (real output, 2026-12-29).**

* `codecarbon==3.3.3` (the version the adapter cites) was installed into a temporary venv.
  `EmissionsTracker(project_name="tracecarbon-real-validation", tracking_mode="process",
  measure_power_secs=1, ...)` tracked 400,000 SHA-256 iterations on this Windows laptop
  (`python 3.11.9`, `os=Windows-10-10.0.26200-SP0`, `cpu_model=Intel(R) Core(TM)
  i5-8265U CPU @ 1.60GHz`).
* Output `emissions.csv`: 1 row, `duration=3.4366338`, `energy_consumed=1.0375678055822125e-05`
  kWh, `codecarbon_version=3.3.3`, `tracking_mode=process`, `timestamp=2026-12-29T16:12:02`
  (no offset).
* `tracecarbon import codecarbon-csv emissions.csv --host gaurav-laptop --container-id
  ctr-real-validation --service tracecarbon-validation` → exit 0, inserted 1, evidence
  `estimated`, `normalized_value=37.352441 J`, hardware/provenance metadata stored.
* **Defect surfaced:** the CSV timestamp is local wall-clock time. CodeCarbon 3.3.3 writes
  `timestamp=datetime.now().strftime("%Y-%m-%dT%H:%M:%S")` (`emissions_tracker.py` line 1363),
  so on this UTC+05:30 machine the row `16:12:02` was stored as `16:12:02Z` — 5 h 30 min
  after the actual run (~10:42Z), which would break correlation with traces. Fix: new
  `utc_offset` option (`--utc-offset` CLI, `utc_offset` API form field, `ImportOptions`)
  applied only to naive timestamps in CodeCarbon, PowerJoular ISO and generic JSON.
  Re-import with `--utc-offset +05:30` stored
  `period_start=2026-12-29T10:41:58.563366+00:00`, `period_end=2026-12-29T10:42:02+00:00`
  (matching the run) with the same 37.352441 J and `estimated` class. Without the option the
  behaviour is unchanged (naive = UTC); timestamps that already carry an offset are never
  rewritten; invalid offsets are rejected before parsing (API 422, CLI exit 2).

**PowerJoular 2.0.0 (real output, 2026-12-29).**

* Official `powerjoular.exe` 2.0.0 (3,977,819 bytes) from the GitHub release
  (`joular/powerjoular`). `powerjoular -h` confirmed the 2.0.0 options and the Windows build.
* System CSV (`-f system.csv -t`): 7 rows with header
  `Timestamp,CPU Usage,Total Power,CPU Power,GPU Power` and Unix-second timestamps, e.g.
  `1798540999,0.6077,13.1952,13.1952,0.0000`. `tracecarbon import powerjoular-csv system.csv
  --host gaurav-laptop` → exit 0, **5** intervals inserted (final sample dropped),
  `measured`, quality `medium`.
* Process CSV (`-p <pid> -f process.csv -t` against a busy Python worker): header
  `Timestamp,CPU Usage,CPU Power` as documented. One run recorded `0.0000` for the worker and
  imports as reported. When the worker exited while PowerJoular kept running, PowerJoular
  wrote `-1.0000` in both value columns for every later second (observed file `short-4388.csv`,
  timestamps 1798541093–1798541099).
* **Defect surfaced and fixed:** the adapter rejected any negative power, so a real process
  file containing `-1.0000` sentinel rows failed to import. Process-file `-1.0000` samples are
  now treated as "process could not be read": intervals touching them are skipped and counted
  in a warning, a file with only sentinel intervals is refused with an explanatory error
  (exit 2), and other negative power values are still rejected.

**Prometheus 3.17.0 + the Kepler fetcher (real server, 2026-12-29).**

* `prom/prometheus:latest` resolved to **Prometheus 3.17.0** (build `20261211-08:25:24`,
  revision `09044a3c117f4690a75518ae0ef591a9c7181939`) — the exact version recorded in the
  fetcher research. Run on `127.0.0.1:19090` with `scrape_interval: 1s`, scraping a temporary
  stdlib exporter on `host.docker.internal:9899/metrics` that served
  `kepler_container_cpu_joules_total` for two containers (`zone="package"` and a `"core"`
  series) advancing 12.5 J/s. The Prometheus target reported `health: up`.
* `tracecarbon fetch kepler --url http://127.0.0.1:19090 --start 2026-12-29T10:49:50Z
  --end 2026-12-29T10:50:02Z --step 1s --out fetched_snapshot.txt --preview` → exit 0:
  `series=2`, `samples=12`, `skipped_non_finite=0`; imported **10** observations (5 one-second
  windows per container at 12.39–12.60 J against the 12.5 J/s rate), `measured`; the
  `zone="core"` series was excluded by the generated PromQL
  `kepler_container_cpu_joules_total{zone="package"}`; provenance (`query_url`, `promql`,
  `query_start`, `query_end`, `query_step`) was stored on each observation.
* This validates the fetcher's HTTP/JSON contract against a real Prometheus. The exporter's
  values are synthetic and the server is not Kepler, so Kepler's own exporter and RAPL
  metering remain unvalidated here.

**Not runnable on this host (recorded honestly).**

* **Scaphandre 1.0.2** (`hubblo/scaphandre:latest`, `scaphandre --version` = 1.0.2):
  `docker run --rm --privileged hubblo/scaphandre:latest stdout -t 3 -s 1 --raw-metrics`
  panicked with `scaphandre::sensors::powercap_rapl: Couldn't find intel_rapl modules` /
  `No such file or directory` (`src/sensors/powercap_rapl.rs:158`). A privileged `alpine`
  check confirmed `/sys/class/powercap` is absent from the WSL2 kernel. The adapter's
  snapshot format could therefore not be compared with live Scaphandre output.
* **Kepler exporter:** needs eBPF/BTF and RAPL; the WSL2 kernel exposes no
  `/proc/sys/kernel/btf/vmlinux` and no powercap, so no Kepler DaemonSet was run.

### v0.2 CSV export, retention and web UI pass (2026-12-31)

Implemented deterministic CSV exports (`tracecarbon.export`, CLI `tracecarbon export
{observations,allocations,unattributed}`, API `GET /api/v1/export/*`), age-based retention
(`tracecarbon.retention`, `Database.prune`, CLI `tracecarbon prune`), and the three UI gaps
(API token control, trace allocation-policy selector, Services by-service/multi-window
breakdown with unattributed and unallocated tables, Integrations Kepler fetch form, dynamic
Overview policy copy). Executed:

* full suite: **313 passed**, **96.16 %** coverage (`pytest -q --cov=tracecarbon
  --cov-report=term --cov-precision=2`); 11 new tests in `tests/test_export.py`, 26 new
  tests in `tests/test_retention.py` (276 → 313);
* `ruff check`, `ruff format --check` (`47 files already formatted`) and `mypy
  packages/tracecarbon/src` (`Success: no issues found in 26 source files`) clean across
  the same paths as CI;
* export tests cover: fixed column order, quoting of commas/quotes/newlines/non-ASCII/JSON
  cells, header-only empty exports, deterministic ordering, allocation join with policy and
  `span_weight_source`, current-state policy isolation and unknown-policy 422, window/
  source/service/type filters and inverted-window rejection, unknown enum filters, API
  `text/csv` headers/filters/401-when-auth/OpenAPI, CLI stdout/file/`-`/errors/empty DB/
  argparse invalid choice;
* retention tests cover: duration parsing (units, whitespace, rejects compound/fractional/
  zero/negative/uppercase, overflow), cutoff from naive/aware now, strict `period_end <
  cutoff` boundary, dry-run counts equal actual, orphan allocation/unattributed cleanup,
  transactional per-table deletion with idempotent second run, empty DB, `--vacuum` usable
  afterwards, CLI dry-run/real/`--vacuum` and exit-2 errors;
* web checks: `npm run lint` clean, `npm run typecheck` clean, `npm test -- --run` **22
  passed** (new tests for policy selector request body and notice, mixed-policy breakdown
  and filters including inverted-window rejection, Kepler fetch submit/success/502, bearer
  header injection and refetch on Forgot, token length validation, 401 prompt and recovery
  after saving a valid token), `npm run build` succeeded (`tsc --noEmit && vite build`),
  `npm audit --audit-level=high` reported `found 0 vulnerabilities`;
* browser e2e (`TRACECARBON_BROWSERS=chromium,firefox npm run test:e2e`) against a freshly
  seeded database on `127.0.0.1:8423` (the long-running demo on 8420 was untouched, temp
  screenshot directory): the first run failed with four serious
  `scrollable-region-focusable` axe findings on the new Services breakdown table wrappers
  (chromium/firefox desktop + mobile); the four breakdown wrappers and the Kepler summary
  wrapper now have `tabIndex={0}`, `role="group"` and an `aria-label`. The rerun passed:
  *"routes rendered, interactions worked, no console errors, no serious/critical axe
  violations."* for both browsers;
* `docker compose config --quiet` exit 0; CLI smoke on a temporary seeded database
  exported 3 observations, 736 allocation shares and 3 unattributed slices, and ran
  `prune --dry-run` and `prune --vacuum` with exit 0 and per-table JSON counts;
* API description updated so `/docs` explains the sidebar token UI, and `CSV_RESPONSE_DOC`
  is typed as `dict[int | str, dict[str, Any]]` for mypy;
* GitHub Actions run `52916032532` (commit `23ced8d`): all six jobs green (Python 3.11/3.12
  on Ubuntu and Windows, Web UI, Docker build with Trivy + Compose smoke test +
  Chromium/Firefox e2e against the Compose stack), Dependency review skipped on push. This
  pass addresses the earlier "not changed" notes for the auth and breakdown passes below
  (the UI now has a token prompt, policy selector, breakdown view and fetch form).

### v0.2 optional API authentication pass (2026-12-30)

Implemented opt-in shared bearer-token authentication (`TRACECARBON_API_TOKEN` or
`create_app(api_token=...)`, `tracecarbon.api.auth`, ADR-017) for `/api`, `/api/*`, `/v1`
and `/v1/*`, plus Compose/Collector/feeder/health-check forwarding. Executed:

* full suite: **276 passed**, **96.02 %** coverage (`pytest -q --cov=tracecarbon`); 25 new
  tests in `tests/test_auth.py`;
* `ruff check`, `ruff format --check` (`43 files already formatted`) and `mypy` clean across
  the same paths as CI;
* new tests cover: auth disabled when unset/empty (and explicit `api_token=""`), token
  validation (minimum 16 chars, printable ASCII only, no whitespace/control characters),
  explicit argument precedence over the environment, `Bearer`/`bearer`/`BEARER` parsing with
  extra spaces and rejection of other schemes, embedded-newline rejection, constant-time
  comparison helper, missing/wrong/malformed tokens → identical `401` JSON with
  `WWW-Authenticate: Bearer realm="TraceCarbon"` plus security headers on `/api/*` and
  `/v1/traces` (nothing stored, unknown `/api/*` paths return `401` before routing), valid
  token access to health, OTLP protobuf ingestion, allocation breakdown and policy routes,
  POST routes (with the route's own 422 only after auth), public `/`, `/docs`, `/redoc` and
  `/openapi.json` (with `BearerAuth` scheme and top-level security only when enabled, never
  containing the token), invalid configuration raising `ValueError` before creating the
  database, and `tracecarbon serve` printing an error without the token value and exiting 2;
* manual smoke test on a fresh database on port 8433 (the demo on 8420 was untouched):
  missing token `401`, wrong token `401` (with `WWW-Authenticate: Bearer realm="TraceCarbon"`,
  `nosniff`, `Cache-Control: no-store`), correct token `200`, `/docs` `200`, and the startup
  banner reports that bearer-token authentication is enabled without printing the token;
* GitHub Actions run `52714256098` (commit `2d22409`): all six jobs green, Dependency review
  skipped on push;
* not changed at that pass: the React UI had no token prompt then, so its API calls received
  `401` in token mode unless a reverse proxy injected the header; the later sidebar token
  control (ADR-019) supersedes this and unauthenticated mode is unchanged.

### v0.2 multi-window allocation breakdown pass (2026-12-30)

Implemented the read-only per-service breakdown across observation windows
(`service.allocation_by_service`, `GET /api/v1/allocations/by-service`, `tracecarbon
allocations`) and SQLite migration v2 with the current-state `allocation_unattributed`
table. Executed:

* full suite: **251 passed**, **95.72 %** coverage (`pytest -q --cov=tracecarbon`);
* `ruff check`, `ruff format --check` (`41 files already formatted`) and `mypy` clean across
  the same paths as CI;
* new tests cover: two consecutive observation windows for two services sharing a
  container (per-service/window sums, shares of observation energy, unattributed energy
  staying at the observation level, observation evidence class kept distinct from
  `allocated`); mixed policies after a windowed policy rerun (one service row per policy,
  no cross-policy totals, policy filter isolation, full rerun replacing all current shares
  and unattributed slices); overlapping/skipped and never-allocated observations listed
  explicitly under `unallocated_observations` while zero-energy and carbon observations
  are not; window/service/policy filters, empty windows and 422s for unknown policy,
  inverted range and bad timestamps; v1 → v2 migration backfilling the current unattributed
  slice from stored run payloads; rerun leaving no stale unattributed slice; API route
  and CLI `allocations` output/filters/exit codes;
* not changed: the React UI does not consume the breakdown endpoint or expose policy
  selection; the older `allocation_summary` endpoint is unchanged (its sampled policy
  field remains a known limitation — use `/allocations/by-service` or `?policy=`).

### v0.2 allocation policies pass (2026-12-30)

Implemented the versioned policy registry in `allocation.py` and added
`cpu-time-weighted/v1` alongside the unchanged default `concurrent-equal-share/v1`
(see [TECHNICAL_DECISIONS.md](TECHNICAL_DECISIONS.md) ADR-015 and
[MEASUREMENT_AND_ATTRIBUTION.md](MEASUREMENT_AND_ATTRIBUTION.md) §4). Executed:

* full suite: **241 passed**, **95.61 %** coverage (`pytest -q --cov=tracecarbon`);
* `ruff check`, `ruff format --check` and `mypy` clean across the same paths as CI;
* new tests cover: registry metadata and default ordering; weighted split arithmetic
  with `tracecarbon.cpu_time_ms` and with the documented duration proxy; fallback for
  zero, negative, string, boolean, `NaN`, `Inf` and `None` attribute values; identical
  results to equal share when durations are equal; conservation and determinism for both
  policies across overlapping spans; unknown policy rejection; `policy_parameters`
  recorded on run and records; legacy payloads without `policy_parameters` still
  validating; switching policies in storage leaving no double-counted shares and runs as
  append-only history; CLI `allocate --policy` (exit 2 and no stdout on unknown policy);
  API `GET /api/v1/allocation-policies`, `policy` query filter and `POST
  /api/v1/allocations/run` with `{"policy": "cpu-time-weighted/v1"}` (the seeded demo's
  806 allocation records were replaced by the weighted run's records; the allocation
  total stayed equal because both policies conserve the same observation energy).
* Not changed: the React UI still runs the default policy from the Trace detail page and
  has no policy selector; its text names `concurrent-equal-share/v1` when describing the
  default. Adding a UI selector is a follow-up, not claimed here.

### Browser e2e pass: Chromium and Firefox, local and in CI (2026-12-29)

`apps/web/e2e/ui-check.mjs` no longer assumes a local Edge/Chrome install. It now:

* accepts `TRACECARBON_BROWSERS` (comma-separated `chromium`, `firefox`, `edge`, `chrome`),
  launches Playwright's bundled Chromium or Firefox, or a local executable for
  `edge`/`chrome`; when unset it keeps the old behaviour (local Edge/Chrome if found,
  otherwise Playwright's bundled Chromium);
* prefixes screenshots and failure labels with the browser name when `TRACECARBON_BROWSERS`
  is set, so engines never overwrite each other's output (the default local run still
  writes the unprefixed `desktop-*`/`mobile-*` screenshots in `docs/screenshots/`);
* ignores Firefox's `NS_BINDING_ABORTED` for requests cancelled by fast navigation,
  alongside Chromium's `net::ERR_ABORTED` (the first Firefox run failed with exactly two
  such console entries; no functional check failed).

Local verification (Windows, temp database `e2e.db` seeded with the synthetic demo, fresh
server on port 8422 so the running demo on 8420 was not touched):

* `TRACECARBON_BROWSERS=chromium,firefox npm run test:e2e` — exit 0 with Playwright
  Chromium (Chrome Headless Shell 161.0.8219.4) and Firefox 162.0.1; 44 screenshots in a
  temp directory; *"routes rendered, interactions worked, no console errors, no
  serious/critical axe violations."*
* default mode with no `TRACECARBON_BROWSERS` — exit 0 on Microsoft Edge, 22 unprefixed
  screenshots, confirming the backwards-compatible local path.
* web lint, typecheck and Vitest (14 passed) re-run clean after the script change.

CI verification (run `52498285690`, commit `a8fd08e`, `ubuntu-latest` `Docker build` job):
Node 22 set up with npm cache; after the Compose smoke assertions and while the stack was
still running on `127.0.0.1:8420`, the job ran `npm ci`, `npx playwright install --with-deps
chromium firefox` (Chrome for Testing 161.0.8219.4, Chrome Headless Shell 161.0.8219.4,
Firefox 162.0.1), and `npm run test:e2e` with
`TRACECARBON_BROWSERS=chromium,firefox` and
`TRACECARBON_SCREENSHOT_DIR=${{ github.workspace }}/e2e-artifacts/screenshots`. The log
shows both browsers launched (`Browsers: chromium (Playwright bundled), firefox (Playwright
bundled)`), the same passing verdict, and the 44 screenshots uploaded as the
`e2e-screenshots` artifact (18,139,483 bytes, artifact ID `18135930137`) before the
`if: always()` teardown. All six jobs in the run were green; Dependency review was skipped
on push as expected.

### Compose smoke test on GitHub Actions (2026-12-29)

The `docker` job in `.github/workflows/ci.yml` now runs, after the image build, Trivy scan
and `docker compose config --quiet`:

1. `docker compose up -d --build` (the tracecarbon image rebuild hits the layer cache; the
   demo-service image is built);
2. `docker wait` on the `demo-measurements` container, with logs dumped if it exits
   non-zero;
3. a Python assertion script against `http://127.0.0.1:8420`: health status `ok`,
   `spans >= 20`, `observations >= 30` (raised from 18 when the feeder began importing the
   12-observation Scaphandre snapshot), `allocations >= 20`, `sci_reports >= 1`, at least
   4 `checkout-demo` traces, and at least one complete SCI report;
4. Node 22 + `npm ci` + `npx playwright install --with-deps chromium firefox` +
   `npm run test:e2e` with `TRACECARBON_BROWSERS=chromium,firefox` against
   `http://127.0.0.1:8420`, with the screenshots uploaded as the `e2e-screenshots` artifact
   (`if: always()`, `if-no-files-found: ignore`);
5. `docker compose down -v --remove-orphans` in an `if: always()` step.

Result on run `52471234247` (commit `b8d7887`, `ubuntu-latest` runner; step log):

* feeder exit code 0; imported snapshots CodeCarbon 1, PowerJoular 10, Kepler 2, generic 3;
  4 `checkout-demo` traces through the real Collector; current-window synthetic observation
  inserted 2;
* allocation run `alr_f362931ddfce4d09`: **6 of 18 observations**, **20 spans**,
  **50.250 J allocated**, **11,009.750 J unattributed**, conservation ratio 0.0045;
* synthetic SCI report `sci_0d781e1d2eff486c`: `complete`, `62.5 gCO2e per synthetic
  checkout request` (R = 4);
* `health: ok {'schema_version': 1, 'spans': 20, 'observations': 18, 'allocations': 20,
  'sci_reports': 1, 'db_path': '/data/tracecarbon.db'}`;
* `smoke ok: traces=4 sci=62.5 gCO2e per synthetic checkout request`.

The preceding run `52470483565` (commit `4775d77`) also passed the smoke test
(allocation run `alr_632bbb80a32b4518`, 50.103 J allocated). The feeder's wait-for-all-spans
fix was added after a local run showed the allocation could see fewer than 20 spans.

Result on run `52474826502` (commit `83ebc89`, first run with the Scaphandre adapter; step
log):

* feeder exit code 0; imported snapshots CodeCarbon 1, PowerJoular 10, Kepler 2,
  **Scaphandre 12**, generic 3; 4 `checkout-demo` traces (20 spans) through the real
  Collector; current-window synthetic observation inserted 2;
* allocation run `alr_b1ef8fdcaab94eeb`: `observations=15/30 allocated`, **20 spans**,
  **50.205 J allocated**, **12,499.795 J unattributed**, conservation ratio 0.0040;
* synthetic SCI report `sci_6646eb4f286d4bec`: `complete`, `62.5 gCO2e per synthetic
  checkout request` (R = 4);
* `health: ok {'schema_version': 1, 'spans': 20, 'observations': 30, 'allocations': 20,
  'sci_reports': 1, 'db_path': '/data/tracecarbon.db'}`;
* `smoke ok: traces=4 sci=62.5 gCO2e per synthetic checkout request`.

## 4. Test coverage summary

| Area | Where | What it covers |
|---|---|---|
| Units, schemas, evidence classes | `tests/` | Unit conversion factors, evidence-class derivation matrix, schema validation, request/response models |
| OTLP decoding and redaction | `tests/` | Protobuf and JSON OTLP traces, gzip `Content-Encoding` and bounded decompression, hex ID normalisation, allow-list and sensitive-key dropping, configurable literal redaction patterns and extra span allow-list keys via environment, truncation, malformed input |
| Correlation | `tests/` | Tier precedence, strict container scoping, host-conflict refusal, ambiguous (incl. conflicting-target) and unmatched cases |
| Allocation | `tests/` | Half-open windows, uniform power, equal share, versioned policy registry, `cpu-time-weighted/v1` attribute/proxy weights and fallback validation, parameter recording, cross-policy replacement without double counting, legacy payloads, overlapping-window skip, stronger-tier precedence, conservation identity for both policies, quality cap, determinism, recomputation |
| SCI | `tests/` | Formula, unit normalisation, incomplete inputs with no result, evidence warnings, report hash, Markdown export, API validation |
| Storage and service layer | `tests/` | Migrations (v1→v3 incl. allocation-history backfill), idempotent import, append-only allocation history with per-run isolation and idempotent re-insert, pagination/filter edges, empty database, series coverage gaps (merging half-open windows, truncation), correlated-trace projection |
| Compose / CI smoke | `.github/workflows/ci.yml` | Build, Trivy scan, compose config, full Compose stack on the runner (feeder exit 0, health counts, 4 live traces, complete synthetic SCI report), teardown |
| Adapters | `tests/` | CodeCarbon CSV, PowerJoular system/process CSV (incl. `-1.0000` sentinel skipping, all-sentinel refusal, other negatives rejected), Kepler Prometheus deltas and zone selection (plus one-pass escape round-trip), Scaphandre timestamped Prometheus snapshots (host counter/gauge `measured`, process gauge `estimated`, metric filter/`all`, untimestamped and malformed input rejected, label identity mapping, `cmdline`/credential-like label redaction), Scaphandre JSON exporter report arrays (host `measured` power, consumers `estimated` process power, container/pid identity mapping and option overrides, metric filter, duplicate/non-increasing/gap handling, malformed shape and incomplete-array rejection, `cmdline` always redacted), generic JSON, synthetic fixture, planned adapters rejected, every available adapter's `sample_command` imports with its own id, `utc_offset` validation and its effect on naive CodeCarbon/PowerJoular/generic-JSON timestamps (explicit offsets and Unix epochs unchanged) |
| Prometheus fetchers | `tests/test_fetch.py` | Kepler: step/duration and URL validation without network; stub `/api/v1/query_range` request shape and matrix rendering; NaN/Inf skipping; labels with quotes/backslashes/newlines round-trip through the Kepler parser; HTTP error, Prometheus error, invalid JSON, non-matrix, size cap, timeout, dropped connection, refused redirect; deterministic provenance in `raw_reference.extra` and idempotent re-fetch; `--out` / `--no-import` and re-import of the saved snapshot; CLI exit codes and API `200`/`422`/`502` paths. Scaphandre: only three supported metrics accepted (invalid, `all`, `*`, Kepler names rejected before network); one query for one metric with no zone; gauge/counter `# TYPE`; process metric `estimated` with cmdline redacted; missing host identity refused; upstream/redirect/size/timeout errors; provenance merge and idempotent re-fetch; CLI and API paths |
| CSV export | `tests/test_export.py` | Fixed column order for the three separate kinds, CSV quoting of commas/quotes/newlines/non-ASCII/JSON, header-only empty exports, deterministic ordering, allocation join with policy/weight source, current-state policy isolation, per-run archived-share and payload-unattributed exports kept separate across reruns with filter validation and header-only missing archives, run detail/pagination, unknown policy/enum 422 and unknown run 404/exit 2, window/source/service/type filters, inverted window, API headers/401/OpenAPI, CLI stdout/file/`-`/errors |
| Retention | `tests/test_retention.py` | `parse_duration` units and rejections incl. overflow, `cutoff_from_now` naive/aware, strict-age boundary, dry-run counts equal actual, orphan cleanup, per-table deletion incl. runs/reports/attributed/unattributed/allocation history (old/missing observation or old/missing run), transactional idempotence, empty DB, `--vacuum`, CLI dry-run/real and exit-2 paths |
| API | `tests/test_api.py`, `tests/test_fetch.py`, `tests/test_auth.py`, `tests/test_export.py` | All `/api/v1/*` routes incl. single-allocation lookup, 404/413/422 paths, CSP header on API/UI and its absence on `/docs`, import size limit, `utc_offset` form field and 422 on invalid offsets, Scaphandre import evidence split and untimestamped rejection, `POST /api/v1/fetch/kepler` and `POST /api/v1/fetch/scaphandre` success/validation/upstream/parser error mapping, OTLP endpoint, measurement detail coverage/correlation, optional bearer auth (incl. both fetch routes), export CSV routes |
| CLI | `tests/test_cli.py`, `tests/test_fetch.py`, `tests/test_export.py`, `tests/test_retention.py` | Seed, import (file and stdin), `TRACECARBON_MAX_IMPORT_BYTES` enforcement (exit 2), `fetch kepler` and `fetch scaphandre` (import, `--out`, `--no-import`, error exits), correlate, allocate, allocations, SCI, status, serve, export CSV incl. `--run-id` success/unknown exit 2, prune with dry-run/vacuum |
| Web unit tests | `apps/web` (Vitest) | Formatting helpers, API client, component behaviour, coverage-gap notice and correlated-trace link; policy selector request/notice, mixed-policy breakdown and filter validation, Kepler fetch success/failure, Scaphandre form switch/validation/process metric/upstream failure, bearer header injection/refetch, token validation, 401 prompt and recovery |
| UI e2e | `apps/web/e2e/ui-check.mjs` | Routes, interactions, synthetic labels, console errors, axe accessibility at desktop and mobile widths |

All automated fixtures are deterministic and synthetic; no test touches live hardware, a
grid API or the network. The separate manual runs against real CodeCarbon, PowerJoular and
Prometheus are recorded in §3 and are not part of the automated suite.

## 5. What was not executed

* **Live Kepler exporter / Scaphandre.** Neither could run on this machine: Docker Desktop's
  WSL2 kernel has no `/sys/class/powercap` (Scaphandre 1.0.2 panicked with "Couldn't find
  intel_rapl modules") and no `/proc/sys/kernel/btf/vmlinux` (Kepler needs eBPF/BTF). Their
  adapters are still verified against format-faithful synthetic snapshots only, not against
  their live output. The Kepler and Scaphandre *fetchers* were run against a real Prometheus
  3.17.0 server serving synthetic test series (§3), not against the exporters themselves,
  and neither fetch route is exercised in the Compose stack.
* **WebKit/Safari.** Browser checks now run on Microsoft Edge, Playwright Chromium and
  Playwright Firefox (locally and in CI against the Compose stack), but Safari/WebKit is not
  exercised.
* **Seeded-demo browser e2e in CI.** The CI browser run targets the Compose stack populated
  by the feeder (including its synthetic SCI report), not the `demo seed` database; the
  seeded-demo run is verified locally on Edge, Chromium and Firefox.
* **Non-Linux Docker hosts / other architectures.** Compose runs on the GitHub
  `ubuntu-latest` runner (amd64) and on Windows Docker Desktop; arm64 was not exercised.
* **Other measurement tools.** No Green Metrics Tool or Spanergy instance was run (adapters
  are planned, not implemented). Real CodeCarbon 3.3.3 and PowerJoular 2.0.0 output was
  imported, but PowerJoular was exercised only on Windows and CodeCarbon only in `process`
  tracking mode.

## 6. Definition-of-done checklist (from the build brief)

| Criterion | Status | Notes |
|---|---|---|
| Research documented with primary sources and checked dates | Met | [RESEARCH.md](RESEARCH.md), checked 2026-12-27 |
| Competitor overlap and differentiation documented honestly | Met | [COMPETITOR_ANALYSIS.md](COMPETITOR_ANALYSIS.md), [PRODUCT_DIFFERENTIATION.md](PRODUCT_DIFFERENTIATION.md) |
| Current SCI and OTel specifications verified | Met | SCI v1.1.0 / ISO/IEC 21031:2024 reference / `sci-otel` Pre-Draft status recorded in [STANDARDS_AND_COMPATIBILITY.md](STANDARDS_AND_COMPATIBILITY.md) |
| Local demo startable from a clean checkout with documented commands | Met | CI checks out a clean clone on Ubuntu and Windows and runs the suite; the Compose smoke test starts the documented stack from that checkout; wheel also installed in a fresh venv and served locally |
| Sample service emits real OpenTelemetry traces | Met | `apps/demo-service` with OTel SDK 1.46.2; real OTLP/HTTP traces observed (5 spans per checkout) |
| Verified measurement source or documented import adapter supplies observations | Met (partly real) | Six working adapters. Real CodeCarbon 3.3.3 `emissions.csv` and PowerJoular 2.0.0 Windows CSV (system and process) were imported, exposing and fixing a CodeCarbon timezone trap (`--utc-offset`) and PowerJoular `-1.0000` sentinel rows; the Kepler fetcher ran against a real Prometheus 3.17.0. Scaphandre and a live Kepler exporter could not run on this host (no RAPL/powercap/BTF); their formats are still verified against format-faithful snapshots only |
| Trace-to-measurement correlation works on the demo | Met | Seeded demo and live feeder run both correlated spans to container/host-scoped observations |
| At least one allocation policy implemented, explained, tested | Met | Two versioned policies: `concurrent-equal-share/v1` (default) and `cpu-time-weighted/v1`, with conservation, parameters, assumptions and limitations in [MEASUREMENT_AND_ATTRIBUTION.md](MEASUREMENT_AND_ATTRIBUTION.md); registry listed via API and CLI |
| Raw measurements, estimates, allocations, SCI results visibly distinguished | Met | Evidence classes, badges, labels, UI pages, CSV/Markdown exports |
| Provenance, units, source, time window, limitations exposed | Met | On observations, allocations and SCI reports (UI, API, CLI) |
| SCI calculations validate inputs and do not fabricate missing values | Met | Incomplete requests return `result: null` and `missing_inputs` |
| API and UI work end to end | Met | Browser e2e against the served build |
| Unit, integration, UI tests pass | Met | 341 Python (96.09 % coverage), 24 Vitest, e2e passed on the seeded demo and on a fresh feeder-populated database (Edge, Playwright Chromium and Playwright Firefox locally); CI green on 4 Python jobs, the Compose smoke test and browser e2e (Chromium + Firefox) against the Compose stack on GitHub (latest run recorded in the CI table in §3; earlier `52714256098`, commit `2d22409`; browser e2e first on `52498285690`) |
| Security and privacy docs present | Met | [SECURITY.md](../SECURITY.md), [docs/SECURITY.md](SECURITY.md); includes retention/deletion, redaction configuration and least-privilege notes for measurement agents |
| Configurable redaction of sensitive span/resource attributes | Met | `TRACECARBON_REDACT_PATTERNS`, `TRACECARBON_EXTRA_SPAN_ATTRIBUTES`, `TRACECARBON_STORE_ALL_ATTRIBUTES` tested; changes apply at restart, not retroactively |
| Dependency and container image scanning configured in CI | Met | `pip-audit` and `npm audit` run in CI; Trivy image scan of `tracecarbon:ci` runs in CI (green) and locally (0 fixable CRITICAL/HIGH); Dependency review ran green on PRs #9 and #10. Dependabot alerts and security updates are enabled on the repository |
| README and contribution docs usable by a first-time contributor | Met | README rewritten against the real commands, including `--utc-offset`; [CONTRIBUTING.md](../CONTRIBUTING.md) |
| CI passes on a clean checkout | Met | CI runs on `main` green including the Compose smoke test (latest recorded in the CI table in §3; earlier `52714256098`, commit `2d22409`; Compose smoke still asserts `observations >= 30`); PR runs #9–#12 green; release workflow `52469348969` built and published the `v0.1.0` pre-release |

## 7. Known limitations and open risks

1. **Browser e2e excludes WebKit/Safari.** CI runs the Playwright + axe check against the
   Compose stack in Chromium and Firefox and uploads screenshots; local runs cover Edge,
   Chromium and Firefox. Safari/WebKit is not tested, and the CI browser run depends on
   downloading Playwright browsers from Playwright's CDN on each run (not cached in CI).
2. **Demo-service version pin.** The `telemetry` argument is a FastAPI 0.168+ feature. The
   requirements file pins the lower bound; the local run used FastAPI 0.168.5, and the
   Compose build resolved the same minimum-range requirement successfully on the pass
   date.
3. **Authentication is opt-in, single-token only; no TLS.** Local-first by default.
   `TRACECARBON_API_TOKEN` gates `/api/*` and `/v1/*` but has no users, roles, expiry,
   revocation list or audit log. The bundled UI does have a sidebar token control (memory
   + tab `sessionStorage`, bearer header injection, 401 prompt), but the token is readable
   by same-page scripts and `/docs` has no login; exposing the API still requires TLS and an
   authenticating reverse proxy. `/docs`, `/redoc` and `/openapi.json` are exempt from CSP.
4. **CSP allows inline styles.** Required by the current React inline `style` usage.
5. **Correlation and allocation are energy/time models over trace timing and resource
   identity.** They do not measure per-span hardware energy; GPU, memory, embodied hardware
   and network energy are not modelled. Embodied carbon enters only through explicit SCI
   inputs (`M`).
6. **`generic-json` and SCI inputs trust declarations.** TraceCarbon validates shape and
   labels; it cannot verify that a declared method or evidence class is truthful.
7. **Example timestamps are fixed at 2026-03-01.** Static example snapshots only correlate
   with traces from that window; the live Compose feeder adds a current-window synthetic
   observation to demonstrate coverage. This is intended and documented.
8. **Measurement adapters use Prometheus text snapshots and stay network-free.** A Kepler
   snapshot can now be fetched from a Prometheus-compatible endpoint by the separate
   `tracecarbon fetch kepler` command or `POST /api/v1/fetch/kepler`; the fetcher is verified
   against unit stubs and was exercised against a real Prometheus 3.17.0 with a test
   exporter, but not against a live Kepler exporter/Kepler deployment (Kepler needs a Linux
   host with RAPL/powercap and eBPF/BTF), and it deliberately fetches one explicit metric
   and zone over one range. Scaphandre's own
   `/metrics` exporter writes no sample timestamps (verified in the v1.0.3 source), so the
   adapter only accepts Prometheus-stored/exported samples with explicit timestamps and
   refuses untimestamped scrapes with an explanation. Scaphandre's JSON exporter output is
   imported by `tracecarbon import scaphandre-json` (complete JSON report array; host
   measured power, top consumers estimated power, `cmdline` always redacted), and a
   one-metric live fetch is available as `tracecarbon fetch scaphandre` /
   `POST /api/v1/fetch/scaphandre` (host power default, host energy counter, or process
   power gauge; one bounded `query_range` request, no implicit fan-out or zone; verified
   against a synthetic series on a real Prometheus 3.17.0, not a live Scaphandre exporter).
   Per-process Scaphandre power is Scaphandre's CPU-usage-share
   estimate and is stored as `estimated` (`modeled_estimate`, quality `low`), not as a
   direct measurement. Green Metrics Tool and Spanergy adapters are listed as `planned`
   with no parser.
   **Fetch SSRF boundary:** `POST /api/v1/fetch/kepler` and
   `POST /api/v1/fetch/scaphandre` make the TraceCarbon process issue an HTTP GET to a
   caller-supplied URL. They are covered by `TRACECARBON_API_TOKEN` when auth
   is enabled, but without that token anyone who can reach the API can ask it to probe
   internal HTTP hosts. Keep the default `127.0.0.1` bind, enable the token and/or restrict
   the routes at a reverse proxy for shared deployments, and do not expose them to
   untrusted networks. Only `http`/`https` URLs are accepted; credentials in
   URLs, redirects, query strings on the base URL, responses over `TRACECARBON_MAX_IMPORT_BYTES`
   (default 25 MiB) and fetch durations over 60 s are refused. Private-address blocking is
   deliberately not applied because local Prometheus endpoints are the primary use case.
9. **GSF SCI-for-OpenTelemetry semantic conventions are Pre-Draft** and were deliberately
   not adopted as a wire contract (ADR-012); adopting them later may change attribute names.
10. **SQLite single-writer.** Suitable for local and small-team ledgers; concurrent writers
    are serialised by SQLite and WAL settings.
11. **Windows console encoding.** Some UTF-8 symbols can render oddly in legacy PowerShell
    consoles; files themselves are UTF-8.
12. **Coverage gaps are bounded by what is stored.** `coverage` on a measurement detail only
    reports missing intervals *between* stored windows of the same source, type and exact
    target. Nothing is claimed before the first or after the last stored window, so "no
    internal gaps" is not proof that energy was zero or that collection was complete.
13. **Retention is explicit CLI tooling, not automatic.** `tracecarbon prune --older-than
    DURATION` deletes rows strictly older than the cutoff (one transaction, per-table counts,
    dry-run, optional `--vacuum`) and cleans orphaned allocation/unattributed rows, but
    there is no scheduler, server-side retention policy, HTTP delete route or per-trace
    delete, and no soft delete. SQLite `DELETE` does not overwrite freed pages; `--vacuum`
    is not a forensic guarantee, and backups/WAL/SHM/volume copies are outside the command.
    Stored rows are not retroactively redacted when redaction settings change.
14. **Measurement-detail correlation is derived on read.** `correlation` lists spans that
    match under the current stored data (up to 20 traces, with ambiguous candidates counted
    separately). It is not stored evidence and changes as new spans or observations arrive.
15. **The Compose feeder's SCI report is illustrative only.** It exists so the SCI screen
    has content on a bare Compose database; every input is a labelled synthetic fixture.
16. **Timezone-less source timestamps need `utc_offset` when the producing host is not on
    UTC.** CodeCarbon 3.3.3 writes local wall-clock time with no offset (verified in a real
    run: an IST host's `16:12:02` row was 5 h 30 min ahead of the actual run until imported
    with `--utc-offset +05:30`). TraceCarbon never guesses the producing host's timezone:
    the default stays UTC, and operators pass `--utc-offset` / `utc_offset` (or export
    with explicit offsets). PowerJoular 2.0.0's Unix-epoch timestamps are unaffected.
17. **`cpu-time-weighted/v1` is a model, not a measurement.** A span's weight is the
    self-reported `tracecarbon.cpu_time_ms` attribute when it is a positive finite number,
    otherwise its wall-clock duration as a documented CPU-time proxy. The attribute may be
    missing, coarse or wrong, and duration includes waiting and I/O. Weights only divide an
    observation's slice energy proportionally; they are not energy and are not comparable
    across observations or runs. A full allocation run leaves every stored share from the
    selected policy; a windowed run replaces only the observations it touches, so untouched
    observations can keep shares from an earlier run or policy (records carry their own
    policy; filter with `GET /api/v1/allocations?policy=<id>`). Earlier runs remain in run
    history. The trace detail UI has a policy selector backed by
    `GET /api/v1/allocation-policies`; the Services page shows the read-only breakdown with
    policy totals kept separate and an explicit mixed-policy notice.
18. **Allocation summaries are current-state policy results, not historical series or
    measurements.** `GET /api/v1/allocations/by-service` and `tracecarbon allocations`
    group the current stored shares by `(service, policy)` and observation window and read
    unattributed energy from the current-state `allocation_unattributed` table (migration
    v2). They never sum across policies or observation windows; per-policy totals are
    reported separately and `mixed_policies` flags partial reruns. A `start`/`end` range
    selects overlapping observation windows and reports each window's full bounds.
    Unattributed energy stays at the observation level (`unattributed[].service_name` is
    only the target's label), and allocatable observations with no current allocation
    appear under `unallocated_observations`. The older `allocation_summary` endpoint is
    unchanged and still samples one record's policy. The Services page renders this
    breakdown, and the CSV exports expose the same current state as three separate files
    (observations, allocations, unattributed) by default. One archived run can be read
    with `GET /api/v1/allocations/runs/{run_id}` or exported with `--run-id` / `?run_id=`
    (shares from `allocation_history`, migration v3; unattributed slices from the run
    payload), but there is still no cross-run time-series export, and exports never sum
    across runs, policies or windows. Pre-v3 runs whose shares were overwritten before the
    archive migration have no archived shares (their payload and unattributed slices
    remain); there is no web UI for run history yet.

## 8. Roadmap (based on validated gaps)

* **Done since v0.1.0:** Compose smoke test in CI; synthetic SCI report in the Compose
  feeder; race-free feeder that waits for all spans; browser e2e verified on a fresh
  feeder-populated database; `scaphandre-prometheus` adapter for timestamped Prometheus
  text snapshots with a synthetic fixture and feeder integration; Kepler HTTP snapshot
  fetcher (CLI + API) reusing the Kepler parser with provenance in `raw_reference.extra`;
  browser e2e broadened to Playwright Chromium and Firefox and run in CI against the live
  Compose stack (screenshots uploaded as an artifact); real-world validation against
  CodeCarbon 3.3.3, PowerJoular 2.0.0 and Prometheus 3.17.0 with fixes for PowerJoular
  `-1.0000` sentinel rows and the new `--utc-offset` / `utc_offset` option for timezone-less
  timestamps; versioned allocation policy registry (`concurrent-equal-share/v1` default
  unchanged, new `cpu-time-weighted/v1` with recorded `policy_parameters` and
  `span_weight`/`span_weight_source`), `GET /api/v1/allocation-policies`, `--policy` on
  `tracecarbon allocate`, policy filter on `GET /api/v1/allocations`, and single-current-
  share replacement across policies without double counting; read-only per-service
  multi-window allocation breakdown (`tracecarbon allocations`,
  `GET /api/v1/allocations/by-service`) with policy-aware totals, unattributed energy,
  unallocated observations, migration v2 (`allocation_unattributed`) and ADR-016;
  optional single-token bearer authentication for `/api/*` and `/v1/*`
  (`TRACECARBON_API_TOKEN`, constant-time comparison, OpenAPI `BearerAuth`, Compose
  Collector/feeder/health-check forwards, ADR-017); deterministic CSV exports of
  observations, current allocations and unattributed slices (CLI + API, ADR-018); operator
  retention via `tracecarbon prune --older-than` (dry-run, strict cutoff, orphan cleanup,
  optional `--vacuum`, ADR-018); web UI sidebar API token control (memory +
  `sessionStorage`, bearer injection, 401 prompt, refetch on change, ADR-019), trace
  allocation-policy selector, Services by-service/multi-window breakdown view with
  mixed-policy warning, Integrations explicit Kepler fetch form, dynamic Overview policy
  copy; `scaphandre-json` adapter for the Scaphandre JSON exporter report array (host
  measured power, top consumers estimated power, cmdline redaction, synthetic fixture);
  Scaphandre live Prometheus query (`tracecarbon fetch scaphandre`,
  `POST /api/v1/fetch/scaphandre`, one explicit metric per request, Integrations form
  switch, ADR-020); append-only per-run allocation history (`allocation_history`,
  migration v3, ADR-021), `GET /api/v1/allocations/runs/{run_id}` and per-run CSV exports
  (`--run-id` / `?run_id=`).
* **Now (v0.2):** harden and document the v0.2 line from real usage; optional WebKit/Safari
  browser coverage; validate Scaphandre/Kepler adapters against live output on a Linux host
  with RAPL/powercap and BTF.
* **Next:** decide whether a scheduled retention wrapper or web UI for allocation run
  history is needed; otherwise keep improving verification against real measurement tools.
* **Later:** adopt GSF SCI-for-OTel conventions if and when they reach a stable status;
  support Collector-side sampling/provenance notes; optional cloud-bill reconciliation
  import kept separate from measurement evidence.

## 9. Next concrete task

The v0.2 CSV export, retention, web UI and Scaphandre JSON exporter items are complete:
deterministic CSV exports (`tracecarbon.export`, `tracecarbon export
{observations,allocations,unattributed}`, `GET /api/v1/export/*`, ADR-018); operator
retention (`tracecarbon.retention`, `Database.prune`, `tracecarbon prune --older-than
DURATION [--now] [--dry-run] [--vacuum]`, ADR-018); the web UI gaps (sidebar API token
control with memory + `sessionStorage`, bearer header injection, 401 prompt and
refetch-on-change, ADR-019; trace allocation-policy selector; Services read-only
by-service/multi-window breakdown with policy separation, unattributed and unallocated
tables; Integrations Kepler fetch form and Scaphandre fetch form; dynamic Overview policy
copy); the `scaphandre-json` adapter for Scaphandre v1.0.3's JSON exporter report array;
and Scaphandre live Prometheus fetching (`tracecarbon fetch scaphandre`,
`POST /api/v1/fetch/scaphandre`, one selected metric per request). The allocation-history
pass adds append-only per-run shares (migration v3), `GET /api/v1/allocations/runs/{run_id}`
and per-run CSV exports (`--run-id` / `?run_id=`). All are covered by tests (341 Python,
24 Vitest), the CHANGELOG entry above and the CI run recorded in §3.

Remaining work is verification and optional follow-ups, not promised features: run the
Scaphandre adapters and Kepler exporter against a real Linux host with RAPL/powercap and
BTF (blocked on this WSL2 machine); optional WebKit/Safari browser coverage; decide whether
a scheduled retention wrapper or web UI for allocation run history is worth adding.
Documentation-only updates are not a task; each change ships with tests, an updated
CHANGELOG entry and a green CI run recorded here.

## 10. v0.2.0 distribution and release-readiness pass (2027-01-01)

This pass implements the open-source readiness and discoverability audit findings so the
project is installable and understandable without reading the repository depth-first.

Implemented:

* Distribution renamed to `tracecarbon-otel` at version `0.2.0` (import package and CLI
  remain `tracecarbon`; the plain `tracecarbon` name on PyPI is an unrelated project).
  `ENGINE_VERSION`, `apps/web/package.json` and the UI fallback version match. Project URLs
  and classifiers added to `pyproject.toml`.
* The release workflow builds `apps/web`, copies the build into the ignored
  `packages/tracecarbon/src/tracecarbon/webui`, builds the wheel and sdist, and asserts
  the wheel contains `tracecarbon/webui/index.html`. `tracecarbon serve` prefers a local
  `apps/web/dist` and otherwise serves the bundled UI.
* Release workflow publishes `ghcr.io/gaurav09x/tracecarbon` (`<version>`, `sha-<short>`,
  `latest`), publishes a non-draft, latest GitHub release, and publishes to PyPI through
  an opt-in trusted-publishing job (`vars.PYPI_PUBLISH_ENABLED == 'true'`, environment
  `pypi`, OIDC `id-token: write`, no stored token), enabled for v0.2.0 after the one-time
  pending-publisher setup documented in `docs/RELEASE.md`.
* Discoverability: standalone GitHub Pages landing page (`docs/index.html`,
  `docs/.nojekyll`) with the release-wheel and GHCR instructions, honest verified/open
  lists and contribution paths; `docs/RELEASE.md`; `docs/OUTREACH.md`; POSIX setup
  commands in `docs/DEVELOPMENT.md` and `CONTRIBUTING.md`; corrected issue-template URLs
  for this repository; stale "UI has no token prompt" statements in `docs/PROJECT_STATUS.md`
  and `.env.example` corrected; broken `docs/SECURITY.md` link in this file fixed.
* Tests added: packaging/version/URL/issue-template metadata checks, broken relative
  Markdown link check across root and `docs/` Markdown, landing-page asset check, and CLI
  bundled-UI fallback resolution tests.

Local commands executed on 2027-01-01 (Windows, Python 3.11.9, Node 26.13.0):

| Command | Result |
|---|---|
| `python -m pytest -q --cov=tracecarbon --cov-report=term --cov-precision=2` | **349 passed**, 1 warning, **96.09 %** coverage |
| `python -m ruff check packages tests apps/demo-service deploy/demo-measurements` | Clean |
| `python -m ruff format --check packages tests apps/demo-service deploy/demo-measurements` | Clean (`49 files already formatted`) |
| `python -m mypy packages/tracecarbon/src` | `Success: no issues found in 26 source files` |
| `npm run lint`, `npm run typecheck`, `npm audit --audit-level=high` (`apps/web`) | Clean, clean, `found 0 vulnerabilities` |
| `npm test -- --run` (`apps/web`, run alone) | 24 passed (2 files) |
| `npm run build` (`apps/web`) | Succeeded; `dist/` built |
| `python -m build` after copying `apps/web/dist` into `packages/tracecarbon/src/tracecarbon/webui` | Built `tracecarbon_otel-0.2.0-py3-none-any.whl` (612,000 bytes) and `tracecarbon_otel-0.2.0.tar.gz` (9,193,940 bytes); wheel has 70 entries including 39 `webui/` files and `webui/index.html`; sdist also contains 39 `webui/` files including `index.html` |
| Clean-venv install of `dist/tracecarbon_otel-0.2.0-py3-none-any.whl[api,demo]` | `importlib.metadata.version("tracecarbon-otel")` = `0.2.0`; `demo seed` populated 5,602 spans; `serve` from an empty working directory reported `UI served from ...site-packages\\tracecarbon\\webui`; `GET /api/v1/health` = `ok` / version `0.2.0`; `GET /` = `200` containing `TraceCarbon` |

Repository and discoverability state observed on 2027-01-01:

* GitHub Actions CI run `53118408547` (commit `1fc8a19`, push to `main`): **Success** ?
  all six active jobs green (Python 3.11 and 3.12 on Ubuntu and Windows, Web UI, Docker
  build with Trivy image scan and Compose smoke test + Chromium/Firefox e2e); Dependency
  review skipped on push.
* GitHub Pages enabled from `main` / `/docs`; Pages build-and-deployment run
  `53118572396` succeeded and <https://gaurav09x.github.io/TraceCarbon/> returned `200`
  with the landing page content. Repository homepage set to the same URL.
* GitHub Discussions enabled with welcome thread
  [#18](https://github.com/gaurav09x/TraceCarbon/discussions/18). Issue-template contact
  links now point at `gaurav09x/TraceCarbon`; five scoped starter issues opened:
  [#13 POSIX quick-start docs](https://github.com/gaurav09x/TraceCarbon/issues/13) (good
  first issue), [#14 archived allocation-run UI](https://github.com/gaurav09x/TraceCarbon/issues/14),
  [#15 scheduled retention example](https://github.com/gaurav09x/TraceCarbon/issues/15),
  [#16 live Kepler/Scaphandre validation](https://github.com/gaurav09x/TraceCarbon/issues/16)
  and [#17 cross-run time-series export](https://github.com/gaurav09x/TraceCarbon/issues/17)
  (help wanted).
* PyPI publication was enabled during this pass (2027-01-01): the pending trusted publisher
  for `tracecarbon-otel` was added in the PyPI account, the GitHub `pypi` environment was
  created, repository variable `PYPI_PUBLISH_ENABLED=true` was set, and the `v0.2.0` Release
  workflow was re-run (attempt 2) to publish (see the release verification below).

* CI run `53122256045` on docs commit `ec6e6a2` (push to `main`): **Success** - all six
  active jobs green (Dependency review skipped on push); Pages build-and-deployment run
  `53122254511` also succeeded.
* Follow-up fix: the first `v0.2.0` release run `53120762404` succeeded for the wheel/sdist,
  GitHub release and skipped PyPI job but the container job failed with GHCR
  `error from registry: denied` after every layer uploaded. Root cause was the default
  Buildx provenance/attestation manifest shape; the workflow now sets
  `BUILDX_NO_DEFAULT_ATTESTATIONS=1` and builds with `--provenance=false --sbom=false` plus
  OCI source/revision labels, and the Dockerfile carries OCI metadata labels. The tag was
  recreated on fix commit `26830c2` after CI run `53121054878` (six active jobs green,
  Dependency review skipped on push).
* Release workflow run `53121441545` on tag `v0.2.0` (commit `26830c2`): attempt 1 was
  **Success** for `build-python`, `container` and `github-release` while `publish-pypi` was
  skipped because `PYPI_PUBLISH_ENABLED` was unset. After the PyPI pending publisher,
  GitHub `pypi` environment and repository variable were set up, attempt 2 completed
  **Success** with all four jobs green, including `Publish to PyPI (trusted publishing)`.
* GitHub release `v0.2.0` is published (not draft, not prerelease) with assets:
  `tracecarbon_otel-0.2.0-py3-none-any.whl` (611,643 bytes),
  `tracecarbon_otel-0.2.0.tar.gz` (9,676,785 bytes) and `tracecarbon-web-v0.2.0.tar.gz`
  (481,430 bytes).
* `docker pull ghcr.io/gaurav09x/tracecarbon:0.2.0` succeeded **anonymously**
  (digest `sha256:2aa19c0bc7706d9f9b7485d341408ca1b5cd95d7692d9fb0946bf8325ee13807`);
  `docker image inspect` showed the OCI title/description/license/source/revision labels.
  A container from that image with a fresh seeded volume answered `GET /api/v1/health` with
  `status: ok`, version `0.2.0`, 5,602 spans and served `GET /` with `200` and the
  TraceCarbon UI HTML. (The local Docker CLI printed one transient "unexpected EOF" line
  after the seed container exited, but the subsequent server container served the seeded
  data, confirming the seed completed.)
* Clean-venv install of the published release wheel URL
  `tracecarbon-otel[api,demo] @ https://github.com/gaurav09x/TraceCarbon/releases/download/v0.2.0/tracecarbon_otel-0.2.0-py3-none-any.whl`
  reported distribution `tracecarbon-otel` version `0.2.0`, seeded 5,602 spans, and from an
  empty working directory served `GET /api/v1/health` = `ok` / `0.2.0` and `GET /` = `200`
  with the bundled `site-packages/tracecarbon/webui` UI.
* Landing page verified live with Playwright on Chromium at 1440x900 and 390x844: `200`,
  title and hero present, both screenshots (`desktop-overview.png`, `desktop-sci-result.png`)
  loaded, no console/page errors, mobile horizontal overflow 0 px. After the PyPI-first
  documentation update, Pages deployment run `53124456399` succeeded and the live page HTML
  at <https://gaurav09x.github.io/TraceCarbon/> contains the PyPI project link, the
  `tracecarbon-otel[api,demo]==0.2.0` install command and the release-wheel link.
* CI run `53124457640` on docs commit `a612ad1` (push to `main`): **Success** - all six
  active jobs green (Python 3.11/3.12 on Ubuntu/Windows, Web UI, Docker build with Trivy +
  Compose smoke/e2e); Dependency review skipped on push.
* PyPI: **published**. A pending trusted publisher was added in the `gaurav09x` PyPI
  account for project `tracecarbon-otel`, owner `gaurav09x`, repo `TraceCarbon`, workflow
  `release.yml`, environment `pypi`; the GitHub repository environment `pypi` was created
  and repository variable `PYPI_PUBLISH_ENABLED=true` was set. Re-running the `v0.2.0`
  Release workflow (run `53121441545`, attempt 2) published both artifacts:
  `tracecarbon_otel-0.2.0-py3-none-any.whl` (611,643 bytes, SHA-256
  `b16eaf5bd089fec9bc761ef9f0ddc1fec8dbe75c4a93aaf32040d517e49cec37`) and
  `tracecarbon_otel-0.2.0.tar.gz` (9,676,775 bytes, SHA-256
  `67c7d1f3e0b6a9ac4c39540b6bfb6dc1ef923469fe6f06f50f38adbeb2d1b819`).
  `https://pypi.org/pypi/tracecarbon-otel/json` reports name `tracecarbon-otel`, version
  `0.2.0`, project URLs and both files. A clean venv install of
  `tracecarbon-otel[api,demo]==0.2.0` from PyPI resolved distribution `tracecarbon-otel`
  0.2.0 and `tracecarbon --version` printed `tracecarbon 0.2.0`. The public project page is
  <https://pypi.org/project/tracecarbon-otel/0.2.0/>.

## 11. v0.2.1 release, first contribution and first launch post (2027-01-01)

Implemented and shipped after the v0.2.0 launch:

* **PR #19 merged** (`6aec76f`, external contributor `ccsdsg2001`, closes #17): deterministic
  `tracecarbon export allocation-runs` and `GET /api/v1/export/allocation-runs`, one row per
  retained run ordered by creation time and run id, overlap/policy/run filters, archived
  share availability (`present`/`partial`/`missing`), docs and ADR-022. The PR CI run
  `53123344629` passed all jobs including Dependency review; local review ran
  `pytest -q tests/test_export.py` (18 passed), Ruff check/format and mypy clean. The
  maintainer approved and merged the PR; ADR-022 is marked Accepted.
* **#13 POSIX quick-start** (`5d24c5e`): README documents PowerShell and Linux/macOS/WSL
  commands for PyPI and source installs, explicitly marking the POSIX commands as not
  executed by the maintainer on Linux/macOS; `tests/test_packaging.py` guards both variants.
* **#15 scheduled retention examples** (`4968240`): `docs/RETENTION.md` and
  `deploy/retention/` systemd service/timer, env example and cron example. Opt-in only, no
  scheduler or HTTP delete route added; `tests/test_retention_examples.py` checks the
  templates stay aligned with the prune CLI parser.
* **#14 and #16 refined**: issue acceptance criteria were tightened for archived-run UI
  provenance/missing-history behavior and for sanitized live Kepler/Scaphandre evidence.
  #16 remains open and blocked on Linux hardware exposing RAPL/powercap and BTF; no live
  hardware validation is claimed for v0.2.1.
* **First launch post**: GitHub Discussion
  [#20](https://github.com/gaurav09x/TraceCarbon/discussions/20) in Announcements, with
  honest verified/unverified scope and specific requests for feedback. No external community
  or social account was posted from this environment; no traction numbers are claimed.

Version and release verification for `v0.2.1` (tag at `175bb1c`):

* Local checks before tagging: `pytest -q tests/test_export.py tests/test_retention.py
  tests/test_retention_examples.py tests/test_packaging.py tests/test_docs_hygiene.py` =
  **55 passed**, Ruff check/format clean (`50 files already formatted`), mypy clean
  (`26 source files`); `apps/web` `npm run lint`, `npm run typecheck`,
  `npm test -- --run` (**24 passed**) and `npm run build` succeeded.
* CI run `53128103290` on `175bb1c` (push to `main`): **Success** — Python 3.11/3.12 on
  Ubuntu and Windows, Web UI and Docker build (Trivy + Compose smoke/e2e) green; Dependency
  review skipped on push. Preceding docs/feature CI runs `53126874958`, `53127050480` and
  `53127294036` were also **Success**.
* Release workflow run `53128401962` on tag `v0.2.1`: **Success** for all four jobs —
  `Build Python distributions and web UI`, `Publish container image to GHCR`,
  `Publish to PyPI (trusted publishing)` and `Publish GitHub release`.
* PyPI `https://pypi.org/pypi/tracecarbon-otel/0.2.1/json` reports `tracecarbon-otel`
  0.2.1 with `tracecarbon_otel-0.2.1-py3-none-any.whl` (613,217 bytes, SHA-256
  `1d7d9231452f43fd7283fc23ab61163777c64cd567677e12bbf81c93761ea6ac`) and
  `tracecarbon_otel-0.2.1.tar.gz` (9,688,650 bytes, SHA-256
  `cabb97f84e00966677238bed0f3b8ff60cad108e57151458878a9815370451e2`). A clean venv
  installed `tracecarbon-otel[api,demo]==0.2.1` from PyPI; `tracecarbon --version` printed
  `tracecarbon 0.2.1` and `demo seed --reset` exited 0 on a synthetic temp database.
* GHCR: anonymous `docker pull ghcr.io/gaurav09x/tracecarbon:0.2.1` succeeded; digest
  `sha256:48f1ca227e1d2375ab02f9d79e82a0314729e48496c7d07d6022d4ced8429894`.
* GitHub release `v0.2.1` is published (not draft, not prerelease) with three assets:
  `tracecarbon-web-v0.2.1.tar.gz` (481,681 bytes),
  `tracecarbon_otel-0.2.1-py3-none-any.whl` (613,217 bytes) and
  `tracecarbon_otel-0.2.1.tar.gz` (9,688,650 bytes).
* Landing page (Pages deployed after `175bb1c`) returned 200 and contains `v0.2.1`, the
  `tracecarbon-otel[api,demo]==0.2.1` command, the PyPI 0.2.1 link and the 0.2.1 release
  wheel link.

Final documentation CI: run `53129477846` on `6e23241` (push to `main`) was **Success** with all six active jobs green (Dependency review skipped on push), and Pages build/deployment run `53129476628` succeeded.

## 12. Archived allocation-run UI (issue #14) and POSIX quick-start validation (2027-01-01)

Implemented and merged: branch `feat/14-archived-allocation-runs` (commits `d6775e4`,
`16ec308`), PR #22 merged on 2027-01-01 as merge commit `408830e`; issue #14 is closed.

* **Issue #14: read-only archived allocation-run view on the Services page.** New
  `apps/web/src/pages/ArchivedAllocationRuns.tsx` (`ArchivedAllocationRunsPanel`), rendered
  below the allocation breakdown in `apps/web/src/pages/Services.tsx`. Types in
  `apps/web/src/types.ts` gain `policy_parameters` on `AllocationRun` and `AllocationRecord`
  and the `AllocationRunDetailResponse` shape. The panel reads only the existing
  `GET /api/v1/allocations/runs` (limit 100) and `GET /api/v1/allocations/runs/{run_id}`
  (limit 50, paginated) endpoints; no backend, schema or export change was made.
  It shows the run record (`run_id`, `created_at`, observation window, policy,
  `policy_parameters`, run warnings), the run's own stored totals (labelled "this run
  only"), and the archived per-span shares (labelled "surviving history only"), with a run
  selector plus a manual run ID form. Shares and totals are never summed across runs or
  policies. A run whose archived shares are missing stays visible with a **Missing
  archived history** notice and is not rendered as zero. Loading, empty, 401
  token-required, 404 unknown-run, API failure (with retry) and pagination states are
  covered by Vitest tests in `apps/web/src/test/pages.test.tsx` (8 new tests, 32 total).
* **Browser check of the panel.** Playwright Chromium against a freshly seeded demo
  database (`tracecarbon demo seed --reset`, `tracecarbon serve`) at 1440×900 and
  390×844: no console errors and no axe violations at either width. Two layout problems
  were found and fixed: (1) each share row was ~408 px tall because the full quality
  warning text wrapped in a narrow column; the quality column now shows the grade and a
  warning count; (2)
  the page had horizontal overflow (scroll width 1452 at 1440, 1162 at 390) because the
  screen-reader-only `.sr-only` table caption/label escaped the scrollable `.table-wrap`;
  adding `position: relative` to `.table-wrap` in `apps/web/src/styles.css` keeps it
  inside the scroll container. After the fix `scrollWidth` equals the viewport at both
  widths.
* **Issue #13 validation record.** The README POSIX PyPI quick-start was executed on
  2027-01-01 in a clean `python:3.12-slim` container via
  `scripts/validate-posix-quickstart.sh` (published `tracecarbon-otel[api,demo]==0.2.1`
  wheel): install, `demo seed`, `serve` (API and built UI) and reading the seeded
  allocation run all succeeded. This is a clean-container validation, not a bare-metal
  Linux/macOS host run; README and CHANGELOG record it as such. `docs/LIVE_VALIDATION.md`
  and `scripts/validate-posix-quickstart.sh` were added in the same pull request.

Local checks (Windows, Node 26.13.0) after the #14 changes and review:

| Command (`apps/web`) | Result |
|---|---|
| `npm run lint` | Clean |
| `npm run typecheck` | Clean |
| `npm test -- --run` | **32 passed** (2 files) |
| `npm run build` | Succeeded; `dist/` built |
| `pytest -q tests/test_docs_hygiene.py tests/test_packaging.py` (repo root) | **7 passed** |

Merge verification for `408830e`:

* CI run `53150655461` (push to `main`): **Success** — all six active jobs green
  (Python 3.11/3.12 on Ubuntu and Windows, Web UI, Docker build with Trivy + Compose
  smoke/e2e); Dependency review skipped on push.
* Pages build and deployment run `53150654274`: **Success**.
* Issue #14 closed automatically by the merge; issue #16 received a host-blocker comment
  (<https://github.com/gaurav09x/TraceCarbon/issues/16#issuecomment-8282717040>) and stays
  open.

Open items: issue #16 live Kepler/Scaphandre validation remains open and blocked on
Linux hardware exposing RAPL/powercap and BTF. The local browser check did not run the
full `npm run test:e2e` suite.

## 13. Post-v0.2.1 merged work, docs refresh and feedback inventory (2027-01-02)

The repository was fast-forwarded from `512ebb7` to `origin/main` `66f63e6` (27 commits)
on 2027-01-02. Merged changes since section 12, all present in `CHANGELOG.md`
`[Unreleased]`:

* Web UI: archived-runs panel empty-share distinction (PR #21); Measurements service
  filter (PR #64); oldest-first trace sorting (PR #72); observation detail closes on
  Escape and returns focus (PR #59); mobile navigation returns focus to the menu button
  (PR #61).
* Import/export/CLI/API: Green Metrics Tool v5.0 runtime-energy adapter with separate
  measured machine and estimated container series (PR #74); `tracecarbon sci export`
  (PR #63); `tracecarbon allocate --dry-run` (PR #60); `order=asc` on
  `GET /api/v1/traces` (PR #57); `allocation_runs` count in `tracecarbon status` and
  `/api/v1/health` (PR #58); observation CSV `host` / `container_id` filters (PR #65).
* Documentation and validation aids: FAQ (PR #31); glossary (PR #35); troubleshooting in
  `docs/DEVELOPMENT.md` (PR #32); sample Prometheus scrape config under
  `deploy/validation/` (PR #34); Linux host-check script
  `scripts/check-live-validation-host.sh` (PR #38); Docker Compose-to-SCI tutorial
  (PR #62); trace-order and export-filter docs (PRs #73, #75); `[Unreleased]` CHANGELOG
  entries for recent merges (PR #76).
* Tests: web tests for token storage, API error messages, request changes and background
  polling, hash routes/query strings and format helpers (PRs #36, #37, #52, #54, #55,
  #56).

Observed GitHub state on 2027-01-02: `main` at `66f63e6`; CI run `#139` on `66f63e6`
**Success** (latest runs #135, #137, #138 also success); Pages deployment on `66f63e6`
**Success**. Open issues: #16 (live Kepler/Scaphandre validation, blocked on hardware) and
#71 (Spanergy adapter, `help wanted`). No open `good first issue` remains.

Feedback inventory (raw GitHub API values; full table in [OUTREACH.md](OUTREACH.md)):
1 star, 12 forks, 14 contributors, 2 discussions with 0 comments, 172 views / 16 uniques
and 1,145 clones / 227 uniques in the traffic window, release asset downloads 3 (v0.2.1) /
2 (v0.2.0) / 3 (v0.1.0). These indicate contributor and automated activity, not external
adoption; no live hardware validation or third-party trial report exists yet.

This pass also corrected the stale snapshot header above (it previously still read
0.2.0 / 2027-01-01) and added a documentation test that checks the README version,
README install pins and CHANGELOG entry match `pyproject.toml`.

Follow-up changes made in the same pass (2027-01-02, local checks on Windows with
Node 26.13.0 before pushing):

* Measurements page gained `host` and `container_id` filters wired to the existing
  `GET /api/v1/measurements` query parameters, with Vitest coverage for query
  forwarding and offset reset on apply.
* `docs/TRIAL.md` and `.github/ISSUE_TEMPLATE/trial_report.yml` were added for external
  trial reports, linked from README and `docs/OUTREACH.md`; the trial path requires only
  the published synthetic demo and asks testers to sanitize real data.
* `scripts/collect-live-validation-bundle.sh` writes host facts, tool versions, an
  optional `tracecarbon status` snapshot, a review checklist and a record template for
  issue #16. It does not run exporters, read energy counters or sanitize snapshots;
  `bash -n` passed in a clean `python:3.12-slim` container.
* CI coverage floor raised from 75 % to 90 % in `.github/workflows/ci.yml` and
  `docs/DEVELOPMENT.md`.

Local checks after these changes:

| Command | Result |
|---|---|
| `pytest -q --cov=tracecarbon --cov-report=term --cov-precision=2` | **377 passed**; total coverage **96.05 %** |
| `pytest -q tests/test_docs_hygiene.py tests/test_packaging.py` | **9 passed** |
| `ruff check` / `ruff format --check` / `mypy packages/tracecarbon/src` | Clean / 51 files formatted / no issues in 27 source files |
| `npm run lint` / `npm run typecheck` (`apps/web`) | Clean / clean |
| `npm test -- --run` (`apps/web`) | **70 passed** (6 files) |
| `npm run build` (`apps/web`) | Succeeded |
| `npm run test:e2e` against a freshly seeded demo server (Chromium via Edge) | Passed: routes rendered, interactions worked, no console errors, no serious/critical axe violations; regenerated the Measurements screenshots |

These checks are local Windows results only. Merge verification for the follow-up
commits on `main`:

* CI run `#141` on `20dde55` (and `#140` on `e9f6e3f`): **Success**.
* Pages build and deployment run `#46` on `20dde55`: **Success**.
* `pytest_cov.log` was accidentally committed in `e9f6e3f` and removed in `20dde55`;
  `*.log` is now ignored in `.gitignore`.

Starter queue after this pass: `good first issue` items #77 (Measurements CSV download
using active filters), #78 (`tracecarbon backup` via the SQLite backup API), #79
(reverse-proxy/TLS deployment guide) and #80 (seeded allocation-conservation tests) were
opened alongside #16 and #71. Live hardware validation (#16) and external trial feedback
remain open; no real trial report has been received yet.

## 14. v0.3.0 release (2027-01-02)

Release preparation moved the `[Unreleased]` CHANGELOG entries under `[0.3.0] - 2027-01-02`
and started a fresh empty `[Unreleased]` section. Version bumped to `0.3.0` in
`pyproject.toml`, `packages/tracecarbon/src/tracecarbon/__init__.py` (`__version__` and
`ENGINE_VERSION`), `apps/web/package.json` / `package-lock.json`, the `apps/web/src/App.tsx`
fallback version, `README.md` (status, PyPI links, install pins, GHCR tags, release link),
`docs/index.html`, `docs/TRIAL.md`, the trial-report issue template,
`docs/LIVE_VALIDATION.md`, `docs/OUTREACH.md` and the default version in
`scripts/validate-posix-quickstart.sh`. Packaging tests now derive the expected version
and URLs from `pyproject.toml` instead of hardcoding `0.2.1`. All web screenshots were
regenerated by the e2e run against a freshly seeded demo database with API version
`0.3.0`.

Local checks before tagging (Windows 11, Node 26.13.0):

| Command | Result |
|---|---|
| `pytest -q --cov=tracecarbon --cov-report=term --cov-precision=2` | **377 passed**; total coverage **96.05 %** |
| `pytest -q tests/test_docs_hygiene.py tests/test_packaging.py` | **9 passed** |
| `ruff check` / `ruff format --check` / `mypy packages/tracecarbon/src` | Clean / 51 files formatted / no issues in 27 source files |
| `pip-audit` (2.10.1) | Exit 0; the local editable `tracecarbon` distribution itself was skipped as not on PyPI |
| `npm run lint` / `npm run typecheck` (`apps/web`) | Clean / clean |
| `npm test -- --run` (`apps/web`) | **70 passed** (6 files) |
| `npm run build` (`apps/web`) | Succeeded |
| `npm audit` (production and all dependencies) | 0 vulnerabilities |
| `npm run test:e2e` against a freshly seeded demo server (API 0.3.0, Chromium via Edge) | Passed: routes rendered, interactions worked, no console errors, no serious/critical axe violations |

Release publication verification for `v0.3.0` (tag at main commit `6e8fa5c`):

* CI run `#144` on `6e8fa5c` (push to `main`): **Success**; Pages deployment run `#48` on
  `6e8fa5c`: **Success**.
* Release workflow run `#5` (`53303636854`) on tag `v0.3.0`: **Success** for all four jobs
  (build Python distributions and web UI, publish container image to GHCR, publish GitHub
  release, publish to PyPI through trusted publishing).
* PyPI `https://pypi.org/pypi/tracecarbon-otel/0.3.0/json` reports `tracecarbon-otel`
  0.3.0 with `tracecarbon_otel-0.3.0-py3-none-any.whl` (620,910 bytes, SHA-256
  `3da29e83da051c1062c949dc3ba1a7c11d0df409633d3e209217c3db0950db57`) and
  `tracecarbon_otel-0.3.0.tar.gz` (12,970,955 bytes, SHA-256
  `3efffcc09e9ced548110ba18f00e2fcda4df2fdeb37d1d110572b87ef38ed3ce`). The sdist grew
  because the bundled documentation screenshots total about 12.2 MB.
* Clean Windows virtual environment install of `tracecarbon-otel[api,demo]==0.3.0` from
  PyPI: install exit 0, `tracecarbon --version` printed `tracecarbon 0.3.0`, and
  `demo seed --reset` exited 0 on a temporary synthetic database.
* Clean `python:3.12-slim` container POSIX quick-start
  (`scripts/validate-posix-quickstart.sh`, default version 0.3.0): install, seed, serve,
  health (`ok` / `0.3.0`), UI root (200, title present), allocation-run list/detail and SCI
  reports succeeded; finished with `POSIX_QUICKSTART_OK` and exit 0.
* GHCR: anonymous `docker pull ghcr.io/gaurav09x/tracecarbon:0.3.0` succeeded; digest
  `sha256:d266b319ad0e0cc11b6c48e8f5ac8960b1cb55c8a1a0adbe580c50439ae0f68c`. A container
  from that image served `/api/v1/health` = `ok` / `0.3.0` and `/` = 200 containing
  `TraceCarbon` on a freshly seeded volume.
* GitHub release `v0.3.0` is published (not draft, not prerelease) with three assets:
  `tracecarbon-web-v0.3.0.tar.gz` (485,681 bytes),
  `tracecarbon_otel-0.3.0-py3-none-any.whl` (620,910 bytes) and
  `tracecarbon_otel-0.3.0.tar.gz` (12,970,955 bytes). Download counts were 0 for all three
  at the time of observation.
* Landing page (Pages deployed from `6e8fa5c`) returned 200 and contains `v0.3.0`, the
  `tracecarbon-otel[api,demo]==0.3.0` install command, the PyPI 0.3.0 link and the GHCR
  0.3.0 tag.

Documentation follow-ups after the release: commit `71fe621` (release verification record)
failed CI run `#148` because wrapping the README POSIX disclaimer split the phrase checked
by `test_readme_quickstarts_cover_powershell_and_posix_shells`; the wording was fixed in
`e681582`, whose CI run `#149` and Pages run `#50` both succeeded. The release tag stays
on `6e8fa5c`, which passed CI `#144`.

Still open after release: issue #16 live Kepler/Scaphandre validation remains blocked on
Linux hardware with RAPL/powercap and BTF; issue #71 Spanergy adapter decision is pending;
starter issues #77-#80 are open; no external trial report has been received; no external
community post has been published (credentials/community rules still pending).

## 15. Security boundary, fetch policy and trial/outreach freshness (2027-01-02)

Implemented on `main` without touching the open contributor PRs #81-#84 (allocation
conservation tests, backup CLI, reverse-proxy/TLS guide), which remain open.

* Fetch target policy (`packages/tracecarbon/src/tracecarbon/fetch.py`): optional
  `TRACECARBON_FETCH_ALLOWED_HOSTS` (exact comma-separated hostnames) and
  `TRACECARBON_FETCH_BLOCK_PRIVATE=true` (resolve once, reject any non-global address
  including IPv4-mapped/6to4/Teredo forms, then pin the validated IP via pinned
  HTTP/HTTPS handlers with proxy env vars ignored). Wired into the API fetch routes at
  app creation and read from the environment by the CLI/direct fetchers. Defaults stay
  permissive for local Prometheus use.
* Request IDs and opt-in structured access logs (`api/access_log.py`): every response
  carries `X-Request-ID` (safe inbound id reused, otherwise random 32-hex);
  `TRACECARBON_ACCESS_LOG=text|json` (default `off`) emits one line per request to
  `tracecarbon.access` with method, path (no query string), status, duration, client
  host and request id. Invalid values fail startup. `tracecarbon serve` attaches a
  stderr handler and disables uvicorn's plain access line when enabled.
* Docs: ADR-023 in `docs/TECHNICAL_DECISIONS.md`, updated `docs/SECURITY.md`,
  `README.md`, `.env.example`, `docs/OUTREACH.md` (v0.3.0 status, why no external post
  has been made, correct adapter count, refreshed feedback inventory) and landing page
  trial links. No live Kepler/Scaphandre validation is claimed and no external trial
  report or community post exists yet.

Local checks (Windows 11, Python 3.11.9):

| Command | Result |
|---|---|
| `pytest -q --cov=tracecarbon --cov-report=term --cov-precision=2` | **402 passed** (25 new); total coverage **95.76 %** |
| `pytest tests/test_fetch.py tests/test_access_log.py` | **102 passed** |
| `ruff check packages tests` / `ruff format --check packages tests` | Clean / 50 files formatted |
| `mypy packages/tracecarbon/src` | No issues in 28 source files |

Web app code was not changed (only a link on the static landing page); the 70 Vitest
tests and 24 screenshots from section 14 are unchanged. CI run #153 on the follow-up record commit 59f76b9 and Pages run #54 on it
succeeded. External posting and trial recruitment still require maintainer accounts and
community permissions.
* CI run `#151` on `51d0a73` failed in the Python 3.12 jobs
  (`test_pinned_https_handler_passes_tls_context`: `HTTPSHandler` there does not set
  `_check_hostname` when constructed without arguments). Fixed in `3242a4b` by giving
  `_PinnedHTTPSHandler` explicit `None` defaults for `_context` and `_check_hostname`.
  CI run `#152` on `3242a4b` succeeded (all seven jobs) and Pages run `#53` succeeded.
  The earlier Pages run `#52` on `51d0a73` also succeeded.

## 16. Open PR triage and merges (2027-01-02)

Open contributor PRs #81-#84 were checked against `main` at `4f468d4`; their pending
first-time-contributor CI runs were approved.

* **#82** (`tracecarbon backup`, author PolishLithuanianCommonwealth) - merged as
  `9181542` after resolving a `CHANGELOG.md` conflict locally. Local `pytest` after
  merge: **464 passed**, coverage **95.98 %**; ruff check/format clean; mypy clean.
  Backup tests: 5 passed.
* **#83** (seeded allocation-conservation tests, author PolishLithuanianCommonwealth) -
  merged as `921b096`; CI run `#146` success. Closes #80.
* **#84** (`docs/DEPLOYMENT.md`, author PolishLithuanianCommonwealth) - merged as
  `20786ec`; CI run `#147` success. Closes #79. Follow-up docs commit adds the new
  fetch target policy/access-log settings and moves its CHANGELOG entry to
  `[Unreleased]`.
* **#81** (duplicate allocation-conservation tests, author gaurikadalge) - CI run `#143`
  failed ruff format; superseded by #83 and closed with an explanatory comment.
* Post-merge thank-you comments posted per `pr-merge-thank-you`: #84 (the author's first
  merged PR in this repo, with star request), #83 and #82 (plain thank-you).
* CI on merged `main`: run `#155` on `20786ec` success; run `#156` on `921b096` success;
  run `#157` on `9181542` success. Issues #78, #79 and #80 are closed; #77, #71 and #16
  remain open; no open pull requests remain. Five more contributor issues were opened on
  2027-01-02: #85 (backup docs in SECURITY/RETENTION), #86 (archived-run CSV downloads),
  #87 (optional WebKit e2e coverage), #88 (trace-summary CSV export) and #89
  (`X-Request-ID` in web error notices).
