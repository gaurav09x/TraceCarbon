# Product Differentiation

## Thesis

Existing tools answer two different questions separately:

* **Observability** answers *which request was slow and why* using traces.
* **Energy/carbon measurement** answers *how much energy did this host, container or run use*.

Nobody in the open-source, local-first space answers **"what is the defensible evidence that
this request (or service) used this much energy, and what SCI draft follows from it?"**

TraceCarbon is the **evidence ledger** between the two. It is deliberately narrow: ingest
telemetry and measurement snapshots, correlate them by identity and time, allocate with an
explicit policy, and produce an SCI draft that shows its work.

## Five commitments that define the product

1. **Evidence before numbers.** Every observation carries its evidence class
   (`measured` / `estimated` / `synthetic`), method, source, version, unit, period, quality
   grade, warnings and limitations. The UI and API never show a figure without its class.
2. **Never lie about precision.** Allocations are labelled `allocated`, not measured.
   Missing SCI inputs produce `incomplete`, not zero. Synthetic demo data is labelled
   everywhere it can appear (banner, badges, report text).
3. **Conservative correlation.** Identity is matched by strength:
   `container_id > pod_name > host_name > service_name`. Conflicts refuse the match.
   Container-scoped energy never attaches to spans that don't name that container.
4. **Versioned, accountable allocation.** Policies are registered under versioned ids.
   `concurrent-equal-share/v1` (default) uses right-open slices and equal sharing among
   concurrently active eligible spans; `cpu-time-weighted/v1` offers the same sweep with
   per-span weights (recorded `tracecarbon.cpu_time_ms`, else a documented duration proxy)
   and says plainly that the weight is a model, not a measurement. Both conserve energy
   (`allocated + unattributed = observation energy`), record parameters, and publish a
   `medium` quality cap.
5. **Auditable SCI drafts, not certificates.** The report shows each input, its unit
   normalisation, each arithmetic step, warnings based on evidence class, a SHA-256 content
   hash and a disclaimer that the result is not a certification.

## Compared with alternatives

| When someone wants… | They reach for… | What TraceCarbon adds |
|---|---|---|
| Energy estimate of a Python run | CodeCarbon | A span-level ledger that imports CodeCarbon rows *as estimates* and shows which traces they overlap; no pretence that CodeCarbon is per-request. |
| Kubernetes container energy | Kepler dashboards | Trace correlation, conflict-aware identity matching, conservation accounting and SCI drafts built from Kepler deltas. |
| Host/process power on Linux | PowerJoular / Scaphandre | CSV / timestamped Prometheus snapshot import with sampling-gap flags and provenance. PowerJoular format only (no GPL code). Scaphandre host energy/power stays `measured`, per-process power is labelled `estimated` (CPU-share split), `cmdline` is redacted, and untimestamped `/metrics` scrapes are refused. |
| Container energy measurement for a scenario | Green Metrics Tool | Complementary: GMT measures a scenario; TraceCarbon imports [runtime totals](MEASUREMENT_AND_ATTRIBUTION.md#green-metrics-tool-v50) and keeps container estimates separate. |
| Trace-level energy allocation research | Spanergy | Maintained, tested, versioned policies (`concurrent-equal-share/v1` default, `cpu-time-weighted/v1`) with the same equal-share idea, recorded parameters and explicit unattributed accounting. |
| SCI formula calculation | Spreadsheet | Unit-safe calculation, refusal on missing inputs, evidence-class warnings, hashed report and Markdown export. |
| Cost/emissions cloud dashboards | Cloud provider tools | Local-first, open source, trace-level, with measurement source provenance instead of opaque aggregate estimates. |

## Anti-goals

* Not an APM replacement: no log storage, no alerting engine, no distributed query language.
* Not a carbon offset or ESG accounting platform: no offset subtraction, no supplier
  registry, no compliance certification.
* Not an automatic grid-intensity fetcher: `I` is always an explicit, attributable input.
* Not a hardware measurement agent: TraceCarbon does not read RAPMS/RAPL itself; it imports
  from tools that do, or receives their exported snapshots.
* Not a generic dashboard template: the interface is a calm, calibration-instrument style
  ledger, not a wall of gradient KPI cards.

## User experience principles

* **Calm technical aesthetic:** dark slate surfaces, monospace figures, tabular data,
  restrained green accent for verified/complete states, amber/red only for warnings and
  errors, no decorative gradients or illustrative fluff.
* **Evidence stamps over badges-for-decoration:** each evidence class has one consistent
  visual treatment used identically in tables, detail panels, reports and exports.
* **Every screen answers "how do we know this?"** — trace detail shows correlation status
  and allocation records per span; measurements show raw reference and quality; SCI
  workspace explains missing inputs rather than greying out a result.
* **Accessible and responsive:** skip link, landmarks, keyboard-operable rows, 4.5:1
  contrast, reduced-motion support, usable layouts from 375 px to wide desktop.
