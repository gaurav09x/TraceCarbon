"""Application service layer shared by the CLI and the HTTP API.

Keeping orchestration here means the CLI and API exercise exactly the same code paths.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

from .adapters import AdapterError, ImportOptions, adapter_info
from .allocation import AllocationPolicyError, allocate, get_policy, policy_registry_info
from .correlation import correlate_span
from .export import allocation_runs_csv, allocations_csv, observations_csv, traces_csv, unattributed_csv
from .fetch import KeplerFetchResult, ScaphandreFetchResult
from .schemas import (
    ALLOCATION_BASIS,
    ALLOCATION_POLICY_ID,
    AllocationRecord,
    AllocationRun,
    CorrelationStatus,
    EvidenceClass,
    MeasurementObservation,
    MeasurementType,
    SCIReport,
    SpanRecord,
    ensure_utc,
    utcnow,
)
from .sci import calculate_sci
from .storage import Database

__all__ = [
    "ADAPTER_PARSERS",
    "AllocationRunNotFound",
    "allocation_by_service",
    "allocation_policies_payload",
    "allocation_run_detail",
    "allocation_summary",
    "correlation_summary",
    "export_allocation_runs_csv",
    "export_allocations_csv",
    "export_observations_csv",
    "export_traces_csv",
    "export_unattributed_csv",
    "import_kepler_fetch",
    "import_scaphandre_fetch",
    "ingest_observations",
    "list_services",
    "list_traces",
    "observation_correlation",
    "observation_coverage",
    "overview",
    "run_allocation",
    "trace_detail",
]

# adapter id -> parser function. Filled at import time from the adapters package.
from .adapters import PARSERS as ADAPTER_PARSERS  # noqa: E402

# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _joules_from_observation(obs: MeasurementObservation) -> float:
    if obs.measurement_type == MeasurementType.energy:
        return obs.normalized_value
    if obs.measurement_type == MeasurementType.power:
        return obs.normalized_value * obs.duration_seconds()
    return 0.0


def _window_from_db(db: Database) -> tuple[datetime | None, datetime | None]:
    row = db.conn.execute("SELECT MIN(start_time) AS mn, MAX(end_time) AS mx FROM spans").fetchone()
    if not row or row["mn"] is None:
        return None, None
    return datetime.fromisoformat(row["mn"]), datetime.fromisoformat(row["mx"])


def _percentile(values: list[float], q: float) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return ordered[0]
    k = (len(ordered) - 1) * q
    lower = int(k)
    upper = min(lower + 1, len(ordered) - 1)
    frac = k - lower
    return ordered[lower] + (ordered[upper] - ordered[lower]) * frac


# ---------------------------------------------------------------------------
# ingestion / import
# ---------------------------------------------------------------------------


def ingest_observations(db: Database, observations: list[MeasurementObservation]) -> dict[str, Any]:
    inserted, duplicates = db.insert_observations(observations)
    sources = sorted({o.source for o in observations})
    classes = sorted({(o.evidence_class.value if o.evidence_class else "unknown") for o in observations})
    return {
        "inserted": inserted,
        "duplicates_skipped": duplicates,
        "total_parsed": len(observations),
        "sources": sources,
        "evidence_classes": classes,
        "synthetic": "synthetic" in classes,
    }


def import_text(
    db: Database,
    adapter_id: str,
    text: str,
    *,
    options: ImportOptions | None = None,
) -> dict[str, Any]:
    parser = ADAPTER_PARSERS.get(adapter_id)
    if parser is None:
        known = ", ".join(sorted(ADAPTER_PARSERS))
        raise AdapterError(f"unknown or non-import adapter {adapter_id!r}. Available: {known}")
    opts = options or ImportOptions()
    observations = parser(text, opts)
    result = ingest_observations(db, observations)
    preview = [_observation_brief(o) for o in observations[:20]]
    return {**result, "adapter": adapter_id, "preview": preview, "preview_truncated": len(observations) > 20}


def import_kepler_fetch(
    db: Database,
    fetched: KeplerFetchResult,
    *,
    options: ImportOptions | None = None,
    saved_path: str | None = None,
) -> dict[str, Any]:
    """Import a fetched Kepler snapshot through the same pure parser as file import.

    The fetch provenance (query URL, PromQL, range and step) is merged into each
    observation's ``raw_reference.extra``; the adapter's own fields win on key clashes.
    """
    base = options or ImportOptions()
    opts = replace(
        base,
        metric=fetched.metric,
        zone=fetched.zone,
        source_file=saved_path if saved_path is not None else base.source_file,
        raw_extra={**base.raw_extra, **fetched.provenance()},
    )
    return import_text(db, "kepler-prometheus", fetched.snapshot, options=opts)


def import_scaphandre_fetch(
    db: Database,
    fetched: ScaphandreFetchResult,
    *,
    options: ImportOptions | None = None,
    saved_path: str | None = None,
) -> dict[str, Any]:
    """Import a fetched Scaphandre snapshot through the same pure parser as file import.

    The chosen metric is pinned from the fetch result. Fetch provenance (query
    URL, PromQL, range and step) is merged into each observation's
    ``raw_reference.extra``; the adapter's own fields win on key clashes.
    """
    base = options or ImportOptions()
    opts = replace(
        base,
        metric=fetched.metric,
        source_file=saved_path if saved_path is not None else base.source_file,
        raw_extra={**base.raw_extra, **fetched.provenance()},
    )
    return import_text(db, "scaphandre-prometheus", fetched.snapshot, options=opts)


def _observation_brief(o: MeasurementObservation) -> dict[str, Any]:
    return {
        "observation_id": o.observation_id,
        "source": o.source,
        "measurement_type": o.measurement_type.value,
        "value": o.value,
        "unit": o.unit,
        "normalized_value": o.normalized_value,
        "normalized_unit": o.normalized_unit,
        "evidence_class": o.evidence_class.value if o.evidence_class else None,
        "method": o.method.value,
        "period_start": o.period_start.isoformat(),
        "period_end": o.period_end.isoformat(),
        "target": o.target.model_dump(exclude_none=True),
        "quality_grade": o.quality.grade.value,
        "warnings": o.quality.warnings,
    }


def observation_coverage(
    obs: MeasurementObservation, observations: list[MeasurementObservation]
) -> dict[str, Any]:
    """Describe stored-window coverage and gaps for the observation's exact series.

    The series is every stored observation with the same source, measurement type and
    target identity. Missing intervals are gaps *between* merged windows of that series.
    Nothing is claimed before the first or after the last stored window.
    """
    target_key = obs.target.model_dump_json()
    series = sorted(
        (
            o
            for o in observations
            if o.source == obs.source
            and o.measurement_type == obs.measurement_type
            and o.target.model_dump_json() == target_key
        ),
        key=lambda o: (o.period_start, o.period_end, o.observation_id),
    )
    merged: list[list[datetime]] = []
    for o in series:
        if merged and o.period_start <= merged[-1][1]:
            if o.period_end > merged[-1][1]:
                merged[-1][1] = o.period_end
        else:
            merged.append([o.period_start, o.period_end])
    gaps: list[dict[str, Any]] = []
    for (_, previous_end), (next_start, _) in zip(merged, merged[1:], strict=False):
        if next_start > previous_end:
            gaps.append(
                {
                    "start": previous_end.isoformat(),
                    "end": next_start.isoformat(),
                    "duration_seconds": (next_start - previous_end).total_seconds(),
                    "note": "No stored window of this series covers this interval.",
                }
            )
    max_gaps = 20
    series_start = series[0].period_start
    series_end = max(o.period_end for o in series)
    covered_seconds = sum((end - start).total_seconds() for start, end in merged)
    elapsed_seconds = max(0.0, (series_end - series_start).total_seconds())
    missing_seconds = sum(float(g["duration_seconds"]) for g in gaps)
    return {
        "series": {
            "source": obs.source,
            "measurement_type": obs.measurement_type.value,
            "target": obs.target.model_dump(exclude_none=True),
        },
        "series_observations": len(series),
        "series_start": series_start.isoformat(),
        "series_end": series_end.isoformat(),
        "covered_seconds": covered_seconds,
        "missing_seconds": missing_seconds,
        "coverage_ratio": (covered_seconds / elapsed_seconds) if elapsed_seconds > 0 else 1.0,
        "missing_intervals": gaps[:max_gaps],
        "missing_intervals_total": len(gaps),
        "missing_intervals_truncated": len(gaps) > max_gaps,
        "note": (
            "Missing intervals are gaps between consecutive stored windows with the same source, "
            "measurement type and exact target. Nothing is known about time before the first or after "
            "the last stored window; a gap in this ledger is not proof that no energy was used."
        ),
    }


def observation_correlation(db: Database, obs: MeasurementObservation) -> dict[str, Any]:
    """Find traces whose spans correlate with (or are ambiguous because of) this observation."""
    observations = db.all_observations()
    spans = db.all_spans()
    spans_by_trace: dict[str, list[SpanRecord]] = defaultdict(list)
    for span in spans:
        spans_by_trace[span.trace_id].append(span)
    correlated_spans = 0
    ambiguous_spans = 0
    by_trace: dict[str, dict[str, Any]] = {}
    for span in spans:
        corr = correlate_span(span, observations)
        if any(m.observation_id == obs.observation_id for m in corr.matches):
            correlated_spans += 1
            group = spans_by_trace[span.trace_id]
            roots = [s for s in group if s.parent_span_id is None]
            root = min(roots or group, key=lambda s: (s.start_time, s.span_id))
            entry = by_trace.get(span.trace_id)
            if entry is None:
                entry = {
                    "trace_id": span.trace_id,
                    "root_name": root.name,
                    "root_service": root.service_name,
                    "start_time": min(s.start_time for s in group).isoformat(),
                    "end_time": max(s.end_time for s in group).isoformat(),
                    "span_count": len(group),
                    "services": sorted({s.service_name for s in group}),
                    "correlated_spans": 0,
                }
                by_trace[span.trace_id] = entry
            entry["correlated_spans"] += 1
        elif (
            corr.status == CorrelationStatus.ambiguous
            and obs.observation_id in corr.candidate_observation_ids
        ):
            ambiguous_spans += 1
    ordered = sorted(by_trace.values(), key=lambda t: (t["start_time"], t["trace_id"]), reverse=True)
    max_traces = 20
    return {
        "correlated_spans": correlated_spans,
        "ambiguous_spans": ambiguous_spans,
        "traces_total": len(ordered),
        "traces": ordered[:max_traces],
        "traces_truncated": len(ordered) > max_traces,
        "note": (
            "Spans listed here currently correlate with this observation under the stored-data rules "
            "(strongest shared identity tier, half-open time overlap, no competing observation). "
            "Correlation is derived on demand and is not stored evidence. Ambiguous spans have this "
            "observation as a candidate but no single winner."
        ),
    }


# ---------------------------------------------------------------------------
# allocation
# ---------------------------------------------------------------------------


def run_allocation(
    db: Database,
    *,
    window_start: datetime | None = None,
    window_end: datetime | None = None,
    policy: str = ALLOCATION_POLICY_ID,
) -> tuple[AllocationRun, list[AllocationRecord]]:
    if window_start is not None:
        window_start = ensure_utc(window_start)
    if window_end is not None:
        window_end = ensure_utc(window_end)
    observations = db.all_observations(start=window_start, end=window_end)
    spans = db.all_spans(start=window_start, end=window_end)
    records, run = allocate(
        observations,
        spans,
        policy=policy,
        window_start=window_start,
        window_end=window_end,
    )
    touched_observation_ids = sorted(
        {r.observation_ids[0] for r in records if r.observation_ids}
        | {u.observation_id for u in run.unattributed}
        | {
            o.observation_id
            for o in observations
            if o.measurement_type in (MeasurementType.energy, MeasurementType.power)
            and o.normalized_value > 0
        }
    )
    db.replace_allocations(touched_observation_ids, records, run)
    return run, records


def allocation_summary(
    db: Database,
    *,
    trace_id: str | None = None,
    service: str | None = None,
    span_id: str | None = None,
) -> dict[str, Any]:
    clauses: list[str] = []
    params: list[Any] = []
    if trace_id:
        clauses.append("trace_id = ?")
        params.append(trace_id)
    if service:
        clauses.append("service_name = ?")
        params.append(service)
    if span_id:
        clauses.append("span_id = ?")
        params.append(span_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = db.conn.execute(f"SELECT * FROM allocations {where}", params).fetchall()
    if not rows:
        return {
            "scope": {"trace_id": trace_id, "service_name": service, "span_id": span_id},
            "allocated_joules": 0.0,
            "allocated_kwh": 0.0,
            "spans": 0,
            "traces": 0,
            "allocations": 0,
            "observation_ids": [],
            "policy": ALLOCATION_POLICY_ID,
            "policy_parameters": {},
            "basis": ALLOCATION_BASIS,
            "assumptions": [],
            "limitations": [],
            "note": "No allocation records exist for this scope. Run an allocation first.",
        }
    joules = sum(r["allocated_joules"] for r in rows)
    span_ids = {r["span_id"] for r in rows}
    trace_ids = {r["trace_id"] for r in rows}
    observation_ids = sorted({r["observation_id"] for r in rows})
    run_ids = sorted({r["run_id"] for r in rows})
    sample = AllocationRecord.model_validate_json(rows[0]["payload"])
    out: dict[str, Any] = {
        "scope": {"trace_id": trace_id, "service_name": service, "span_id": span_id},
        "allocated_joules": joules,
        "allocated_kwh": joules / 3_600_000.0,
        "spans": len(span_ids),
        "traces": len(trace_ids),
        "allocations": len(rows),
        "observation_ids": observation_ids,
        "run_ids": run_ids,
        "policy": sample.policy,
        "policy_parameters": sample.policy_parameters,
        "basis": sample.basis,
        "assumptions": sample.assumptions,
        "limitations": sample.limitations,
        "evidence_class": "allocated",
    }
    runs = {r.run_id: r for r in db.allocation_runs(limit=100)}
    related_runs = [runs[rid] for rid in run_ids if rid in runs]
    if related_runs:
        out["window_start"] = min(r.window_start for r in related_runs).isoformat()
        out["window_end"] = max(r.window_end for r in related_runs).isoformat()
        out["unattributed_joules_total"] = sum(r.unattributed_joules_total for r in related_runs)
        out["conservation_ratio"] = sum(r.allocated_joules_total for r in related_runs) / max(
            sum(r.matched_observation_joules for r in related_runs), 1e-12
        )
    return out


def _policy_provenance(
    policy_id: str,
    *,
    version: str | None = None,
    parameters: dict[str, Any] | None = None,
    basis: str | None = None,
    assumptions: list[str] | None = None,
    limitations: list[str] | None = None,
) -> dict[str, Any]:
    try:
        policy_def = get_policy(policy_id)
    except AllocationPolicyError:
        policy_def = None
    return {
        "policy": policy_id,
        "policy_version": version or (policy_def.version if policy_def else None),
        "policy_parameters": dict(parameters)
        if parameters is not None
        else (policy_def.parameter_values() if policy_def else {}),
        "basis": basis or (policy_def.basis if policy_def else None),
        "registered": policy_def is not None,
        "title": policy_def.title if policy_def else None,
        "assumptions": list(assumptions)
        if assumptions is not None
        else (list(policy_def.assumptions) if policy_def else []),
        "limitations": list(limitations)
        if limitations is not None
        else (list(policy_def.limitations) if policy_def else []),
    }


def allocation_by_service(
    db: Database,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    service: str | None = None,
    policy: str | None = None,
) -> dict[str, Any]:
    """Read-only per-service breakdown of current allocation shares across observation windows.

    Only current stored shares (``allocations``) and current unattributed slices
    (``allocation_unattributed``) are read; run history is not summed. Service rows are
    grouped by ``(service, policy)`` and windows by observation id, so shares from different
    policies or from replaced runs are never combined. ``start``/``end`` select observation
    windows that overlap the range; each reported window keeps its full observation bounds.
    """
    if start is not None:
        start = ensure_utc(start)
    if end is not None:
        end = ensure_utc(end)
    if start is not None and end is not None and end <= start:
        raise ValueError("end must be later than start")
    if policy is not None:
        get_policy(policy)  # unknown policy -> AllocationPolicyError (ValueError)

    scope = {
        "start": start.isoformat() if start else None,
        "end": end.isoformat() if end else None,
        "service_name": service,
        "policy": policy,
    }
    note = (
        "Current stored allocation shares grouped by service, policy and observation window. "
        "Shares are policy results, not measurements. Totals are reported per policy and are "
        "never summed across policies. Unattributed energy belongs to an observation window, "
        "not to a service; its service_name is the observation target's service label. "
        "Unallocated observations have allocatable energy but no current shares or "
        "unattributed slice."
    )

    share_where: list[str] = []
    share_params: list[Any] = []
    if start is not None:
        share_where.append("o.period_end > ?")
        share_params.append(start.isoformat())
    if end is not None:
        share_where.append("o.period_start < ?")
        share_params.append(end.isoformat())
    if service:
        share_where.append("a.service_name = ?")
        share_params.append(service)
    if policy:
        share_where.append("a.policy = ?")
        share_params.append(policy)
    share_where_sql = f"WHERE {' AND '.join(share_where)}" if share_where else ""
    share_rows = db.conn.execute(
        "SELECT a.*, o.period_start AS obs_period_start, o.period_end AS obs_period_end, "
        "o.source AS obs_source, o.evidence_class AS obs_evidence_class, o.payload AS obs_payload "
        "FROM allocations a JOIN observations o ON o.observation_id = a.observation_id "
        f"{share_where_sql} "
        "ORDER BY o.period_start, a.observation_id, a.service_name, a.span_id, a.allocation_id",
        share_params,
    ).fetchall()

    whole_alloc = {
        row["observation_id"]: float(row["j"] or 0.0)
        for row in db.conn.execute(
            "SELECT observation_id, SUM(allocated_joules) AS j FROM allocations GROUP BY observation_id"
        ).fetchall()
    }

    unattr_where: list[str] = []
    unattr_params: list[Any] = []
    if start is not None:
        unattr_where.append("window_end > ?")
        unattr_params.append(start.isoformat())
    if end is not None:
        unattr_where.append("window_start < ?")
        unattr_params.append(end.isoformat())
    if policy:
        unattr_where.append("policy = ?")
        unattr_params.append(policy)
    unattr_sql_where = f"WHERE {' AND '.join(unattr_where)}" if unattr_where else ""
    unattr_rows_scope = db.conn.execute(
        f"SELECT * FROM allocation_unattributed {unattr_sql_where} "
        "ORDER BY window_start, window_end, observation_id",
        unattr_params,
    ).fetchall()
    unattr_by_obs = {row["observation_id"]: row for row in unattr_rows_scope}
    unattr_rows_list = [row for row in unattr_rows_scope if not service or row["service_name"] == service]

    provenance_by_policy: dict[str, dict[str, Any]] = {}
    groups: dict[tuple[str, str], dict[str, Any]] = {}
    for row in share_rows:
        record = AllocationRecord.model_validate_json(row["payload"])
        pid = row["policy"]
        if pid not in provenance_by_policy:
            provenance_by_policy[pid] = _policy_provenance(
                pid,
                version=record.policy_version,
                parameters=record.policy_parameters,
                basis=record.basis,
                assumptions=record.assumptions,
                limitations=record.limitations,
            )
        group = groups.setdefault(
            (row["service_name"], pid),
            {"joules": 0.0, "spans": set(), "traces": set(), "allocations": 0, "windows": {}},
        )
        obs_id = row["observation_id"]
        window = group["windows"].setdefault(
            obs_id,
            {
                "observation": None,
                "period_start": row["obs_period_start"],
                "period_end": row["obs_period_end"],
                "source": row["obs_source"],
                "evidence_class": row["obs_evidence_class"] or None,
                "joules": 0.0,
                "spans": set(),
                "traces": set(),
                "allocations": 0,
                "run_ids": set(),
                "target_bases": set(),
                "quality_grades": set(),
            },
        )
        if window["observation"] is None:
            window["observation"] = MeasurementObservation.model_validate_json(row["obs_payload"])
        window["joules"] += record.allocated_joules
        window["spans"].add(record.span_id)
        window["traces"].add(record.trace_id)
        window["allocations"] += 1
        window["run_ids"].add(row["run_id"])
        window["target_bases"].add(record.target_basis.value)
        window["quality_grades"].add(record.quality.grade.value)
        group["joules"] += record.allocated_joules
        group["spans"].add(record.span_id)
        group["traces"].add(record.trace_id)
        group["allocations"] += 1

    services_out: list[dict[str, Any]] = []
    policy_alloc_totals: dict[str, float] = defaultdict(float)
    policy_services: dict[str, set[str]] = defaultdict(set)
    policy_spans: dict[str, set[str]] = defaultdict(set)
    policy_alloc_counts: dict[str, int] = defaultdict(int)
    policy_window_obs: dict[str, set[str]] = defaultdict(set)
    for (svc, pid), group in groups.items():
        provenance = provenance_by_policy[pid]
        windows_out: list[dict[str, Any]] = []
        incomplete_windows = 0
        for obs_id, w in group["windows"].items():
            obs = w["observation"]
            energy = _joules_from_observation(obs) if obs is not None else 0.0
            obs_alloc_total = whole_alloc.get(obs_id, 0.0)
            unattr_row = unattr_by_obs.get(obs_id)
            unattr_joules = float(unattr_row["joules"]) if unattr_row is not None else 0.0
            matched = obs_alloc_total + unattr_joules
            incomplete = unattr_joules > 0.0
            if incomplete:
                incomplete_windows += 1
            windows_out.append(
                {
                    "observation_id": obs_id,
                    "window_start": w["period_start"],
                    "window_end": w["period_end"],
                    "observation_source": w["source"],
                    "observation_evidence_class": w["evidence_class"],
                    "observation_energy_joules": energy,
                    "observation_allocated_joules_total": obs_alloc_total,
                    "unattributed_joules": unattr_joules,
                    "conservation_ratio": (obs_alloc_total / matched) if matched > 0 else 0.0,
                    "fully_attributed": (not incomplete) and obs_alloc_total > 0.0,
                    "allocated_joules": w["joules"],
                    "allocated_kwh": w["joules"] / 3_600_000.0,
                    "share_fraction_of_observation": (w["joules"] / energy) if energy > 0 else 0.0,
                    "spans": len(w["spans"]),
                    "traces": len(w["traces"]),
                    "allocations": w["allocations"],
                    "run_ids": sorted(w["run_ids"]),
                    "target_bases": sorted(w["target_bases"]),
                    "quality_grades": sorted(w["quality_grades"]),
                }
            )
        windows_out.sort(key=lambda x: (x["window_start"], x["window_end"], x["observation_id"]))
        for w in windows_out:
            policy_window_obs[pid].add(w["observation_id"])
        services_out.append(
            {
                "service_name": svc,
                "policy": pid,
                "policy_version": provenance["policy_version"],
                "policy_parameters": provenance["policy_parameters"],
                "basis": provenance["basis"],
                "evidence_class": "allocated",
                "allocated_joules": group["joules"],
                "allocated_kwh": group["joules"] / 3_600_000.0,
                "spans": len(group["spans"]),
                "traces": len(group["traces"]),
                "allocations": group["allocations"],
                "windows": windows_out,
                "incomplete_windows": incomplete_windows,
                "assumptions": provenance["assumptions"],
                "limitations": provenance["limitations"],
            }
        )
        policy_alloc_totals[pid] += group["joules"]
        policy_services[pid].add(svc)
        policy_spans[pid] |= group["spans"]
        policy_alloc_counts[pid] += group["allocations"]
    services_out.sort(key=lambda x: (-x["allocated_joules"], x["service_name"], x["policy"]))

    for row in unattr_rows_list:
        pid = row["policy"]
        if pid not in provenance_by_policy:
            provenance_by_policy[pid] = _policy_provenance(pid, version=row["policy_version"])
        policy_window_obs[pid].add(row["observation_id"])

    observations = db.all_observations(start=start, end=end)
    obs_by_id = {o.observation_id: o for o in observations}
    unattr_out: list[dict[str, Any]] = []
    for row in unattr_rows_list:
        obs = obs_by_id.get(row["observation_id"])
        joules = float(row["joules"])
        energy = _joules_from_observation(obs) if obs is not None else 0.0
        unattr_out.append(
            {
                "observation_id": row["observation_id"],
                "service_name": row["service_name"],
                "window_start": row["window_start"],
                "window_end": row["window_end"],
                "unattributed_joules": joules,
                "unattributed_kwh": joules / 3_600_000.0,
                "observation_energy_joules": energy,
                "observation_allocated_joules_total": whole_alloc.get(row["observation_id"], 0.0),
                "run_id": row["run_id"],
                "policy": row["policy"],
                "policy_version": row["policy_version"],
            }
        )

    allocated_obs_ids = {
        row["observation_id"]
        for row in db.conn.execute("SELECT DISTINCT observation_id FROM allocations").fetchall()
    }
    unattributed_obs_ids = {
        row["observation_id"]
        for row in db.conn.execute("SELECT DISTINCT observation_id FROM allocation_unattributed").fetchall()
    }
    unallocated: list[dict[str, Any]] = []
    for o in observations:
        if (
            o.measurement_type not in (MeasurementType.energy, MeasurementType.power)
            or o.normalized_value <= 0
        ):
            continue
        if o.observation_id in allocated_obs_ids or o.observation_id in unattributed_obs_ids:
            continue
        label = o.target.service_name or o.target.label()
        if service and label != service:
            continue
        unallocated.append(
            {
                "observation_id": o.observation_id,
                "service_name": label,
                "source": o.source,
                "window_start": o.period_start.isoformat(),
                "window_end": o.period_end.isoformat(),
                "observation_evidence_class": (o.evidence_class.value if o.evidence_class else None),
                "observation_energy_joules": _joules_from_observation(o),
                "reason": (
                    "no current allocation shares or unattributed slice: run an allocation, or the "
                    "observation was skipped (for example as an overlapping window for the same target)"
                ),
            }
        )
    unallocated.sort(key=lambda x: (x["window_start"], x["observation_id"]))

    all_policies = sorted(provenance_by_policy)
    unattr_totals: dict[str, float] = defaultdict(float)
    unattr_incomplete: dict[str, set[str]] = defaultdict(set)
    for row in unattr_rows_list:
        unattr_totals[row["policy"]] += float(row["joules"])
        unattr_incomplete[row["policy"]].add(row["observation_id"])

    totals_out: list[dict[str, Any]] = []
    for pid in all_policies:
        provenance = provenance_by_policy[pid]
        allocated = policy_alloc_totals.get(pid, 0.0)
        unattributed = unattr_totals.get(pid, 0.0)
        matched = allocated + unattributed
        incomplete_obs = unattr_incomplete.get(pid, set())
        totals_out.append(
            {
                "policy": pid,
                "policy_version": provenance["policy_version"],
                "policy_parameters": provenance["policy_parameters"],
                "basis": provenance["basis"],
                "allocated_joules": allocated,
                "allocated_kwh": allocated / 3_600_000.0,
                "unattributed_joules": unattributed,
                "unattributed_kwh": unattributed / 3_600_000.0,
                "matched_observation_joules": matched,
                "conservation_ratio": (allocated / matched) if matched > 0 else 0.0,
                "services": len(policy_services.get(pid, set())),
                "spans": len(policy_spans.get(pid, set())),
                "allocations": policy_alloc_counts.get(pid, 0),
                "windows": len(policy_window_obs.get(pid, set()) | incomplete_obs),
                "incomplete_windows": len(incomplete_obs),
            }
        )

    return {
        "scope": scope,
        "evidence_class": "allocated",
        "note": note,
        "mixed_policies": len(all_policies) > 1,
        "policies": [provenance_by_policy[pid] for pid in all_policies],
        "totals_by_policy": totals_out,
        "services": services_out,
        "unattributed": unattr_out,
        "unallocated_observations": unallocated,
    }


class AllocationRunNotFound(LookupError):
    """Raised when an allocation run id is not present in the database."""


def allocation_run_detail(
    db: Database,
    run_id: str,
    *,
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Read-only detail of one archived allocation run and its per-run shares.

    Shares come from ``allocation_history`` and are never combined with current shares
    or with other runs. Runs recorded before archive migration that had already been
    overwritten may have a run payload but no archived shares; the response then has an
    empty ``allocations`` list and ``total`` 0.
    """
    run = db.get_allocation_run(run_id)
    if run is None:
        raise AllocationRunNotFound(f"allocation run {run_id!r} not found")
    records, total = db.query_allocation_history(run_id=run_id, limit=limit, offset=offset)
    return {
        "run": run.model_dump(mode="json"),
        "allocations": [record.model_dump(mode="json") for record in records],
        "total": total,
        "limit": limit,
        "offset": offset,
        "note": (
            "Per-run allocation shares archived at run time. Shares are policy results, not "
            "measurements, and are never summed across runs, policies or observation windows. "
            "Runs whose per-span shares were overwritten before the archive migration may "
            "report zero archived shares."
        ),
    }


