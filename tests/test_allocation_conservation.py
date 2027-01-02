"""Deterministic seeded conservation and provenance tests across all allocation policies."""

from __future__ import annotations

import math
import random
from collections import defaultdict
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tracecarbon.allocation import (
    CPU_TIME_ATTRIBUTE,
    AllocationPolicy,
    AllocationPolicyError,
    _observation_energy_joules,
    allocate,
    allocation_policies,
)
from tracecarbon.schemas import (
    CorrelationBasis,
    EvidenceClass,
    MeasurementMethod,
    MeasurementObservation,
    MeasurementType,
    QualityAssessment,
    QualityGrade,
    RawReference,
    ResourceIdentity,
    SpanRecord,
)

BASE_TIME = datetime(2026, 4, 1, 10, 0, 0, tzinfo=UTC)
ALL_POLICIES: list[AllocationPolicy] = allocation_policies()
POLICY_IDS: list[str] = [p.id for p in ALL_POLICIES]
SEEDS: list[int] = list(range(100, 125))


def _make_identity(rng: random.Random, *, allow_unmatched: bool = False) -> ResourceIdentity:
    if allow_unmatched and rng.random() < 0.15:
        return ResourceIdentity(
            container_id="ctr-unmatched",
            host_name="host-unmatched",
            service_name="svc-unmatched",
        )
    tier = rng.choice(["container", "pod", "host", "service"])
    service = rng.choice(["api", "worker", "billing"])
    host = rng.choice(["node-a", "node-b"])
    if tier == "container":
        return ResourceIdentity(
            container_id=rng.choice(["ctr-1", "ctr-2"]),
            host_name=host,
            service_name=service,
        )
    if tier == "pod":
        return ResourceIdentity(
            k8s_pod_name=rng.choice(["pod-1", "pod-2"]),
            host_name=host,
            service_name=service,
        )
    if tier == "host":
        return ResourceIdentity(host_name=host, service_name=service)
    return ResourceIdentity(service_name=service)


def _generate_scenario(
    seed: int,
) -> tuple[list[MeasurementObservation], list[SpanRecord]]:
    rng = random.Random(seed)
    observations: list[MeasurementObservation] = []

    obs_count = rng.randint(1, 7)
    for idx in range(obs_count):
        target = _make_identity(rng)
        offset_s = rng.choice([0, 10, 20, 30, 45, 60, 75, 90])
        dur_s = rng.choice([5, 10, 15, 20, 30, 60])
        start = BASE_TIME + timedelta(seconds=offset_s)
        end = start + timedelta(seconds=dur_s)

        if rng.random() < 0.65:
            mtype = MeasurementType.energy
            unit = rng.choice(["uJ", "J", "kJ", "Wh", "kWh"])
            value = round(rng.uniform(0.5, 250.0), 4)
        else:
            mtype = MeasurementType.power
            unit = rng.choice(["mW", "W", "kW"])
            value = round(rng.uniform(0.25, 150.0), 4)

        if rng.random() < 0.5:
            direct = True
            method = MeasurementMethod.measured_hardware_counter
            evidence_class = EvidenceClass.measured
        else:
            direct = False
            method = MeasurementMethod.modeled_estimate
            evidence_class = EvidenceClass.estimated

        observations.append(
            MeasurementObservation(
                source=f"synth.{rng.choice(['kepler', 'scaphandre', 'gmt'])}",
                adapter="synthetic",
                measurement_type=mtype,
                value=value,
                unit=unit,
                target=target,
                period_start=start,
                period_end=end,
                direct_measurement=direct,
                method=method,
                evidence_class=evidence_class,
                collection_method="seeded property test",
                quality=QualityAssessment(
                    grade=rng.choice([QualityGrade.high, QualityGrade.medium, QualityGrade.low])
                ),
                raw_reference=RawReference(row=idx + 1),
            )
        )

    spans: list[SpanRecord] = []
    span_count = rng.randint(0, 16)
    for idx in range(span_count):
        resource = _make_identity(rng, allow_unmatched=True)
        service = resource.service_name or "api"
        if resource.service_name is None:
            resource = resource.model_copy(update={"service_name": service})

        # Occasionally include zero-duration spans to ensure they receive zero share cleanly.
        start_ms = rng.randint(-5_000, 130_000)
        dur_ms = 0 if rng.random() < 0.1 else rng.randint(50, 35_000)
        start = BASE_TIME + timedelta(milliseconds=start_ms)
        end = start + timedelta(milliseconds=dur_ms)

        attrs: dict[str, Any] = {}
        weight_kind = rng.choice(["valid_cpu", "missing", "zero", "negative", "bool", "str", "nan", "inf"])
        if weight_kind == "valid_cpu":
            attrs[CPU_TIME_ATTRIBUTE] = round(rng.uniform(0.1, 5000.0), 3)
        elif weight_kind == "zero":
            attrs[CPU_TIME_ATTRIBUTE] = 0.0
        elif weight_kind == "negative":
            attrs[CPU_TIME_ATTRIBUTE] = -12.5
        elif weight_kind == "bool":
            attrs[CPU_TIME_ATTRIBUTE] = True
        elif weight_kind == "str":
            attrs[CPU_TIME_ATTRIBUTE] = "not-a-number"
        elif weight_kind == "nan":
            attrs[CPU_TIME_ATTRIBUTE] = float("nan")
        elif weight_kind == "inf":
            attrs[CPU_TIME_ATTRIBUTE] = float("inf")

        parent_id = f"span-{idx - 1}" if idx > 0 and rng.random() < 0.3 else None
        spans.append(
            SpanRecord(
                trace_id=f"trace-{idx % 4}",
                span_id=f"span-{idx}",
                parent_span_id=parent_id,
                name=f"op-{idx}",
                kind="SPAN_KIND_SERVER",
                service_name=service,
                start_time=start,
                end_time=end,
                duration_ms=float(dur_ms),
                status_code="STATUS_CODE_OK",
                attributes=attrs,
                resource_attributes={"service.name": service},
                resource=resource,
            )
        )

    return observations, spans


