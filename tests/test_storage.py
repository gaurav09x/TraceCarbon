from datetime import UTC, timedelta
from pathlib import Path

import pytest

from tracecarbon.allocation import allocate
from tracecarbon.schemas import (
    ResourceIdentity,
    SCICalculationRequest,
    SCIInputValue,
)
from tracecarbon.sci import calculate_sci
from tracecarbon.storage import Database


def test_migration_is_idempotent_and_reports_schema_version(tmp_path: Path):
    db = Database(tmp_path / "m.db")
    db.migrate()
    db.migrate()
    assert db.schema_version() == 1
    tables = {
        r["name"] for r in db.conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    }
    assert {
        "spans",
        "observations",
        "allocation_runs",
        "allocations",
        "sci_reports",
        "schema_migrations",
    } <= tables
    assert db.conn.execute("PRAGMA journal_mode").fetchone()[0].lower() == "wal"
    db.close()


def test_span_insert_deduplicates_on_span_id(db: Database, make_span):
    span = make_span(span_id="dup", trace_id="t1")
    assert db.insert_spans([span]) == 1
    # Same span_id, different content: INSERT OR IGNORE keeps the first copy.
    altered = make_span(span_id="dup", trace_id="t2", name="changed")
    assert db.insert_spans([altered]) == 0
    stored = db.trace_spans("t1")
    assert len(stored) == 1 and stored[0].name == "op"
    assert db.trace_spans("t2") == []
    assert db.count_spans() == 1


def test_span_roundtrip_preserves_identity_and_attributes(db: Database, make_span, t0):
    span = make_span(
        attributes={"http.request.method": "POST", "http.response.status_code": 201, "nested": {"a": 1}},
        resource=ResourceIdentity(
            container_id="docker://ctr-9",
            container_name="api",
            host_name="node-9",
            service_name="checkout",
            k8s_pod_name="checkout-0",
            process_pid=77,
        ),
    )
    db.insert_spans([span])
    loaded = db.trace_spans(span.trace_id)[0]
    assert loaded.span_id == span.span_id
    assert loaded.attributes == span.attributes
    assert loaded.resource.container_id == "ctr-9"
    assert loaded.resource.k8s_pod_name == "checkout-0"
    assert loaded.resource.process_pid == 77
    assert loaded.start_time == t0


def test_allocations_replace_previous_records_for_same_observations(
    db: Database, make_observation, make_span, t0
):
    obs = make_observation(value=60.0, unit="J", start=t0, end=t0 + timedelta(seconds=10))
    span = make_span(span_id="a", start=t0, end=t0 + timedelta(seconds=5))
    db.insert_spans([span])
    db.insert_observations([obs])
    records, run = allocate([obs], [span])
    db.replace_allocations([obs.observation_id], records, run)
    assert len(db.query_allocations(limit=100)[0]) == 1
    # Re-running the same observation does not duplicate allocation rows.
    records2, run2 = allocate([obs], [span])
    db.replace_allocations([obs.observation_id], records2, run2)
    allocations, total = db.query_allocations(limit=100)
    assert total == 1
    assert allocations[0].allocated_joules == pytest.approx(30.0)
    assert allocations[0].run_id == run2.run_id
    runs = db.allocation_runs(limit=10)
    # Both runs stay in the audit history; the second is the latest.
    assert len(runs) == 2
    assert runs[0].run_id == run2.run_id
    assert db.conn.execute("SELECT COUNT(*) AS c FROM allocation_runs").fetchone()["c"] == 2


def test_allocation_runs_with_equal_timestamps_list_newest_insert_first(
    db: Database, make_observation, make_span, t0
):
    # Regression: on coarse clocks two runs can share created_at; the later-inserted run
    # must still be reported as the latest one (deterministic rowid tie-break).
    obs = make_observation(value=60.0, unit="J", start=t0, end=t0 + timedelta(seconds=10))
    span = make_span(span_id="a", start=t0, end=t0 + timedelta(seconds=5))
    db.insert_spans([span])
    db.insert_observations([obs])
    records1, run1 = allocate([obs], [span])
    db.replace_allocations([obs.observation_id], records1, run1)
    records2, run2 = allocate([obs], [span])
    db.replace_allocations([obs.observation_id], records2, run2)
    fixed = run1.created_at.isoformat()
    db.conn.execute("UPDATE allocation_runs SET created_at = ?", (fixed,))
    runs = db.allocation_runs(limit=10)
    assert [r.run_id for r in runs] == [run2.run_id, run1.run_id]


def test_query_allocations_filters_and_pagination(db: Database, make_observation, make_span, t0):
    observations = [make_observation(value=60.0, unit="J", start=t0, end=t0 + timedelta(seconds=10))]
    spans = [
        make_span(span_id="a1", trace_id="t1", start=t0, end=t0 + timedelta(seconds=10)),
        make_span(span_id="a2", trace_id="t2", start=t0, end=t0 + timedelta(seconds=10)),
    ]
    records, run = allocate(observations, spans)
    db.insert_spans(spans)
    db.insert_observations(observations)
    db.replace_allocations([observations[0].observation_id], records, run)
    by_trace, total = db.query_allocations(trace_id="t1", limit=100)
    assert total == 1 and by_trace[0].span_id == "a1"
    by_service, total = db.query_allocations(service="svc", limit=100)
    assert total == 2
    page1, total = db.query_allocations(limit=1, offset=0)
    page2, _ = db.query_allocations(limit=1, offset=1)
    assert total == 2
    assert {page1[0].span_id, page2[0].span_id} == {"a1", "a2"}
    assert db.query_allocations(trace_id="missing", limit=10) == ([], 0)


def test_sci_report_roundtrip_and_listing(db: Database):
    request = SCICalculationRequest(
        boundary="unit test boundary",
        functional_unit="request",
        r_value=10,
        period_start="2026-03-01T00:00:00Z",
        period_end="2026-03-02T00:00:00Z",
        energy=SCIInputValue(value=1, unit="kWh", source="fixture", evidence_class="measured"),
        carbon_intensity=SCIInputValue(
            value=100, unit="gCO2e/kWh", source="fixture", evidence_class="measured"
        ),
        embodied=None,
    )
    report = calculate_sci(request)
    db.save_sci_report(report)
    loaded = db.get_sci_report(report.report_id)
    assert loaded is not None
    assert loaded.report_sha256 == report.report_sha256
    assert loaded.status == "incomplete"
    listed, total = db.query_sci_reports(limit=10)
    assert total == 1
    assert [r.report_id for r in listed] == [report.report_id]
    assert db.get_sci_report("missing") is None
    assert db.query_sci_reports(limit=10, offset=5) == ([], 1)


def test_observation_filters(db: Database, make_observation, t0):

    early = make_observation(
        start=t0,
        end=t0 + timedelta(seconds=10),
        source="s.early",
        target=ResourceIdentity(host_name="h1"),
    )
    late = make_observation(
        start=t0 + timedelta(hours=2),
        end=t0 + timedelta(hours=2, seconds=10),
        source="s.late",
        target=ResourceIdentity(host_name="other-host"),
    )
    db.insert_observations([early, late])
    assert db.query_observations(source="s.early")[1] == 1
    assert len(db.all_observations(start=t0.astimezone(UTC) + timedelta(hours=1))) == 1
    assert len(db.all_observations(end=t0 + timedelta(hours=1))) == 1