# ---------------------------------------------------------------------------
# CSV exports (read-only)
# ---------------------------------------------------------------------------


def _export_window(start: datetime | None, end: datetime | None) -> tuple[datetime | None, datetime | None]:
    if start is not None:
        start = ensure_utc(start)
    if end is not None:
        end = ensure_utc(end)
    if start is not None and end is not None and end <= start:
        raise ValueError("end must be later than start")
    return start, end


def export_observations_csv(
    db: Database,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    source: str | None = None,
    host: str | None = None,
    container_id: str | None = None,
    service: str | None = None,
    measurement_type: str | None = None,
    evidence_class: str | None = None,
) -> str:
    """Read-only CSV of stored observations, oldest window first.

    ``start``/``end`` select observations whose windows overlap the half-open range;
    each exported row keeps its full stored window. Rows are filtered by the source
    measurement's own ``service_name`` target when ``service`` is given. ``host``
    matches ``host_name`` or ``host_id``, and ``container_id`` matches ``container_id``.
    """
    start, end = _export_window(start, end)
    if measurement_type is not None:
        try:
            MeasurementType(measurement_type)
        except ValueError as exc:
            raise ValueError(f"unknown measurement_type {measurement_type!r}") from exc
    if evidence_class is not None:
        try:
            EvidenceClass(evidence_class)
        except ValueError as exc:
            raise ValueError(f"unknown evidence_class {evidence_class!r}") from exc
    rows = db.export_observations(
        source=source or None,
        host=host or None,
        container_id=container_id or None,
        service=service or None,
        measurement_type=measurement_type,
        evidence_class=evidence_class,
        start=start,
        end=end,
    )
    return observations_csv(rows)


