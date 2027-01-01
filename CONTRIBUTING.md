# Contributing to TraceCarbon

Thanks for considering a contribution. TraceCarbon is an evidence tool: its value depends on
never overstating what a number means. Contributions are reviewed with that in mind.

## Ground rules

1. **Do not invent measurements.** Every value that enters TraceCarbon must carry a source,
   unit, time window, method and evidence class. Synthetic data must be labelled `synthetic`
   and must never be mixed into a real dataset without an explicit reset.
2. **Keep the five layers separate:** raw measurement / derived metric / allocation / SCI
   result / estimate. A policy change may not relabel an estimate as a measurement.
3. **Respect upstream licences.** PowerJoular is GPL-3.0: only its CSV *format* is imported,
   never its code. Green Metrics Tool is AGPL-3.0: do not copy code from it into this
   Apache-2.0 repository.
4. **No certification claims.** TraceCarbon implements an SCI calculation method inspired by
   the GSF SCI specification (v1.1.0) and references ISO/IEC 21031:2024. It does not certify
   compliance with either.
5. **Tests are deterministic.** Use synthetic fixtures only; never depend on live hardware,
   real grid APIs or network access in tests.

## Where to start

* Browse the [`good first issue`](https://github.com/gaurav09x/TraceCarbon/labels/good%20first%20issue)
  and [`help wanted`](https://github.com/gaurav09x/TraceCarbon/labels/help%20wanted) labels.
* Read the [FAQ](docs/FAQ.md) for short answers to common first questions.
* Open a [Discussion](https://github.com/gaurav09x/TraceCarbon/discussions) for usage
  questions, method debates or a trial report.
* Real-world validation on Linux hardware with RAPL/powercap and BTF is the highest-value
  contribution right now. Read `docs/PROJECT_STATUS.md` before proposing a measurement
  claim.
* Releases are cut from `main` with the checklist in [docs/RELEASE.md](docs/RELEASE.md).

The Python distribution is `tracecarbon-otel`; the import package and CLI are `tracecarbon`.
The plain `tracecarbon` name on PyPI belongs to an unrelated project.

## Development setup (PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[api,demo,dev]"
.\.venv\Scripts\python.exe -m pytest
.\.venv\Scripts\python.exe -m ruff check packages tests apps/demo-service deploy/demo-measurements
.\.venv\Scripts\python.exe -m ruff format --check packages tests apps/demo-service deploy/demo-measurements
.\.venv\Scripts\python.exe -m mypy packages/tracecarbon/src
```

On Linux, macOS or WSL, use the POSIX commands in
[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md#posix-shell-linux-macos-wsl).

For the web UI (Node 20+):

```powershell
cd apps/web
npm install
npm run dev      # proxies /api to http://127.0.0.1:8420
npm run build    # writes apps/web/dist, served by `tracecarbon serve`
npm test         # unit tests (vitest)
```

Before opening a pull request:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check packages tests apps/demo-service deploy/demo-measurements
.\.venv\Scripts\python.exe -m ruff format --check packages tests apps/demo-service deploy/demo-measurements
.\.venv\Scripts\python.exe -m mypy packages/tracecarbon/src
cd apps/web; npm run lint; npm run build; npm test -- --run
```

## Adding a measurement source adapter

1. Read the upstream documentation and record the exact version and date you checked in your
   issue/PR description.
2. Add `packages/tracecarbon/src/tracecarbon/adapters/<source>.py` with an `AdapterInfo`
   registration and a pure parser `parse(text, options) -> list[MeasurementObservation]`.
3. Map the source's native measurement type and method honestly:
   * hardware counters read directly → `measured`
   * modelled or hybrid estimates (e.g. CodeCarbon, RAPL estimates) → `estimated`
   * anything you generated yourself → `synthetic`
4. Preserve a `RawReference` (file, row, key columns) and state limitations in
   `QualityAssessment.limitations`.
5. Register the parser in `adapters/__init__.py` (`PARSERS`) and add fixture-based tests to
   `tests/test_adapters.py`.
6. Update `docs/STANDARDS_AND_COMPATIBILITY.md` and `docs/MEASUREMENT_AND_ATTRIBUTION.md`.

## Changing the allocation policy

Allocation policies are versioned and registered in `tracecarbon/allocation.py`
(`concurrent-equal-share/v1` default, `cpu-time-weighted/v1`). Any change to a policy's
behaviour needs a new version identifier (or a new policy entry registered with
`register_policy`), new unit tests proving energy conservation (`sum(allocated) +
unattributed == observation energy`) and determinism under both policies where shared,
honest assumptions/limitations and parameter metadata, and a note in
`docs/TECHNICAL_DECISIONS.md`. Never change the meaning of an existing policy id in place.

## Reporting bugs and security issues

* Bugs and feature requests: GitHub issues (templates provided).
* Security issues: **do not** open a public issue. Follow [SECURITY.md](SECURITY.md).

By contributing you agree that your contributions are licensed under Apache-2.0 and that
you follow the [Code of Conduct](CODE_OF_CONDUCT.md).
