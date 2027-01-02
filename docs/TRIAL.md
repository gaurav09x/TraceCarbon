# Trial report sheet

This page makes it easy to try TraceCarbon and report what actually happened. A trial
report is more useful than a star: it tells maintainers which install path, data source or
sentence in the documentation failed for a real person.

No live hardware or real energy meter is required for the basic trial. TraceCarbon's demo
dataset and measurement fixtures are **synthetic** and stay labelled as such; say so in
your report. Only claim live validation if you ran a real exporter or real measurements.

## 15-minute synthetic trial

Pick one install path. Record the exact commands and their output.

**PyPI (published v0.2.1)**

```bash
python3 -m venv .venv
.venv/bin/python -m pip install "tracecarbon-otel[api,demo]==0.2.1"
.venv/bin/tracecarbon demo seed --db data/trial.db --reset
.venv/bin/tracecarbon serve --db data/trial.db
```

On Windows PowerShell use `.\.venv\Scripts\python.exe` and `.\.venv\Scripts\tracecarbon.exe`.
Open <http://127.0.0.1:8420> and visit Overview, Services (including the **Archived
allocation runs** panel), Traces, Measurements, SCI workspace and Integrations.

**Docker Compose (from a source checkout)**

```bash
docker compose up --build
```

Follow [TUTORIAL.md](TUTORIAL.md) for one path from the Compose stack to an SCI report.

## Optional real-data trial

- Import one real measurement file you are allowed to share (CodeCarbon CSV, PowerJoular
  CSV, Scaphandre JSON/Prometheus snapshot, Kepler Prometheus snapshot or Green Metrics
  Tool runtime JSON) using `tracecarbon import ... --host <placeholder>`.
- If you have a Linux host with readable RAPL/powercap (and BTF for Kepler), run
  `bash scripts/check-live-validation-host.sh` first, then follow
  [LIVE_VALIDATION.md](LIVE_VALIDATION.md). `bash scripts/collect-live-validation-bundle.sh
  captures/validation-bundle` gathers host facts and tool versions into a directory (still
  review and sanitize it). Record the result on issue #16.

## Before sharing anything

Remove or replace sensitive data. TraceCarbon redacts some fields on import, but you are
responsible for what you attach:

- hostnames, node/pod/container names, namespaces, users, absolute paths and process
  command lines;
- tokens, API keys, connection strings, URLs with credentials, email addresses;
- internal hostnames or IP addresses in Prometheus targets, scrape configs and logs.

For an advanced capture, keep the metric names, label keys, timestamps and values intact,
but replace identifying label **values** with stable placeholders such as `host-a`,
`container-a`, `pod-a`. Re-import the sanitized file once to confirm it still parses.

## Report template

Open an issue with the **Trial report** template (or reply on Discussions #18/#20) with:

```markdown
### TraceCarbon trial report

- Date (UTC):
- TraceCarbon version (`tracecarbon --version`):
- Install path: PyPI / Docker Compose / source checkout
- OS / shell / Python (or Docker) version:
- Browser (if UI):
- Synthetic demo or real data:
- Commands run:
- What worked:
- What was confusing, broken or missing:
- Error text / logs (sanitized):
- Sanitized files attached (only if safe to share):

I confirm the attached data is sanitized and I am allowed to share it: yes/no
```

If the trial is blocked before it starts (install failure, permissions, missing hardware),
that is still a useful report — include the exact error and environment.