def export_allocation_runs_csv(
    db: Database,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    policy: str | None = None,
    run_id: str | None = None,
) -> str:
    """Export full run summaries ordered by creation time and id, including runs without shares."""
    start, end = _export_window(start, end)
    if policy is not None:
        get_policy(policy)
    if run_id and db.get_allocation_run(run_id) is None:
        raise AllocationRunNotFound(f"allocation run {run_id!r} not found")
    return allocation_runs_csv(db.export_allocation_runs(start=start, end=end, policy=policy, run_id=run_id))


def export_allocations_csv(
    db: Database,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    service: str | None = None,
    policy: str | None = None,
    source: str | None = None,
    run_id: str | None = None,
) -> str:
    """Read-only CSV of allocation shares, ordered by observation window.

    Without ``run_id`` only the current shares table is read (run history is never
    summed). With ``run_id`` the archived shares of that one run are read instead; the
    run must exist, and a run without archived shares yields a header-only CSV. Each
    share is labelled with its policy and joined to its stored observation for source,
    window, method/evidence class and the reported/normalized values. ``start``/``end``
    select observations whose windows overlap the range; rows keep full windows.
    """
    start, end = _export_window(start, end)
    if policy is not None:
        get_policy(policy)  # unknown policy -> AllocationPolicyError (ValueError)
    if run_id:
        if db.get_allocation_run(run_id) is None:
            raise AllocationRunNotFound(f"allocation run {run_id!r} not found")
        rows = db.export_allocation_history(
            run_id=run_id,
            service=service or None,
            policy=policy or None,
            source=source or None,
            start=start,
            end=end,
        )
    else:
        rows = db.export_allocations(
            service=service or None, policy=policy or None, source=source or None, start=start, end=end
        )
    return allocations_csv(rows)


