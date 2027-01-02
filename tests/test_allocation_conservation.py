from __future__ import annotations

import math
import random
from datetime import timedelta

import pytest

from tracecarbon.allocation import (
    AllocationPolicyError,
    allocate,
    policy_registry_info,
)
from tracecarbon.schemas import (
    MeasurementType,
    ResourceIdentity,
)

ALL_POLICIES = [p["id"] for p in policy_registry_info()["policies"]]
SEEDS = [0, 7, 42, 1337, 2027]
_BAD_CPU_ATTRS = (0, -5.0, "500", True, None, float("nan"), float("inf"))


def _build_random_scenario(rng: random.Random, make_observation, make_span, t0):
    target_choices = [
        ResourceIdentity(container_id="c1", container_name="app1", host_name="h1"),
        ResourceIdentity(container_id="c2", container_name="app2", host_name="h1"),
        ResourceIdentity(k8s_pod_name="pod-a", host_name="h2"),
        ResourceIdentity(host_name="h3"),
    ]
    observations = []
    expected_total = 0.0

    # Place one non-overlapping observation window per selected target so all are accepted.
    for target_idx, target in enumerate(target_choices):
        cursor = rng.randint(0, 15)
        count = rng.randint(1, 3)
        for obs_idx in range(count):
            duration_s = rng.randint(5, 40)
            start = t0 + timedelta(seconds=cursor)
            end = start + timedelta(seconds=duration_s)
            cursor += duration_s + rng.randint(1, 10)
            if rng.random() < 0.35:
                watts = round(rng.uniform(0.5, 120.0), 4)
                obs = make_observation(
                    value=watts,
                    unit="W",
                    mtype=MeasurementType.power,
                    start=start,
                    end=end,
                    target=target,
                    source=f"src-{target_idx}-{obs_idx}",
                )
                expected_total += watts * duration_s
            else:
                joules = round(rng.uniform(0.1, 500.0), 4)
                obs = make_observation(
                    value=joules,
                    unit="J",
                    mtype=MeasurementType.energy,
                    start=start,
                    end=end,
                    target=target,
                    source=f"src-{target_idx}-{obs_idx}",
                )
                expected_total += joules
            observations.append(obs)

    spans = []
    span_count = rng.randint(0, 18)
    for i in range(span_count):
        target = rng.choice(target_choices)
        start_s = rng.uniform(0.0, 130.0)
        dur_s = 0.0 if rng.random() < 0.1 else rng.uniform(0.5, 45.0)
        attrs = {}
        attr_roll = rng.random()
        if attr_roll < 0.45:
            attrs["tracecarbon.cpu_time_ms"] = round(rng.uniform(0.5, 5000.0), 3)
        elif attr_roll < 0.6:
            attrs["tracecarbon.cpu_time_ms"] = rng.choice(_BAD_CPU_ATTRS)
        parent_id = None
        if spans and rng.random() < 0.25:
            candidate_parent = rng.choice(spans)
            if (
                candidate_parent.resource == target
                and candidate_parent.start_time <= t0 + timedelta(seconds=start_s)
            ):
                parent_id = candidate_parent.span_id
        spans.append(
            make_span(
                span_id=f"s-{i}",
                trace_id=f"t-{rng.randint(1, 4)}",
                start=t0 + timedelta(seconds=start_s),
                end=t0 + timedelta(seconds=start_s + dur_s),
                service=f"svc-{rng.randint(1, 3)}",
                resource=ResourceIdentity(
                    **{
                        **target.model_dump(exclude_none=True),
                        "service_name": f"svc-{rng.randint(1, 3)}",
                    }
                ),
                parent_span_id=parent_id,
                attributes=attrs,
            )
        )
    return observations, spans, expected_total


def _assert_provenance(records, policy: str) -> None:
    for rec in records:
        assert rec.evidence_class.value == "allocated"
        assert rec.policy == policy
        assert rec.policy_version
        assert rec.observation_ids
        assert rec.target_basis is not None
        assert rec.basis
        assert rec.inputs
        assert rec.quality is not None
        assert rec.assumptions
        assert rec.limitations
        assert rec.engine_version


@pytest.mark.parametrize("policy", ALL_POLICIES)
@pytest.mark.parametrize("seed", SEEDS)
def test_seeded_random_conservation_and_provenance(make_observation, make_span, t0, policy, seed):
    rng = random.Random(seed)
    observations, spans, expected_total = _build_random_scenario(rng, make_observation, make_span, t0)

    records, run = allocate(observations, spans, policy=policy)
    records_again, run_again = allocate(observations, spans, policy=policy)

    # Determinism
    assert [(r.span_id, r.allocated_joules) for r in records] == [
        (r.span_id, r.allocated_joules) for r in records_again
    ]
    assert run.allocated_joules_total == pytest.approx(run_again.allocated_joules_total)
    assert run.unattributed_joules_total == pytest.approx(run_again.unattributed_joules_total)

    # Conservation and non-negativity
    assert run.matched_observation_joules == pytest.approx(expected_total, rel=1e-9, abs=1e-9)
    allocated_sum = sum(r.allocated_joules for r in records)
    unattributed_sum = sum(s.joules for s in run.unattributed)
    assert all(math.isfinite(r.allocated_joules) and r.allocated_joules >= 0.0 for r in records)
    assert all(r.allocated_joules <= expected_total + 1e-9 for r in records)
    assert all(math.isfinite(s.joules) and s.joules >= 0.0 for s in run.unattributed)
    assert allocated_sum == pytest.approx(run.allocated_joules_total, rel=1e-9, abs=1e-9)
    assert unattributed_sum == pytest.approx(run.unattributed_joules_total, rel=1e-9, abs=1e-9)
    assert allocated_sum + unattributed_sum == pytest.approx(expected_total, rel=1e-9, abs=1e-9)
    assert 0.0 <= run.conservation_ratio <= 1.0 + 1e-9

    _assert_provenance(records, policy)


@pytest.mark.parametrize("policy", ALL_POLICIES)
def test_empty_and_no_match_windows_conserve_to_unattributed(make_observation, make_span, t0, policy):
    obs = make_observation(value=75.25, unit="J", start=t0, end=t0 + timedelta(seconds=30))
    far_span = make_span(
        span_id="outside",
        start=t0 + timedelta(seconds=120),
        end=t0 + timedelta(seconds=150),
    )

    for spans in ([], [far_span]):
        records, run = allocate([obs], spans, policy=policy)
        assert records == []
        assert run.policy == policy
        assert run.matched_observation_joules == pytest.approx(75.25, rel=1e-9, abs=1e-9)
        assert run.allocated_joules_total == 0.0
        assert run.unattributed_joules_total == pytest.approx(75.25, rel=1e-9, abs=1e-9)
        assert sum(s.joules for s in run.unattributed) == pytest.approx(75.25, rel=1e-9, abs=1e-9)
        assert run.conservation_ratio == 0.0


@pytest.mark.parametrize("bad_policy", ["", "unknown-policy/v9", "equal-share/v2"])
def test_invalid_policy_names_are_rejected(make_observation, make_span, t0, bad_policy):
    obs = make_observation(value=10.0, unit="J", start=t0, end=t0 + timedelta(seconds=5))
    span = make_span(span_id="a", start=t0, end=t0 + timedelta(seconds=5))
    with pytest.raises(AllocationPolicyError, match="unknown allocation policy"):
        allocate([obs], [span], policy=bad_policy)
