# Standards and Compatibility

Checked 2026-12-27.

## Software Carbon Intensity (SCI)

| Item | Value used by TraceCarbon | Notes |
|---|---|---|
| Specification | GSF SCI Specification **v1.1.0** | <https://sci.greensoftware.foundation/> |
| International standard referenced | **ISO/IEC 21031:2024** | Reference only; TraceCarbon does not certify compliance. |
| Formula | `SCI = ((E × I) + M) / R` | Also rendered `O = E × I`, `C = O + M`, `SCI = C / R`. |
| Units | E in kWh; I in gCO2e/kWh; M in gCO2e; R is a count; result in gCO2e per functional unit | Auto-normalised from J/Wh/kJ/MJ/MWh, kgCO2e units, `kgCO2e/kWh`, `gCO2e/Wh`, etc. |
| Boundary | Caller-supplied string; stored in the report | Validated non-empty (min 3 chars). |
| Functional unit | Caller-supplied string; result unit is `gCO2e per <functional unit>` | Validated non-empty. |
| Period | ISO-8601 timestamps with `period_end > period_start` | Naive timestamps are treated as UTC. |
| Offsets | Not subtracted | No offsets field exists. |
| Incomplete inputs | `status = "incomplete"`, `result = null`, `missing_inputs = [...]` | No silent zero defaults for E, I or M. |
| Report integrity | `report_sha256` over canonical report content | Deterministic for identical inputs. |
| Report artefact | JSON via API and Markdown export | Includes steps, warnings, limitations, disclaimer. |

The disclaimer stored in every report:

> TraceCarbon performs an SCI calculation from user-supplied inputs following the formula in
> the GSF SCI specification v1.1.0 (reference: ISO/IEC 21031:2024). It does not certify
> compliance with ISO/IEC 21031:2024 or the GSF SCI specification, and its output is only as
> reliable as the supplied evidence.

## OpenTelemetry compatibility

### Ingest

* **Protocol:** OTLP/HTTP `ExportTraceServiceRequest` at `POST /v1/traces`.
* **Encoding:** `application/x-protobuf` and `application/json` (including OTLP JSON with
  hex-encoded `traceId`/`spanId` and camelCase field names). Decoded with
  `opentelemetry-proto` Python package (proto v1.12.0), not a bespoke parser.
* **Response:** protobuf `ExportTraceServiceResponse` or JSON `{"partialSuccess": {}}`.
  Malformed payloads return HTTP 400.
* **Duplicate delivery:** spans are keyed by `span_id`; re-sending is idempotent.

### Semantic conventions applied (v1.46.0)

Resource attributes mapped to `ResourceIdentity`:

| OTel attribute | TraceCarbon field |
|---|---|
| `service.name` | `service_name` |
| `service.namespace` | `service_namespace` |
| `service.instance.id` | `service_instance_id` |
| `deployment.environment.name` | `deployment_environment` |
| `host.name`, `host.id` | `host_name`, `host_id` |
| `container.id`, `container.name` | `container_id`, `container_name` |
| `k8s.pod.name`, `k8s.namespace.name`, `k8s.node.name`, `k8s.container.name`, `k8s.deployment.name` | `k8s_pod_name`, `k8s_namespace`, `k8s_node_name`, `k8s_container_name`, `k8s_deployment_name` |
| `process.pid`, `process.owner` | `process_pid`, `process_owner` |
| `cloud.provider`, `cloud.region`, `cloud.platform` | `cloud_provider`, `cloud_region`, `cloud_platform` |

Container runtime prefixes (`docker://`, `containerd://`, `cri-o://`, `cri-containerd://`,
`podman://`, `crio://`) are stripped so that `container.id` matches measurement-source
values.

### SCI for OpenTelemetry (pre-draft)

The GSF **SCI for OpenTelemetry** work is **Pre-Draft** as of 2026-12-27 (assembly
23 Jul – 31 Dec 2026; only Topic 1 has a consensus candidate). TraceCarbon therefore:

* does not emit, require or claim conformance with draft `sci.*` attributes;
* keeps its own versioned internal schema (`schema_version: "1.0"`) and policy ids;
* uses only stable OTel semantic conventions for identity and a documented allow-list of
  span attributes;
* will revisit this when stable conventions are published.

### Span attribute allow-list