def export_unattributed_csv(
    db: Database,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    service: str | None = None,
    policy: str | None = None,
    source: str | None = None,
    run_id: str | None = None,
) -> str:
    """Read-only CSV of unattributed slices per observation window and policy.

    Without ``run_id`` current unattributed slices are exported. With ``run_id`` the
    unattributed slices recorded in that run's append-only payload are exported instead
    and joined to whatever observations survive. The run must exist.
    """
    start, end = _export_window(start, end)
    if policy is not None:
        get_policy(policy)
    if run_id:
        run = db.get_allocation_run(run_id)
        if run is None:
            raise AllocationRunNotFound(f"allocation run {run_id!r} not found")
        rows = db.export_run_unattributed(
            run,
            service=service or None,
            policy=policy or None,
            source=source or None,
            start=start,
            end=end,
        )
    else:
        rows = db.export_unattributed(
            service=service or None, policy=policy or None, source=source or None, start=start, end=end
        )
    return unattributed_csv(rows)


def export_traces_csv(
    db: Database,
    *,
    service: str | None = None,
    status: str | None = None,
    search: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    order: str = "desc",
) -> str:
    """Read-only CSV of stored trace summaries matching ``list_traces`` filters.

    Exports the full filtered selection without pagination, ordered deterministically by
    ``(start_time <order>, trace_id ASC)``. Allocated energy columns report only the current
    stored ``allocations`` table total per trace.
    """
    start, end = _export_window(start, end)
    if status is not None and status not in ("ok", "error"):
        raise ValueError("status must be 'ok' or 'error'")
    if order not in ("asc", "desc"):
        raise ValueError("order must be 'asc' or 'desc'")
    if search is not None and len(search) > 120:
        raise ValueError("search must be at most 120 characters")
    total_spans = db.count_spans()
    if total_spans == 0:
        return traces_csv([])
    summaries, _total = list_traces(
        db,
        service=service or None,
        status=status or None,
        search=search or None,
        start=start,
        end=end,
        order=order,
        limit=max(1, total_spans),
        offset=0,
    )
    return traces_csv(summaries)


