"""Deterministic CSV serialization for observations, allocation details and run summaries.

The exports deliberately keep evidence categories in separate tables:

* observations carry the reported value/unit, the normalized base unit, method,
  evidence class, quality and identity as stored;
* allocations carry current shares from one policy per observation, together with
  the observation window, source and evidence class they were derived from;
* unattributed slices carry energy that an allocation run could not attribute to
  a span, tied to the observation window and policy;
* run summaries preserve each policy result with its own window and archive status.

No function here turns a power observation into energy or sums shares across
policies or observation windows. Formatting is locale-independent: UTF-8, LF line
endings, minimal quoting and Python's shortest round-trip float representation.
"""

from __future__ import annotations

import csv
import io
import json
from collections.abc import Iterable, Sequence
from datetime import UTC, datetime
from typing import Any

from .schemas import AllocationRecord, AllocationRun, MeasurementObservation

OBSERVATION_COLUMNS: tuple[str, ...] = (
    "observation_id",
    "schema_version",
    "source",
    "source_version",
    "adapter",
    "measurement_type",
    "value",
    "unit",
    "normalized_value",
    "normalized_unit",
    "period_start",
    "period_end",
    "window_duration_seconds",
    "sampled_at",
    "direct_measurement",
    "method",
    "evidence_class",
    "collection_method",
    "quality_grade",
    "quality_warnings",
    "quality_limitations",
    "target_label",
    "service_name",
    "service_namespace",
    "service_instance_id",
    "deployment_environment",
    "host_name",
    "host_id",
    "container_id",
    "container_name",
    "k8s_pod_name",
    "k8s_namespace",
    "k8s_node_name",
    "k8s_container_name",
    "k8s_deployment_name",
    "process_pid",
    "process_owner",
    "cloud_provider",
    "cloud_region",
    "cloud_platform",
    "hardware",
    "raw_source_file",
    "raw_row",
    "raw_imported_from",
    "raw_extra",
    "created_at",
)

ALLOCATION_COLUMNS: tuple[str, ...] = (
    "allocation_id",
    "schema_version",
    "run_id",
    "policy",
    "policy_version",
    "policy_parameters",
    "observation_ids",
    "observation_source",
    "observation_period_start",
    "observation_period_end",
    "observation_measurement_type",
    "observation_value",
    "observation_unit",
    "observation_normalized_value",
    "observation_normalized_unit",
    "observation_evidence_class",
    "trace_id",
    "span_id",
    "service_name",
    "target_basis",
    "allocated_joules",
    "allocated_unit",
    "allocated_kwh",
    "evidence_class",
    "basis",
    "inputs",
    "quality_grade",
    "quality_warnings",
    "quality_limitations",
    "assumptions",
    "limitations",
    "engine_version",
    "computed_at",
)

ALLOCATION_RUN_COLUMNS: tuple[str, ...] = (
    "run_id",
    "schema_version",
    "created_at",
    "window_start",
    "window_end",
    "policy",
    "policy_version",
    "policy_parameters",
    "engine_version",
    "observations_considered",
    "observations_allocated",
    "observations_skipped",
    "spans_considered",
    "spans_allocated",
    "matched_observation_joules",
    "allocated_joules_total",
    "unattributed_joules_total",
    "archived_share_count",
    "share_history",
    "archived_observation_evidence_classes",
    "warnings",
)

UNATTRIBUTED_COLUMNS: tuple[str, ...] = (
    "observation_id",
    "window_start",
    "window_end",
    "service_name",
    "policy",
    "policy_version",
    "run_id",
    "unattributed_joules",
    "unattributed_kwh",
    "observation_source",
    "observation_measurement_type",
    "observation_evidence_class",
)

TRACE_COLUMNS: tuple[str, ...] = (
    "trace_id",
    "root_name",
    "root_service",
    "root_kind",
    "start_time",
    "end_time",
    "duration_ms",
    "span_count",
    "services",
    "error_count",
    "status",
    "correlated_spans",
    "ambiguous_spans",
    "unmatched_spans",
    "current_allocated_joules",
    "current_allocated_kwh",
)

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def _iso(value: datetime | None) -> str:
    if value is None:
        return ""
    if value.tzinfo is None:
        value = value.replace(tzinfo=UTC)
    return value.astimezone(UTC).isoformat()


def _cell(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return _iso(value)
    if isinstance(value, float):
        return repr(value)
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return str(value)


def _write_csv(columns: Sequence[str], rows: Iterable[Sequence[Any]]) -> str:
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, lineterminator="\n", quoting=csv.QUOTE_MINIMAL)
    writer.writerow(columns)
    for row in rows:
        writer.writerow([_cell(value) for value in row])
    return buffer.getvalue()


def _observation_row(o: MeasurementObservation) -> list[Any]:
    t = o.target
    return [
        o.observation_id,
        o.schema_version,
        o.source,
        o.source_version,
        o.adapter,
        o.measurement_type.value,
        o.value,
        o.unit,
        o.normalized_value,
        o.normalized_unit,
        o.period_start,
        o.period_end,
        o.duration_seconds(),
        o.sampled_at,
        o.direct_measurement,
        o.method.value,
        o.evidence_class.value if o.evidence_class else None,
        o.collection_method,
        o.quality.grade.value,
        o.quality.warnings,
        o.quality.limitations,
        o.target.label(),
        t.service_name,
        t.service_namespace,
        t.service_instance_id,
        t.deployment_environment,
        t.host_name,
        t.host_id,
        t.container_id,
        t.container_name,
        t.k8s_pod_name,
        t.k8s_namespace,
        t.k8s_node_name,
        t.k8s_container_name,
        t.k8s_deployment_name,
        t.process_pid,
        t.process_owner,
        t.cloud_provider,
        t.cloud_region,
        t.cloud_platform,
        o.hardware,
        o.raw_reference.source_file,
        o.raw_reference.row,
        o.raw_reference.imported_from,
        o.raw_reference.extra,
        o.created_at,
    ]