By default only a reviewed allow-list of low-risk span attributes is stored
(`http.request.method`, `http.route`, `http.response.status_code`, `url.path`, `url.full`,
`url.scheme`, `server.address`, `rpc.system`, `rpc.service`, `rpc.method`, `db.system`,
`db.operation.name`, `db.collection.name`, `messaging.*`, `code.function`, `code.namespace`,
`error.type`, `exception.type`, `peer.service`, `tracecarbon.cpu_time_ms`,
`tracecarbon.workload`, and a few legacy `http.*` names). Keys matching sensitive patterns
are dropped even when `TRACECARBON_STORE_ALL_ATTRIBUTES=true`. See
[SECURITY.md](SECURITY.md) and `packages/tracecarbon/src/tracecarbon/otlp.py`.

## Measurement-source format compatibility

| Source | Format consumed | Version checked | Evidence class | Status |
|---|---|---|---|---|
| CodeCarbon | `emissions.csv` (comma-separated; `timestamp`, `duration`, `energy_consumed` or `cpu_energy`+`gpu_energy`+`ram_energy`) | v3.3.3 (2026-11-22); real v3.3.3 output imported 2026-12-29 | `estimated` | Available; `timestamp` is naive local wall-clock time, so pass `--utc-offset` on a non-UTC host |
| PowerJoular | system CSV (`Timestamp,CPU Usage,Total Power,CPU Power,GPU Power`) and process CSV (`Timestamp,CPU Usage,CPU Power`) | 2.0.0 (2026-12-03); real v2.0.0 Windows output imported 2026-12-29 | `measured` | Available (format only); process `-1.0000` sentinel samples are skipped and counted |
| Kepler | Prometheus text exposition snapshot of `kepler_container_cpu_joules_total` (or `--metric`), one `zone` per run; can be fetched from a Prometheus-compatible `/api/v1/query_range` endpoint by `tracecarbon fetch kepler` / `POST /api/v1/fetch/kepler` | v0.14.3 (2026-12-04); metric docs checked 2026-12-29; Prometheus HTTP API checked 2026-12-29 (v3.17.0, 2026-12-11) | `measured` | Available (file parser; fetcher unit-tested against a stub and exercised against a real Prometheus 3.17.0 on 2026-12-29; no live Kepler exporter run — it needs Linux RAPL/powercap + eBPF) |
| Generic JSON | documented array/object schema | internal v1 | caller declares method; class derived | Available |
| Scaphandre | Prometheus text exposition snapshot with timestamps for `scaph_host_energy_microjoules` (counter), `scaph_host_power_microwatts` (gauge), `scaph_process_power_consumption_microwatts` (gauge); optional `--metric` filter; snapshots can be fetched from a Prometheus-compatible `/api/v1/query_range` endpoint by `tracecarbon fetch scaphandre` / `POST /api/v1/fetch/scaphandre` (one selected metric per invocation), and JSON exporter report arrays are imported by `scaphandre-json` | v1.0.3 (2026-07-17); Prometheus HTTP API checked 2026-12-29 (v3.17.0, 2026-12-11); live fetch exercised against a real Prometheus 3.17.0 test exporter 2026-12-31 | `measured` (host energy/power); `estimated` (per-process power) | Available: `scaphandre-prometheus` (timestamped snapshots only; raw `/metrics` has no timestamps and is rejected), `scaphandre-json` (complete JSON exporter report array; host measured power, top consumers estimated power), and the explicit fetch (no live Scaphandre exporter run — it needs Linux RAPL/powercap) |
| Green Metrics Tool | [Single-run runtime statistics and phase window](MEASUREMENT_AND_ATTRIBUTION.md#green-metrics-tool-v50) | v5.0 (2026-12-09), checked 2027-01-02 | Meter readings and modelled estimates kept separate | Available (exported data only, no AGPL code) |
| Spanergy | enriched span attributes | arXiv:2607.24902 | n/a | **Planned** |

## API versioning

* HTTP API is mounted under `/api/v1`; the OTLP receiver is the protocol-standard
  `/v1/traces`.
* Every route is described in OpenAPI at `/openapi.json` and `/docs`.
* Responses that are computed (correlation, overview, allocation summary) say so in a
  `note` / `policy_note` / `allocated_note` field.