# ---------------------------------------------------------------------------
# overview
# ---------------------------------------------------------------------------


def overview(db: Database) -> dict[str, Any]:
    span_row = db.conn.execute(
        "SELECT COUNT(*) AS c, COUNT(DISTINCT trace_id) AS t, COUNT(DISTINCT service_name) AS s, "
        "MIN(start_time) AS mn, MAX(end_time) AS mx FROM spans"
    ).fetchone()
    error_spans = int(
        db.conn.execute("SELECT COUNT(*) AS c FROM spans WHERE status_code = 'STATUS_CODE_ERROR'").fetchone()[
            "c"
        ]
    )

    observations = db.all_observations()
    obs_by_class: dict[str, dict[str, float]] = defaultdict(
        lambda: {"count": 0.0, "joules": 0.0, "carbon_g": 0.0}
    )
    sources: dict[str, dict[str, Any]] = {}
    for o in observations:
        cls = o.evidence_class.value if o.evidence_class else "unknown"
        bucket = obs_by_class[cls]
        bucket["count"] += 1
        if o.measurement_type in (MeasurementType.energy, MeasurementType.power):
            j = _joules_from_observation(o)
            bucket["joules"] += j
        if o.measurement_type == MeasurementType.carbon_emissions:
            bucket["carbon_g"] += o.normalized_value
        src = sources.setdefault(
            o.source,
            {
                "source": o.source,
                "observations": 0,
                "evidence_classes": set(),
                "measurement_types": set(),
                "normalized_joules": 0.0,
                "latest_period_end": None,
            },
        )
        src["observations"] += 1
        src["evidence_classes"].add(cls)
        src["measurement_types"].add(o.measurement_type.value)
        if o.measurement_type in (MeasurementType.energy, MeasurementType.power):
            src["normalized_joules"] += _joules_from_observation(o)
        if src["latest_period_end"] is None or o.period_end > src["latest_period_end"]:
            src["latest_period_end"] = o.period_end

    runs = db.allocation_runs(limit=1)
    latest_run: AllocationRun | None = runs[0] if runs else None
    latest_alloc = (
        db.conn.execute(
            "SELECT COUNT(*) AS allocations, COUNT(DISTINCT span_id) AS spans, COUNT(DISTINCT trace_id) AS traces, "
            "COALESCE(SUM(allocated_joules), 0) AS joules FROM allocations WHERE run_id = ?",
            (latest_run.run_id,),
        ).fetchone()
        if latest_run
        else None
    )
    sci_row = db.conn.execute(
        "SELECT COUNT(*) AS c, SUM(CASE WHEN status = 'complete' THEN 1 ELSE 0 END) AS complete FROM sci_reports"
    ).fetchone()

    span_count = int(span_row["c"] or 0)
    synthetic_present = "synthetic" in obs_by_class
    return {
        "generated_at": utcnow().isoformat(),
        "totals": {
            "spans": span_count,
            "traces": int(span_row["t"] or 0),
            "services": int(span_row["s"] or 0),
            "error_spans": error_spans,
            "observations": len(observations),
            "sci_reports": int(sci_row["c"] or 0),
            "sci_reports_complete": int(sci_row["complete"] or 0),
            "allocation_runs": int(
                db.conn.execute("SELECT COUNT(*) AS c FROM allocation_runs").fetchone()["c"]
            ),
            "allocations": int(db.conn.execute("SELECT COUNT(*) AS c FROM allocations").fetchone()["c"]),
        },
        "time_range": {
            "spans_start": span_row["mn"],
            "spans_end": span_row["mx"],
        },
        "observations_by_evidence_class": {k: dict(v) for k, v in sorted(obs_by_class.items())},
        "sources": [
            {
                **v,
                "evidence_classes": sorted(v["evidence_classes"]),
                "measurement_types": sorted(v["measurement_types"]),
                "latest_period_end": v["latest_period_end"].isoformat() if v["latest_period_end"] else None,
            }
            for v in sorted(sources.values(), key=lambda x: x["source"])
        ],
        "synthetic_data_present": synthetic_present,
        "synthetic_notice": (
            "Some stored measurements are SYNTHETIC FIXTURES generated for demonstration. They are not "
            "measurements of any real system."
            if synthetic_present
            else None
        ),
        "latest_allocation_run": latest_run.model_dump(mode="json") if latest_run else None,
        "latest_allocation_totals": (
            {
                "allocations": float(latest_alloc["allocations"]),
                "spans": float(latest_alloc["spans"]),
                "traces": float(latest_alloc["traces"]),
                "allocated_joules": float(latest_alloc["joules"] or 0.0),
            }
            if latest_alloc
            else None
        ),
    }


