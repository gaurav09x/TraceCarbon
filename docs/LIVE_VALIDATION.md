# Live Kepler and Scaphandre validation runbook (issue #16)

Status: **open, not yet executed on live hardware.** TraceCarbon's Kepler and Scaphandre
adapters and explicit fetchers are verified against format-faithful synthetic snapshots and,
for the fetchers, against a real Prometheus 3.17.0 serving a synthetic test series. They have
**not** been run against a live Kepler exporter or a live Scaphandre exporter on Linux
hardware with RAPL/powercap. This page is the checklist for doing that and recording the
result in [PROJECT_STATUS.md](PROJECT_STATUS.md).

Issue: <https://github.com/gaurav09x/TraceCarbon/issues/16>

## Why it is still open

The current build host is Windows 11 with Docker Desktop on WSL2 kernel
`6.18.58.1-microsoft-standard-WSL2`. A privileged `alpine:3.20` container check on
2027-01-01 confirmed the kernel exposes neither `/sys/class/powercap` (RAPL) nor
`/proc/sys/kernel/btf/vmlinux`:

```bash
docker run --rm --privileged alpine:3.20 sh -c \
  'uname -r; ls -d /sys/class/powercap 2>&1; ls -l /proc/sys/kernel/btf/vmlinux 2>&1'
```

Kepler needs eBPF/BTF and a supported energy meter; Scaphandre needs readable powercap
(RAPL) or MSR counters. Neither is available here, so no live result is claimed for v0.2.1.
If you can run either exporter on a Linux host, comment on issue #16 with the record below
(sanitized) or attach the captures.

## Host prerequisites

Record the exact values; do not generalize from a VM to bare metal.

First run the read-only host check (a check only, not validation — it starts no exporter and reads no energy counters):

```bash
bash scripts/check-live-validation-host.sh
```

It prints the kernel, architecture, `/sys/class/powercap` paths, BTF presence, cgroup v2, and the unprivileged eBPF setting, with a pass/fail summary for RAPL and BTF. On a host without powercap or BTF (for example WSL2) it reports those blockers and exits non-zero.

- [ ] Linux distribution, kernel (`uname -sr`), architecture, bare metal or VM/container.
- [ ] RAPL/powercap readable: `ls /sys/class/powercap/intel-rapl:0/` and a readable
      `energy_uj` (permissions, `--privileged` vs mounted path).
- [ ] For Kepler: `/sys/kernel/btf/vmlinux` exists, eBPF permitted
      (`/proc/sys/kernel/unprivileged_bpf_disabled`, container privileges/capabilities),
      cgroup v2 available.
- [ ] Exporter versions and exact flags/commands (for example
      `kepler --version` / image tag `v0.14.3`; `scaphandre --version` v1.0.3 and the
      `scaphandre prometheus` or `scaphandre json` command line).
- [ ] Prometheus version and scrape config (targets, `scrape_interval`, timestamps stored).
      Raw Scaphandre `/metrics` scrapes have no sample timestamps and are refused by the
      adapter; scrape through Prometheus (or an equivalent that attaches timestamps).
- [ ] A workload with a recognisable container or process name and known start/end times.

## Commands to run

Run the exporters and Prometheus first, let the workload run over at least a few scrape
intervals, then fetch with TraceCarbon. Use a throwaway database so demo data cannot mix
with real imports. Adjust URL, window start/end, step and identity flags to your host.

A copy-ready example scrape config is in
[`deploy/validation/prometheus.yml`](../deploy/validation/prometheus.yml). It
is an example with placeholder targets and ports only: it was not run
against live Kepler or Scaphandre exporters on the maintainer host. Replace
the placeholders, then validate it with
`promtool check config deploy/validation/prometheus.yml` if you have
Prometheus.

### Kepler (one zone per query)

```bash
export TRACECARBON_DB=data/live-validation.db
tracecarbon --version
tracecarbon status --db "$TRACECARBON_DB"

tracecarbon fetch kepler \
  --url http://127.0.0.1:9090 \
  --start 2027-01-01T12:00:00Z \
  --end 2027-01-01T12:05:00Z \
  --step 15s \
  --metric kepler_container_cpu_joules_total \
  --zone package \
  --source-version v0.14.3 \
  --db "$TRACECARBON_DB" \
  --out captures/kepler-package-snapshot.txt \
  --preview
```

Do **not** combine Kepler `zone` values (`package`, `core`, `uncore`, `dram`, `psys`
overlap; see [MEASUREMENT_AND_ATTRIBUTION.md](MEASUREMENT_AND_ATTRIBUTION.md)). To show
another zone, run a separate fetch with a different `--zone` and label it as a separate
observation, not an additional total.

### Scaphandre (one metric per query)

Host power (default metric):

```bash
tracecarbon fetch scaphandre \
  --url http://127.0.0.1:9090 \
  --start 2027-01-01T12:00:00Z \
  --end 2027-01-01T12:05:00Z \
  --step 15s \
  --metric scaph_host_power_microwatts \
  --host <sanitized-host-name> \
  --source-version v1.0.3 \
  --db "$TRACECARBON_DB" \
  --out captures/scaphandre-host-power-snapshot.txt \
  --preview
```

Host energy counter, then process power (if `--containers` is enabled and the process
metric is exposed):