@pytest.mark.parametrize("policy_def", ALL_POLICIES, ids=POLICY_IDS)
@pytest.mark.parametrize("seed", SEEDS)
def test_seeded_conservation_non_negativity_and_provenance(policy_def: AllocationPolicy, seed: int) -> None:
    observations, spans = _generate_scenario(seed)
    records, run = allocate(observations, spans, policy=policy_def.id)

    obs_energy = {obs.observation_id: _observation_energy_joules(obs) for obs in observations}

    # 1. Run-level conservation within floating-point tolerance.
    assert run.allocated_joules_total >= 0.0
    assert run.unattributed_joules_total >= 0.0
    assert run.matched_observation_joules >= 0.0
    assert 0.0 <= run.conservation_ratio <= 1.0 + 1e-12
    assert run.allocated_joules_total + run.unattributed_joules_total == pytest.approx(
        run.matched_observation_joules, rel=1e-9, abs=1e-9
    )

    records_sum = math.fsum(r.allocated_joules for r in records)
    unattr_sum = math.fsum(u.joules for u in run.unattributed)
    assert records_sum == pytest.approx(run.allocated_joules_total, rel=1e-9, abs=1e-9)
    assert unattr_sum == pytest.approx(run.unattributed_joules_total, rel=1e-9, abs=1e-9)

    # 2. Per-observation conservation, non-negativity, upper bounds, and provenance.
    alloc_by_obs: dict[str, float] = defaultdict(float)
    unattr_by_obs: dict[str, float] = defaultdict(float)
    for u in run.unattributed:
        assert u.joules >= 0.0
        assert math.isfinite(u.joules)
        assert u.joules <= obs_energy[u.observation_id] * (1.0 + 1e-9) + 1e-9
        unattr_by_obs[u.observation_id] += u.joules

    for r in records:
        assert math.isfinite(r.allocated_joules)
        assert r.allocated_joules > 0.0
        assert r.evidence_class == EvidenceClass.allocated
        assert r.evidence_class.value == "allocated"
        assert r.run_id == run.run_id
        assert r.policy == policy_def.id
        assert r.policy_version == policy_def.version
        assert r.policy_parameters == policy_def.parameter_values()
        assert r.basis == policy_def.basis
        assert r.engine_version == run.engine_version
        assert r.target_basis != CorrelationBasis.none
        assert len(r.observation_ids) == 1
        assert r.assumptions
        assert r.limitations
        assert "observation_source" in r.inputs
        assert "observation_energy_joules" in r.inputs
        assert "span_weight" in r.inputs
        assert "span_weight_source" in r.inputs
        assert "share_fraction_of_observation" in r.inputs

        oid = r.observation_ids[0]
        assert r.allocated_joules <= obs_energy[oid] * (1.0 + 1e-9) + 1e-9
        alloc_by_obs[oid] += r.allocated_joules

    allocated_obs_ids = set(alloc_by_obs) | set(unattr_by_obs)
    assert len(allocated_obs_ids) == run.observations_allocated
    for oid in allocated_obs_ids:
        assert alloc_by_obs[oid] + unattr_by_obs[oid] == pytest.approx(obs_energy[oid], rel=1e-9, abs=1e-9)

    # 3. Deterministic repeatability across identical inputs.
    records_again, run_again = allocate(observations, spans, policy=policy_def.id)
    assert run_again.allocated_joules_total == pytest.approx(run.allocated_joules_total, rel=1e-12, abs=1e-12)
    assert run_again.unattributed_joules_total == pytest.approx(
        run.unattributed_joules_total, rel=1e-12, abs=1e-12
    )
    first_pairs = {(r.observation_ids[0], r.span_id): r.allocated_joules for r in records}
    second_pairs = {(r.observation_ids[0], r.span_id): r.allocated_joules for r in records_again}
    assert set(first_pairs) == set(second_pairs)
    for key, val in first_pairs.items():
        assert second_pairs[key] == pytest.approx(val, rel=1e-12, abs=1e-12)