# ---------------------------------------------------------------------------
# services
# ---------------------------------------------------------------------------


def list_services(
    db: Database, *, start: datetime | None = None, end: datetime | None = None
) -> list[dict[str, Any]]:
    spans = db.all_spans(start=start, end=end)
    observations = db.all_observations()
    by_service: dict[str, list[SpanRecord]] = defaultdict(list)
    for s in spans:
        by_service[s.service_name].append(s)

    alloc_by_service: dict[str, dict[str, float]] = defaultdict(
        lambda: {"joules": 0.0, "spans": 0.0, "allocations": 0.0}
    )
    for row in db.conn.execute(
        "SELECT service_name, SUM(allocated_joules) AS j, COUNT(DISTINCT span_id) AS s, COUNT(*) AS c "
        "FROM allocations GROUP BY service_name"
    ).fetchall():
        alloc_by_service[row["service_name"]] = {
            "joules": float(row["j"] or 0.0),
            "spans": float(row["s"] or 0),
            "allocations": float(row["c"] or 0),
        }

    out: list[dict[str, Any]] = []
    for service, group in by_service.items():
        durations = [s.duration_ms for s in group]
        errors = sum(1 for s in group if s.status_code == "STATUS_CODE_ERROR")
        corr_counts: dict[str, int] = defaultdict(int)
        for s in group:
            c = correlate_span(s, observations)
            corr_counts[c.status.value] += 1
        alloc = alloc_by_service.get(service, {"joules": 0.0, "spans": 0.0, "allocations": 0.0})
        identities: dict[str, set[str]] = defaultdict(set)
        for s in group:
            for key in ("container_id", "container_name", "host_name", "k8s_pod_name", "service_instance_id"):
                val = getattr(s.resource, key)
                if val:
                    identities[key].add(str(val))
        out.append(
            {
                "service_name": service,
                "service_namespace": next(
                    (s.resource.service_namespace for s in group if s.resource.service_namespace), None
                ),
                "spans": len(group),
                "traces": len({s.trace_id for s in group}),
                "errors": errors,
                "error_rate": errors / len(group) if group else 0.0,
                "p50_duration_ms": _percentile(durations, 0.5),
                "p95_duration_ms": _percentile(durations, 0.95),
                "first_seen": min(s.start_time for s in group).isoformat(),
                "last_seen": max(s.end_time for s in group).isoformat(),
                "correlation": {
                    "correlated": corr_counts.get("correlated", 0),
                    "ambiguous": corr_counts.get("ambiguous", 0),
                    "unmatched": corr_counts.get("unmatched", 0),
                },
                "allocated_joules": alloc["joules"],
                "allocated_spans": alloc["spans"],
                "allocations": alloc["allocations"],
                "identities": {k: sorted(v)[:5] for k, v in identities.items()},
            }
        )
    out.sort(key=lambda x: (-x["spans"], x["service_name"]))
    return out