```bash
tracecarbon fetch scaphandre \
  --url http://127.0.0.1:9090 \
  --start 2027-01-01T12:00:00Z \
  --end 2027-01-01T12:05:00Z \
  --step 15s \
  --metric scaph_host_energy_microjoules \
  --host <sanitized-host-name> \
  --source-version v1.0.3 \
  --db "$TRACECARBON_DB" \
  --out captures/scaphandre-host-energy-snapshot.txt \
  --preview

tracecarbon fetch scaphandre \
  --url http://127.0.0.1:9090 \
  --start 2027-01-01T12:00:00Z \
  --end 2027-01-01T12:05:00Z \
  --step 15s \
  --metric scaph_process_power_consumption_microwatts \
  --source-version v1.0.3 \
  --db "$TRACECARBON_DB" \
  --out captures/scaphandre-process-power-snapshot.txt \
  --preview
```

Optional: also capture the Scaphandre JSON exporter array (if using the JSON exporter) and
import it with `tracecarbon import scaphandre-json <file> --host <sanitized-host-name>`; keep
it as a separate capture from the Prometheus-path fetch.

The API equivalents are `POST /api/v1/fetch/kepler` and `POST /api/v1/fetch/scaphandre`
(see [API.md](API.md) and [EXAMPLES.md](EXAMPLES.md)); the CLI commands above are the
primary record.

## Sanitization before sharing

Prometheus labels and Scaphandre JSON reports can contain hostnames, user names, process
command lines and container/pod names. Replace them consistently before attaching anything
to an issue or commit. Keep the metric names, label keys, timestamps, values and zone values.

- [ ] Hostnames, node names, pod/container names, namespaces, process `exe` paths and PIDs:
      replace with stable placeholders such as `host-a`, `pod-a`, `container-a`, `exe-a`.
- [ ] `cmdline` / process arguments: remove them entirely or leave only `[redacted]`;
      never include tokens, API keys, connection strings or email addresses.
- [ ] Remove `Authorization`, bearer tokens, Prometheus basic-auth URLs, proxy strings.
- [ ] Replace the real database path with a neutral path.
- [ ] Re-import the sanitized capture to confirm it still parses; the label values must not
      matter to the parser, only the metric/label structure, sample count and timestamps.
- [ ] If a capture cannot be safely sanitized, keep the shape (metric names, label keys,
      synthetic values) and state clearly that it is a shape-faithful synthetic fixture
      derived from the live session, not raw live evidence.

## Evidence to record

Copy the sanitized `--out` snapshots and the status/export output into the issue (or a PR
under `tests/fixtures/` when turning them into regression fixtures). Do not present a
synthetic fixture as live output.

1. `tracecarbon status --db "$TRACECARBON_DB"` after the imports: stored counts and schema.
2. Stored observations with their evidence class and source, for example the observation
   export (CSV columns include `observation_id`, `source`, `source_version`, `adapter`,
   `measurement_type`, `value`, `unit`, `evidence_class`, `collection_method`,
   `quality_grade`, `quality_warnings`, `quality_limitations`, `raw_extra`):

   ```bash
   tracecarbon export observations --db "$TRACECARBON_DB" \
     --out captures/stored-observations.csv
   ```

   Expect: `kepler-prometheus` rows as `measured`; `scaphandre-prometheus` host
   energy/power as `measured` and process power as `estimated` (quality `low`). If any row
   differs, record it as a mismatch rather than editing the expectation silently.
3. Fetcher JSON summaries (`--preview` or the printed summary): query URL (sanitized), PromQL,
   query start/end/step, series/sample counts, inserted/duplicate counts, sources,
   evidence classes.
4. The exporter version output and the exact flags used (redact secrets from flags).
5. Any parser refusal or mismatch, with the exact error text and the minimal sanitized
   capture that reproduces it. Add a fixture test under `tests/` for each confirmed
   mismatch (positive and negative cases) before changing parser behavior.

## Record template (comment on issue #16)

To gather host facts and versions first, run:

```bash
bash scripts/collect-live-validation-bundle.sh captures/validation-bundle [data/live-validation.db]
```

It writes `environment.txt`, `host-check.txt`, `tool-versions.txt`, an optional
`tracecarbon-status.txt`, a checklist and this record template into the output directory.
It does **not** run exporters, read energy counters or sanitize snapshots; review every file
and sanitize snapshots separately before attaching anything (the status file includes the
database path). Note that `tool-versions.txt` only records binaries found on `PATH`.

```markdown
### Live validation record

- Date (UTC):
- Host / OS / kernel / arch / bare metal or VM:
- RAPL/powercap path and readable: yes/no
- BTF/eBPF available: yes/no
- Kepler version / flags:
- Scaphandre version / flags:
- Prometheus version / scrape interval / config notes:
- Workload (container/process, sanitized name, run window):
- Commands run: (exact `tracecarbon fetch ...` lines)
- `tracecarbon status` output:
- Stored rows (source, adapter, measurement_type, evidence_class, quality):
- Fetcher summaries (series/samples/inserted/duplicates):
- Sanitized captures attached:
- Mismatches / limitations observed:
- Fixture tests added (if any):
```

If the run cannot be performed, comment with the host blocker instead and keep the issue
open. A capture that only proves Prometheus plumbing (for example a synthetic exporter) is
not live validation of Kepler or Scaphandre.