def observations_csv(observations: Iterable[MeasurementObservation]) -> str:
    """Serialize stored observations in the given order with a fixed header."""
    return _write_csv(OBSERVATION_COLUMNS, (_observation_row(o) for o in observations))


def _allocation_row(record: AllocationRecord, obs: MeasurementObservation | None) -> list[Any]:
    return [
        record.allocation_id,
        record.schema_version,
        record.run_id,
        record.policy,
        record.policy_version,
        record.policy_parameters,
        record.observation_ids,
        obs.source if obs else None,
        obs.period_start if obs else None,
        obs.period_end if obs else None,
        obs.measurement_type.value if obs else None,
        obs.value if obs else None,
        obs.unit if obs else None,
        obs.normalized_value if obs else None,
        obs.normalized_unit if obs else None,
        (obs.evidence_class.value if obs.evidence_class else None) if obs else None,
        record.trace_id,
        record.span_id,
        record.service_name,
        record.target_basis.value,
        record.allocated_joules,
        record.allocated_unit,
        record.allocated_joules / 3_600_000.0,
        record.evidence_class.value,
        record.basis,
        record.inputs,
        record.quality.grade.value,
        record.quality.warnings,
        record.quality.limitations,
        record.assumptions,
        record.limitations,
        record.engine_version,
        record.computed_at,
    ]


def allocations_csv(rows: Iterable[tuple[AllocationRecord, MeasurementObservation | None]]) -> str:
    """Serialize current allocation shares in the given order with a fixed header."""
    return _write_csv(ALLOCATION_COLUMNS, (_allocation_row(record, obs) for record, obs in rows))


def _allocation_run_row(run: AllocationRun, share_count: int, classes: list[str]) -> list[Any]:
    history = "present" if share_count else "missing" if run.spans_allocated else "no_shares"
    return [
        run.run_id,
        run.schema_version,
        run.created_at,
        run.window_start,
        run.window_end,
        run.policy,
        run.policy_version,
        run.policy_parameters,
        run.engine_version,
        run.observations_considered,
        run.observations_allocated,
        run.observations_skipped,
        run.spans_considered,
        run.spans_allocated,
        run.matched_observation_joules,
        run.allocated_joules_total,
        run.unattributed_joules_total,
        share_count,
        history,
        classes,
        run.warnings,
    ]


def allocation_runs_csv(rows: Iterable[tuple[AllocationRun, int, list[str]]]) -> str:
    """Serialize one independent policy result per run in the supplied order."""
    return _write_csv(ALLOCATION_RUN_COLUMNS, (_allocation_run_row(*row) for row in rows))


def unattributed_csv(rows: Iterable[dict[str, Any]]) -> str:
    """Serialize current unattributed slices in the given order with a fixed header.

    Each mapping must use the names in :data:`UNATTRIBUTED_COLUMNS`. ``unattributed_kwh``
    is derived as ``unattributed_joules / 3_600_000`` when not supplied.
    """
    prepared: list[list[Any]] = []
    for row in rows:
        values: list[Any] = []
        for column in UNATTRIBUTED_COLUMNS:
            if column == "unattributed_kwh" and "unattributed_kwh" not in row:
                values.append(float(row.get("unattributed_joules", 0.0)) / 3_600_000.0)
            else:
                values.append(row.get(column))
        prepared.append(values)
    return _write_csv(UNATTRIBUTED_COLUMNS, prepared)


def _safe_formula_text(value: Any) -> str:
    text = "" if value is None else str(value)
    if text.startswith(_FORMULA_PREFIXES):
        return f"'{text}"
    return text


def _trace_row(summary: dict[str, Any]) -> list[Any]:
    corr = summary.get("correlation") or {}
    allocated_j = float(summary.get("allocated_joules") or 0.0)
    raw_services = summary.get("services") or []
    safe_services = [_safe_formula_text(s) for s in raw_services]
    return [
        _safe_formula_text(summary.get("trace_id")),
        _safe_formula_text(summary.get("root_name")),
        _safe_formula_text(summary.get("root_service")),
        _safe_formula_text(summary.get("root_kind")),
        summary.get("start_time"),
        summary.get("end_time"),
        float(summary.get("duration_ms") or 0.0),
        int(summary.get("span_count") or 0),
        safe_services,
        int(summary.get("error_count") or 0),
        summary.get("status"),
        int(corr.get("correlated") or 0),
        int(corr.get("ambiguous") or 0),
        int(corr.get("unmatched") or 0),
        allocated_j,
        allocated_j / 3_600_000.0,
    ]


def traces_csv(traces: Iterable[dict[str, Any]]) -> str:
    """Serialize trace summaries in the supplied deterministic order with a fixed header.

    ``current_allocated_joules`` and ``current_allocated_kwh`` reflect only the current
    stored ``allocations`` shares for each trace (policy results, never direct measurements,
    and never summed across archived allocation runs). Free-text string columns neutralize
    leading spreadsheet formula triggers (``=``, ``+``, ``-``, ``@``, tab, CR).
    """
    return _write_csv(TRACE_COLUMNS, (_trace_row(item) for item in traces))