# ---------------------------------------------------------------------------
# traces
# ---------------------------------------------------------------------------


def _trace_alloc_totals(db: Database) -> dict[str, float]:
    rows = db.conn.execute(
        "SELECT trace_id, SUM(allocated_joules) AS j FROM allocations GROUP BY trace_id"
    ).fetchall()
    return {r["trace_id"]: float(r["j"] or 0.0) for r in rows}


def list_traces(
    db: Database,
    *,
    service: str | None = None,
    status: str | None = None,
    search: str | None = None,
    start: datetime | None = None,
    end: datetime | None = None,
    order: str = "desc",
    limit: int = 25,
    offset: int = 0,
) -> tuple[list[dict[str, Any]], int]:
    if order not in ("asc", "desc"):
        raise ValueError("order must be 'asc' or 'desc'")
    direction = "ASC" if order == "asc" else "DESC"
    clauses: list[str] = []
    params: list[Any] = []
    if start:
        clauses.append("s.start_time >= ?")
        params.append(ensure_utc(start).isoformat())
    if end:
        clauses.append("s.end_time <= ?")
        params.append(ensure_utc(end).isoformat())
    if service:
        clauses.append(
            "EXISTS (SELECT 1 FROM spans s2 WHERE s2.trace_id = s.trace_id AND s2.service_name = ?)"
        )
        params.append(service)
    if status == "error":
        clauses.append(
            "EXISTS (SELECT 1 FROM spans s3 WHERE s3.trace_id = s.trace_id AND s3.status_code = 'STATUS_CODE_ERROR')"
        )
    elif status == "ok":
        clauses.append(
            "NOT EXISTS (SELECT 1 FROM spans s3 WHERE s3.trace_id = s.trace_id AND s3.status_code = 'STATUS_CODE_ERROR')"
        )
    if search:
        clauses.append(
            "EXISTS (SELECT 1 FROM spans s4 WHERE s4.trace_id = s.trace_id AND s4.name LIKE ? ESCAPE '\\')"
        )
        escaped = search.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params.append(f"%{escaped}%")
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    grouped = db.conn.execute(
        f"""
        SELECT s.trace_id AS trace_id, MIN(s.start_time) AS start_time, MAX(s.end_time) AS end_time,
               COUNT(*) AS span_count
        FROM spans s {where}
        GROUP BY s.trace_id
        ORDER BY start_time {direction}, s.trace_id
        LIMIT ? OFFSET ?
        """,
        [*params, limit, offset],
    ).fetchall()
    total = int(
        db.conn.execute(
            f"SELECT COUNT(*) AS c FROM (SELECT s.trace_id FROM spans s {where} GROUP BY s.trace_id)",
            params,
        ).fetchone()["c"]
    )
    if not grouped:
        return [], total

    trace_ids = [r["trace_id"] for r in grouped]
    placeholders = ",".join("?" * len(trace_ids))
    rows = db.conn.execute(f"SELECT * FROM spans WHERE trace_id IN ({placeholders})", trace_ids).fetchall()
    spans_by_trace: dict[str, list[SpanRecord]] = defaultdict(list)
    for row in rows:
        spans_by_trace[row["trace_id"]].append(Database._row_to_span(row))

    allocations = _trace_alloc_totals(db)
    observations = db.all_observations()
    summaries: list[dict[str, Any]] = []
    for g in grouped:
        tid = g["trace_id"]
        spans = spans_by_trace.get(tid, [])
        roots = [s for s in spans if s.parent_span_id is None]
        root = min(roots or spans, key=lambda s: (s.start_time, s.span_id))
        errors = sum(1 for s in spans if s.status_code == "STATUS_CODE_ERROR")
        start_t = datetime.fromisoformat(g["start_time"])
        end_t = datetime.fromisoformat(g["end_time"])
        corr: dict[str, int] = defaultdict(int)
        for s in spans:
            corr[correlate_span(s, observations).status.value] += 1
        summaries.append(
            {
                "trace_id": tid,
                "root_name": root.name,
                "root_service": root.service_name,
                "root_kind": root.kind,
                "start_time": g["start_time"],
                "end_time": g["end_time"],
                "duration_ms": max(0.0, (end_t - start_t).total_seconds() * 1000.0),
                "span_count": len(spans),
                "services": sorted({s.service_name for s in spans}),
                "error_count": errors,
                "status": "error" if errors else "ok",
                "allocated_joules": allocations.get(tid, 0.0),
                "correlation": {
                    "correlated": corr.get("correlated", 0),
                    "ambiguous": corr.get("ambiguous", 0),
                    "unmatched": corr.get("unmatched", 0),
                },
            }
        )
    return summaries, total


