# Tutorial: from Docker Compose to a first SCI report

This tutorial walks one end-to-end path with TraceCarbon. All fixture files and
seeded datasets used below are **synthetic**; they demonstrate the workflow and
formats, not measurements of real hardware, power draw, or grid intensity.

For command reference and expected outputs, see [EXAMPLES.md](EXAMPLES.md). For
the Software Carbon Intensity formula and evidence rules, see
[SCI_METHODOLOGY.md](SCI_METHODOLOGY.md).

## 1. Start the Docker Compose stack

From the repository root:

```powershell
docker compose up --build
```

`docker-compose.yml` starts TraceCarbon (API and web UI on port `8420`), an
OpenTelemetry Collector, a synthetic demo service, and a demo-measurements
feeder.

## 2. Open the web UI

Open <http://127.0.0.1:8420> in a browser. The sidebar banner marks synthetic
rows so demo data is never mistaken for live telemetry.

## 3. Seed the synthetic demo dataset

To work with a deterministic local SQLite database using the CLI:

```powershell
.\.venv\Scripts\tracecarbon.exe demo seed --db data/demo.db --reset
```

The demo generator (`synthetic.fixture`) writes synthetic spans, observations,
an allocation run, and two SCI reports (one complete, one incomplete).

## 4. Import a synthetic measurement snapshot

Import the bundled CodeCarbon CSV example into `data/examples.db`:

```powershell
.\.venv\Scripts\tracecarbon.exe import codecarbon-csv examples/codecarbon/emissions.csv `
  --db data/examples.db --host demo-host --container-id ctr-storefront-01 --service storefront
```

See [EXAMPLES.md](EXAMPLES.md) for PowerJoular, Kepler, and Scaphandre snapshot
imports.

## 5. Correlate and allocate

Match observations against overlapping spans, allocate energy shares, and check
the stored totals:

```powershell
.\.venv\Scripts\tracecarbon.exe correlate --db data/examples.db
.\.venv\Scripts\tracecarbon.exe allocate --db data/examples.db
.\.venv\Scripts\tracecarbon.exe status --db data/examples.db
```

## 6. Calculate an SCI report

Run the complete synthetic SCI request:

```powershell
.\.venv\Scripts\tracecarbon.exe sci calculate --db data/examples.db `
  --request examples/sci/request_complete.json
```

To see how missing inputs are reported without inventing a number, run:

```powershell
.\.venv\Scripts\tracecarbon.exe sci calculate --db data/examples.db `
  --request examples/sci/request_incomplete.json
```

## Next steps

- [EXAMPLES.md](EXAMPLES.md) — full import, correlation, allocation, export, and SCI reference
- [SCI_METHODOLOGY.md](SCI_METHODOLOGY.md) — SCI equation, inputs, and uncertainty rules