@pytest.mark.parametrize("policy_id", POLICY_IDS)
def test_empty_and_no_match_windows_conserve_everything_as_unattributed(
    policy_id: str, make_observation: Any, make_span: Any, t0: datetime
) -> None:
    obs_energy = make_observation(value=42.5, unit="J", start=t0, end=t0 + timedelta(seconds=30))
    obs_power = make_observation(
        value=10.0,
        unit="W",
        mtype=MeasurementType.power,
        start=t0 + timedelta(seconds=30),
        end=t0 + timedelta(seconds=60),
    )
    expected_total = 42.5 + 300.0

    # Case 1: no spans at all.
    # Case 2: spans exist but fall strictly outside observation windows.
    # Case 3: spans overlap in time but belong to a different resource identity.
    # Case 4: matching resource inside window, but zero-duration span only.
    no_match_cases: list[list[SpanRecord]] = [
        [],
        [
            make_span(
                span_id="outside",
                start=t0 + timedelta(seconds=120),
                end=t0 + timedelta(seconds=140),
            )
        ],
        [
            make_span(
                span_id="wrong-target",
                start=t0,
                end=t0 + timedelta(seconds=60),
                resource=ResourceIdentity(
                    container_id="other-ctr", host_name="other-host", service_name="other"
                ),
            )
        ],
        [
            make_span(
                span_id="zero-dur",
                start=t0 + timedelta(seconds=5),
                end=t0 + timedelta(seconds=5),
            )
        ],
    ]

    for spans in no_match_cases:
        records, run = allocate([obs_energy, obs_power], spans, policy=policy_id)
        assert records == []
        assert run.observations_allocated == 2
        assert run.allocated_joules_total == 0.0
        assert run.matched_observation_joules == pytest.approx(expected_total, rel=1e-9, abs=1e-9)
        assert run.unattributed_joules_total == pytest.approx(expected_total, rel=1e-9, abs=1e-9)
        assert run.conservation_ratio == 0.0
        assert len(run.unattributed) == 2
        assert math.fsum(u.joules for u in run.unattributed) == pytest.approx(
            expected_total, rel=1e-9, abs=1e-9
        )


@pytest.mark.parametrize(
    "bad_policy",
    ["", "unknown/v1", "equal-share", "concurrent-equal-share/v99", "cpu-time-weighted/v2"],
)
def test_invalid_policy_names_are_rejected_with_clear_error(
    bad_policy: str, make_observation: Any, make_span: Any, t0: datetime
) -> None:
    obs = make_observation(value=10.0, unit="J", start=t0, end=t0 + timedelta(seconds=10))
    span = make_span(span_id="s1", start=t0, end=t0 + timedelta(seconds=10))
    with pytest.raises(AllocationPolicyError, match="unknown allocation policy") as exc_info:
        allocate([obs], [span], policy=bad_policy)
    msg = str(exc_info.value)
    assert repr(bad_policy) in msg
    for supported in POLICY_IDS:
        assert supported in msg