def trace_detail(db: Database, trace_id: str) -> dict[str, Any] | None:
    spans = db.trace_spans(trace_id)
    if not spans:
        return None
    observations = db.all_observations()
    allocs, _ = db.query_allocations(trace_id=trace_id, limit=1000, offset=0)
    alloc_by_span: dict[str, list[AllocationRecord]] = defaultdict(list)
    for a in allocs:
        alloc_by_span[a.span_id].append(a)

    span_models: list[dict[str, Any]] = []
    for s in spans:
        corr = correlate_span(s, observations)
        span_allocs = alloc_by_span.get(s.span_id, [])
        allocated = sum(a.allocated_joules for a in span_allocs)
        span_models.append(
            {
                "span": s.model_dump(mode="json"),
                "correlation": corr.model_dump(mode="json"),
                "allocations": [a.model_dump(mode="json") for a in span_allocs],
                "allocated_joules": allocated,
                "allocated_share_of_trace": 0.0,
            }
        )
    total_allocated = sum(m["allocated_joules"] for m in span_models)
    for m in span_models:
        m["allocated_share_of_trace"] = (
            (m["allocated_joules"] / total_allocated) if total_allocated > 0 else 0.0
        )
    start_t = min(s.start_time for s in spans)
    end_t = max(s.end_time for s in spans)
    roots = [s for s in spans if s.parent_span_id is None]
    root = min(roots or spans, key=lambda s: (s.start_time, s.span_id))
    corr_totals: dict[str, int] = defaultdict(int)
    for m in span_models:
        corr_totals[m["correlation"]["status"]] += 1
    return {
        "trace_id": trace_id,
        "root": {
            "span_id": root.span_id,
            "name": root.name,
            "service_name": root.service_name,
            "start_time": start_t.isoformat(),
            "end_time": end_t.isoformat(),
            "duration_ms": (end_t - start_t).total_seconds() * 1000.0,
            "status": "error" if any(s.status_code == "STATUS_CODE_ERROR" for s in spans) else "ok",
        },
        "span_count": len(spans),
        "services": sorted({s.service_name for s in spans}),
        "correlation_totals": {
            "correlated": corr_totals.get("correlated", 0),
            "ambiguous": corr_totals.get("ambiguous", 0),
            "unmatched": corr_totals.get("unmatched", 0),
        },
        "allocated_joules_total": total_allocated,
        "allocated_note": (
            "Allocated values are shares of an observation produced by the "
            f"{', '.join(sorted({a.policy for a in allocs})) or ALLOCATION_POLICY_ID} policy. "
            "They are not measurements of these spans. Because overlapping spans share energy, summing "
            "the per-span shares equals the energy allocated to the trace, not the sum of independent costs."
        ),
        "spans": span_models,
    }


# ---------------------------------------------------------------------------
# correlation summary
# ---------------------------------------------------------------------------


def correlation_summary(
    db: Database, *, start: datetime | None = None, end: datetime | None = None, service: str | None = None
) -> dict[str, Any]:
    spans = db.all_spans(service_name=service, start=start, end=end)
    observations = db.all_observations()
    status_counts: dict[str, int] = defaultdict(int)
    basis_counts: dict[str, int] = defaultdict(int)
    by_service: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    for s in spans:
        c = correlate_span(s, observations)
        status_counts[c.status.value] += 1
        if c.basis is not None and c.status != CorrelationStatus.unmatched:
            basis_counts[c.basis.value] += 1
        by_service[s.service_name][c.status.value] += 1
        by_service[s.service_name]["total"] += 1
    return {
        "spans_considered": len(spans),
        "observations_available": len(observations),
        "status_counts": {k: status_counts.get(k, 0) for k in ("correlated", "ambiguous", "unmatched")},
        "basis_counts": dict(basis_counts),
        "by_service": {k: dict(v) for k, v in sorted(by_service.items())},
        "policy_note": (
            "Correlation is a derived, on-demand result. A span counts as correlated when a stored observation "
            "matches its resource identity and overlaps its time window."
        ),
    }


# ---------------------------------------------------------------------------
# SCI
# ---------------------------------------------------------------------------


def create_sci_report(db: Database, request: Any) -> SCIReport:
    report = calculate_sci(request)
    db.save_sci_report(report)
    return report


def storage_status(db: Database) -> dict[str, Any]:
    return {
        "schema_version": db.schema_version(),
        "spans": db.count_spans(),
        "observations": int(db.conn.execute("SELECT COUNT(*) AS c FROM observations").fetchone()["c"]),
        "allocations": int(db.conn.execute("SELECT COUNT(*) AS c FROM allocations").fetchone()["c"]),
        "allocation_runs": int(db.conn.execute("SELECT COUNT(*) AS c FROM allocation_runs").fetchone()["c"]),
        "sci_reports": int(db.conn.execute("SELECT COUNT(*) AS c FROM sci_reports").fetchone()["c"]),
        "db_path": db.path,
    }


def utc_range(days: int = 0) -> tuple[datetime, datetime]:
    end = datetime.now(UTC)
    return end - timedelta(days=days), end


def make_identity_options(data: dict[str, Any]) -> ImportOptions:
    allowed = set(ImportOptions.__dataclass_fields__)
    clean = {k: v for k, v in data.items() if k in allowed and v not in (None, "")}
    for int_field in ("process_pid",):
        if int_field in clean:
            clean[int_field] = int(clean[int_field])
    return ImportOptions(**clean)


def adapters_payload() -> list[dict[str, Any]]:
    return adapter_info()


def allocation_policies_payload() -> dict[str, Any]:
    return policy_registry_info()
