# Frequently Asked Questions

Short answers to common first questions, drawn from the project documentation.

## Is TraceCarbon certified?

No. TraceCarbon is an evidence ledger, not a certified product. It implements an SCI
calculation method inspired by the GSF SCI specification (v1.1.0) and references
ISO/IEC 21031:2024, and it does not claim certification, compliance, verification
statements or assured disclosure with either.

See [README.md](../README.md), [CONTRIBUTING.md](../CONTRIBUTING.md#ground-rules),
[docs/SCI_METHODOLOGY.md](SCI_METHODOLOGY.md), and
[docs/PROJECT_STATUS.md](PROJECT_STATUS.md).

## Does TraceCarbon send data to any outside service?

No, not on its own. The API never calls out to a grid, cloud or telemetry service, and
the web UI loads no external fonts, scripts or analytics.

The package's only outbound clients are the opt-in Kepler and Scaphandre fetchers
(`fetch.py`; CLI `fetch kepler` / `fetch scaphandre`; `POST /api/v1/fetch/kepler` /
`POST /api/v1/fetch/scaphandre`), each of which sends exactly one GET for one metric to
the operator-supplied Prometheus URL when invoked. Nothing runs on a timer, on startup or
during other routes.

See [README.md](../README.md#architecture) and [docs/SECURITY.md](SECURITY.md).

## Why is the Python package named `tracecarbon-otel`?

The Python distribution on PyPI is `tracecarbon-otel`, while the import package and CLI
are both `tracecarbon`. The plain `tracecarbon` name on PyPI belongs to an unrelated
project, so the distribution uses a qualified name.

See [README.md](../README.md#install) and [CONTRIBUTING.md](../CONTRIBUTING.md#where-to-start).

## Can it measure GPU or network energy?

No. Correlation and allocation are CPU-time/energy-only models based on trace timing and
resource identity; they do not measure per-span hardware energy. GPU, memory, embodied
hardware and network energy are not modelled.

(For imported estimates, the `codecarbon-csv` adapter can fall back to
`cpu_energy + gpu_energy + ram_energy` from CodeCarbon's `emissions.csv` when
`energy_consumed` is absent, but those values are recorded as `estimated`, not direct
per-span measurements.)

See [README.md](../README.md) and
[docs/MEASUREMENT_AND_ATTRIBUTION.md](MEASUREMENT_AND_ATTRIBUTION.md).

## What is synthetic demo data?

When you run `tracecarbon demo seed`, TraceCarbon populates the local SQLite database
with a demo dataset (three services, ~5.6k spans, eight observations, one allocation run
and two SCI reports). Every record is labelled `synthetic` in the sidebar, the overview,
every affected table and every export, and carries synthetic warnings and limitations. It
is not a measurement of any real system and must never be mixed into a real dataset
without an explicit reset.

See [README.md](../README.md#install), [CONTRIBUTING.md](../CONTRIBUTING.md#ground-rules),
and [docs/SCI_METHODOLOGY.md](SCI_METHODOLOGY.md).

## How can I help without Linux hardware?

Real-world validation on Linux hardware with RAPL/powercap and BTF is the highest-value
contribution right now, but you do not need Linux hardware to contribute:

- All Python tests use deterministic synthetic fixtures only, with no live hardware, grid
  APIs or network access required.
- You can pick up [`good first issue`](https://github.com/gaurav09x/TraceCarbon/labels/good%20first%20issue)
  or [`help wanted`](https://github.com/gaurav09x/TraceCarbon/labels/help%20wanted) issues
  (docs, adapters with synthetic fixtures, tests, web UI).
- You can open a [Discussion](https://github.com/gaurav09x/TraceCarbon/discussions) with
  usage questions, method debates or a trial report.

See [CONTRIBUTING.md](../CONTRIBUTING.md#where-to-start) and
[docs/DEVELOPMENT.md](DEVELOPMENT.md).
