"""Import a GMT v5.0 run and its single-run phase statistics. No GMT code is used."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from typing import Any

from ..schemas import (
    MeasurementMethod,
    MeasurementObservation,
    MeasurementType,
    QualityAssessment,
    QualityGrade,
    RawReference,
    ResourceIdentity,
)
from .base import AdapterError, AdapterInfo, ImportOptions, register

ADAPTER_ID = "green-metrics-tool-export"
_SENSOR = "psu_energy_ac_mcp_machine"
_MODEL = "psu_energy_ac_xgboost_machine"
_CONTAINER = "psu_energy_cgroup_container"
_RUNTIME = "[RUNTIME]"
_EPOCH = datetime(1970, 1, 1, tzinfo=UTC)

INFO = register(
    AdapterInfo(
        id=ADAPTER_ID,
        name="Green Metrics Tool runtime energy",
        kind="import",
        status="available",
        source="Green Metrics Tool",
        source_version_checked="v5.0 (2026-12-09)",
        license="AGPL-3.0 (upstream). Imports exported data only.",
        capabilities=[
            "Reads a single run's [RUNTIME] totals in microjoules from saved GMT API responses.",
            "Separates MCP meter readings, XGBoost estimates and container estimates.",
        ],
        limitations=[
            "No AGPL-3.0 code is included. This adapter does not run GMT or contact its API.",
            "Requires a host identity and matching run and phase statistics. Only the host and GMT container names are used.",
            "Container shares overlap the machine total. Do not sum the two scopes.",
        ],
        required_permissions=["Read access to the saved JSON file."],
        sample_command="tracecarbon import green-metrics-tool-export runtime.json --host demo-host",
        documentation_url="https://docs.green-coding.io/docs/measuring/measuring-containers/",
    )
)


def _object(value: Any, field: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise AdapterError(f"GMT: expected an object for {field}")
    return value


def _timestamp(value: Any) -> datetime:
    if type(value) is not int:
        raise AdapterError("GMT: expected an integer Unix timestamp in microseconds")
    try:
        return _EPOCH + timedelta(microseconds=value)
    except OverflowError as exc:
        raise AdapterError("GMT: timestamp out of range") from exc


def _window(run: dict[str, Any]) -> tuple[datetime, datetime]:
    phases = run.get("phases")
    if not isinstance(phases, list):
        raise AdapterError("GMT: missing run phases")
    runtime = [p for p in phases if _object(p, "phase").get("name") == _RUNTIME]
    if len(runtime) != 1:
        raise AdapterError("GMT: expected exactly one [RUNTIME] phase")
    start, end = _timestamp(runtime[0].get("start")), _timestamp(runtime[0].get("end"))
    if start >= end:
        raise AdapterError("GMT: runtime end must be later than start")
    return start, end


def _energy(detail: Any, run_id: str) -> float:
    runs = _object(_object(detail, "detail").get("data"), "detail data")
    if list(runs) != [run_id]:
        raise AdapterError("GMT: expected energy for the same single run")
    # The single-run endpoint calls the scalar 'mean', even for a TOTAL metric.
    value = _object(runs[run_id], "run statistic").get("mean")
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not 0 <= value <= 2**63 - 1:
        raise AdapterError("GMT: expected a finite, non-negative energy total in uJ")
    return float(value)


def parse(text: str, options: ImportOptions) -> list[MeasurementObservation]:
    """Parse the data objects from /v2/run and /v1/phase_stats/single for one GMT run."""
    if not ((options.host_name or "").strip() or (options.host_id or "").strip()):
        raise AdapterError("GMT: supply --host or --host-id to identify the measurement machine")
    try:
        doc = _object(json.loads(text), "export")
    except (ValueError, RecursionError) as exc:
        raise AdapterError("GMT: invalid JSON export") from exc
    synthetic = doc.get("synthetic", False)
    if not isinstance(synthetic, bool):
        raise AdapterError("GMT: synthetic must be a boolean")
    run = _object(doc.get("run"), "run")
    if run.get("failed"):
        raise AdapterError("GMT: cannot import a failed run")
    stats = _object(doc.get("phase_stats"), "phase_stats")
    run_id = run.get("id")
    if not isinstance(run_id, str) or not run_id.strip() or stats.get("comparison_identifiers") != [run_id]:
        raise AdapterError("GMT: run.id must match the single phase_stats comparison identifier")
    start, end = _window(run)
    phases = _object(stats.get("data"), "phase_stats.data")
    metrics = _object(_object(phases.get(_RUNTIME), _RUNTIME).get("data"), "runtime metrics")
    observations = []
    for metric in (_SENSOR, _MODEL, _CONTAINER):
        if metric not in metrics or (options.metric is not None and options.metric != metric):
            continue
        entry = _object(metrics[metric], metric)
        if entry.get("type") != "TOTAL" or entry.get("unit") != "uJ":
            raise AdapterError(f"GMT: {metric} must be a TOTAL in uJ")
        details = _object(entry.get("data"), f"{metric} details")
        container = metric == _CONTAINER
        if not details or (not container and set(details) != {"[MACHINE]"}):
            raise AdapterError(f"GMT: unexpected or missing details for {metric}")
        for name, detail in sorted(details.items()):
            if not name.strip() or (container and name == "[MACHINE]"):
                raise AdapterError("GMT: invalid container name")
            direct = metric == _SENSOR and not synthetic
            if synthetic:
                method = MeasurementMethod.synthetic_fixture
            elif direct:
                method = MeasurementMethod.measured_hardware_counter
            else:
                method = MeasurementMethod.modeled_estimate
            if container:
                description = "GMT CPU-share estimate of machine energy above baseline for this container."
            elif metric == _SENSOR:
                description = "GMT whole-machine AC energy from the MCP meter."
            else:
                description = "GMT whole-machine AC energy estimated by XGBoost."
            observations.append(
                MeasurementObservation(
                    source="green-metrics-tool",
                    source_version=options.source_version,
                    adapter=ADAPTER_ID,
                    measurement_type=MeasurementType.energy,
                    value=_energy(detail, run_id),
                    unit="uJ",
                    target=ResourceIdentity(
                        host_name=options.host_name,
                        host_id=options.host_id,
                        container_name=name if container else None,
                    ),
                    period_start=start,
                    period_end=end,
                    method=method,
                    direct_measurement=direct,
                    collection_method=description,
                    quality=QualityAssessment(
                        grade=QualityGrade.unknown,
                        warnings=["Synthetic fixture, not a real measurement."] if synthetic else [],
                        limitations=[
                            "Runtime total, not a per-request value. The importer supplies host identity.",
                            "Container estimates overlap machine totals. Do not add them together.",
                        ],
                    ),
                    raw_reference=RawReference(
                        source_file=options.source_file,
                        imported_from=ADAPTER_ID,
                        extra={
                            "run_id": run_id,
                            "phase": _RUNTIME,
                            "metric": metric,
                            "detail_name": name,
                            "synthetic": synthetic,
                        },
                    ),
                )
            )
    if not observations:
        raise AdapterError("GMT: no supported runtime energy totals matched the selected metric")
    return observations
