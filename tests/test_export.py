from __future__ import annotations

import csv
import io
import json
from contextlib import redirect_stdout
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

from tracecarbon.allocation import CPU_TIME_POLICY_ID, AllocationPolicyError
from tracecarbon.api import create_app
from tracecarbon.cli import main
from tracecarbon.export import (
    ALLOCATION_COLUMNS,
    ALLOCATION_RUN_COLUMNS,
    OBSERVATION_COLUMNS,
    TRACE_COLUMNS,
    UNATTRIBUTED_COLUMNS,
)
from tracecarbon.schemas import (
    ALLOCATION_POLICY_ID,
    AllocationRun,
    MeasurementMethod,
    MeasurementType,
    RawReference,
    ResourceIdentity,
)
from tracecarbon.service import (
    AllocationRunNotFound,
    allocation_run_detail,
    export_allocation_runs_csv,
    export_allocations_csv,
    export_observations_csv,
    export_traces_csv,
    export_unattributed_csv,
    run_allocation,
)

API = ResourceIdentity(container_id="c1", container_name="app", host_name="h1", service_name="api")
WORKER = ResourceIdentity(container_id="c1", container_name="app", host_name="h1", service_name="worker")


def _rows(text: str) -> tuple[list[str], list[dict[str, str]]]:
    reader = csv.DictReader(io.StringIO(text, newline=""))
    return list(reader.fieldnames or []), list(reader)


def _seed_two_windows(db, make_observation, make_span, t0):
    obs1 = make_observation(
        value=100.0, unit="J", start=t0, end=t0 + timedelta(seconds=10), target=API, source="src.a"
    )
    obs2 = make_observation(
        value=60.0,
        unit="J",
        start=t0 + timedelta(seconds=20),
        end=t0 + timedelta(seconds=30),
        target=API,
        source="src.a",
    )
    spans = [
        make_span(
            span_id="a1",
            trace_id="t1",
            service="api",
            resource=API,
            start=t0,
            end=t0 + timedelta(seconds=10),
        ),
        make_span(
            span_id="w1",
            trace_id="t2",
            service="worker",
            resource=WORKER,
            start=t0,
            end=t0 + timedelta(seconds=10),
        ),
        make_span(
            span_id="a2",
            trace_id="t3",
            service="api",
            resource=API,
            start=t0 + timedelta(seconds=20),
            end=t0 + timedelta(seconds=25),
        ),
    ]
    db.insert_spans(spans)
    db.insert_observations([obs1, obs2])
    return obs1, obs2


def _run_cli(capsys, *args: str) -> tuple[int, str, str]:
    code = main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


# ---------------------------------------------------------------------------
# serialization
# ---------------------------------------------------------------------------


def test_observation_csv_has_fixed_columns_and_exact_escaping(db, make_observation, t0):
    obs = make_observation(
        value=12.5,
        unit="W",
        mtype=MeasurementType.power,
        start=t0,
        end=t0 + timedelta(seconds=30),
        target=ResourceIdentity(
            container_id="c1",
            container_name="app, with comma",
            host_name='hôte-"naïve"\nline2',
            service_name="api",
        ),
        source="power,source",
        method=MeasurementMethod.measured_platform_telemetry,
        direct=True,
        grade="high",
        warnings=["first, warning", "second"],
    ).model_copy(
        update={
            "collection_method": 'méthode "quoted", line\nbreak',
            "raw_reference": RawReference(
                source_file="f.csv", row=2, imported_from="cli", extra={"z": 1, "a": "é"}
            ),
        }
    )
    db.insert_observations([obs])

    text = export_observations_csv(db)
    assert "\r" not in text
    assert text.endswith("\n")
    columns, rows = _rows(text)
    assert columns == list(OBSERVATION_COLUMNS)
    assert len(rows) == 1
    row = rows[0]
    assert row["observation_id"] == obs.observation_id
    assert row["measurement_type"] == "power"
    assert row["value"] == "12.5" and row["unit"] == "W"
    # Normalized power stays power (W); the export does not derive window energy.
    assert row["normalized_value"] == "12.5" and row["normalized_unit"] == "W"
    assert row["window_duration_seconds"] == "30.0"
    assert row["direct_measurement"] == "true"
    assert row["method"] == "measured_platform_telemetry"
    assert row["evidence_class"] == "measured"
    assert row["quality_grade"] == "high"
    assert json.loads(row["quality_warnings"]) == ["first, warning", "second"]
    assert row["source"] == "power,source"
    assert row["collection_method"] == 'méthode "quoted", line\nbreak'
    assert row["container_name"] == "app, with comma"
    assert row["host_name"] == 'hôte-"naïve"\nline2'
    assert row["service_name"] == "api"
    assert row["target_label"] == "container/app, with comma"
    assert json.loads(row["raw_extra"]) == {"a": "é", "z": 1}
    assert row["raw_row"] == "2"
    assert row["raw_imported_from"] == "cli"
    assert datetime.fromisoformat(row["period_start"]) == t0
    assert datetime.fromisoformat(row["period_end"]) == t0 + timedelta(seconds=30)
    assert "allocated_joules" not in columns and "sci_value" not in columns


def test_empty_exports_are_header_only(db):
    for text, columns in (
        (export_observations_csv(db), OBSERVATION_COLUMNS),
        (export_allocations_csv(db), ALLOCATION_COLUMNS),
        (export_allocation_runs_csv(db), ALLOCATION_RUN_COLUMNS),
        (export_unattributed_csv(db), UNATTRIBUTED_COLUMNS),
    ):
        assert text == ",".join(columns) + "\n"
        header, rows = _rows(text)
        assert header == list(columns)
        assert rows == []


def test_observation_export_is_deterministic_and_ordered_by_window(db, make_observation, t0):
    later = make_observation(
        value=20.0, start=t0 + timedelta(seconds=100), end=t0 + timedelta(seconds=160), source="s2"
    )
    earlier = make_observation(value=10.0, start=t0, end=t0 + timedelta(seconds=60), source="s1")
    # Insert in reverse window order; export order must follow the window, then id.
    db.insert_observations([later, earlier])

    first = export_observations_csv(db)
    second = export_observations_csv(db)
    assert first == second
    _, rows = _rows(first)
    assert [r["source"] for r in rows] == ["s1", "s2"]
    assert [r["observation_id"] for r in rows] == [earlier.observation_id, later.observation_id]


# ---------------------------------------------------------------------------
# allocations and unattributed slices
# ---------------------------------------------------------------------------


def test_allocation_export_joins_observation_and_labels_policy(db, make_observation, make_span, t0):
    obs1, obs2 = _seed_two_windows(db, make_observation, make_span, t0)
    run, _records = run_allocation(db)

    alloc_text = export_allocations_csv(db)
    columns, rows = _rows(alloc_text)
    assert columns == list(ALLOCATION_COLUMNS)
    assert len(rows) > 0
    by_span = {r["span_id"]: r for r in rows}
    assert set(by_span) == {"a1", "w1", "a2"}
    # Ordered by observation window first, so a1/w1 (window 1) precede a2 (window 2).
    assert [r["span_id"] for r in rows][:2] == ["a1", "w1"]
    assert all(r["policy"] == ALLOCATION_POLICY_ID for r in rows)
    assert all(r["run_id"] == run.run_id for r in rows)
    assert all(r["evidence_class"] == "allocated" for r in rows)
    assert all(r["target_basis"] == "container_id" for r in rows)
    a1 = by_span["a1"]
    assert json.loads(a1["observation_ids"]) == [obs1.observation_id]
    assert a1["observation_source"] == "src.a"
    assert a1["observation_evidence_class"] == "measured"
    assert a1["observation_measurement_type"] == "energy"
    assert a1["observation_normalized_unit"] == "J"
    assert datetime.fromisoformat(a1["observation_period_start"]) == obs1.period_start
    assert datetime.fromisoformat(a1["observation_period_end"]) == obs1.period_end
    assert float(a1["allocated_joules"]) == pytest.approx(50.0)
    assert float(a1["allocated_kwh"]) == pytest.approx(50.0 / 3_600_000.0)
    assert a1["allocated_unit"] == "J"
    assert json.loads(a1["policy_parameters"]) == {}
    assert json.loads(a1["inputs"])["span_weight_source"] == "equal"
    assert json.loads(a1["quality_warnings"]) == []
    assert a1["computed_at"] and a1["engine_version"]

    unattr_text = export_unattributed_csv(db)
    u_columns, u_rows = _rows(unattr_text)
    assert u_columns == list(UNATTRIBUTED_COLUMNS)
    assert len(u_rows) == 1
    assert u_rows[0]["observation_id"] == obs2.observation_id
    assert u_rows[0]["service_name"] == "api"  # observation target's label, per breakdown semantics
    assert u_rows[0]["policy"] == ALLOCATION_POLICY_ID
    assert u_rows[0]["run_id"] == run.run_id
    assert float(u_rows[0]["unattributed_joules"]) == pytest.approx(30.0)
    assert float(u_rows[0]["unattributed_kwh"]) == pytest.approx(30.0 / 3_600_000.0)
    assert u_rows[0]["observation_source"] == "src.a"
    assert u_rows[0]["observation_measurement_type"] == "energy"
    assert u_rows[0]["observation_evidence_class"] == "measured"


def test_allocation_export_is_current_state_and_policy_isolated(db, make_observation, make_span, t0):
    _seed_two_windows(db, make_observation, make_span, t0)
    run_allocation(db)
    default_rows = _rows(export_allocations_csv(db))[1]
    assert {r["policy"] for r in default_rows} == {ALLOCATION_POLICY_ID}

    run, _ = run_allocation(db, policy=CPU_TIME_POLICY_ID)
    current = _rows(export_allocations_csv(db))[1]
    assert {r["policy"] for r in current} == {CPU_TIME_POLICY_ID}
    assert {r["run_id"] for r in current} == {run.run_id}
    first = current[0]
    params = json.loads(first["policy_parameters"])
    assert params["weight_unit"] == "ms"
    assert params["fallback_weight_basis"] == "span_duration_ms"
    assert json.loads(first["inputs"])["span_weight_source"] == "duration_proxy"

    # Filtering for the replaced policy yields only the header, not stale history.
    replaced = export_allocations_csv(db, policy=ALLOCATION_POLICY_ID)
    assert replaced == ",".join(ALLOCATION_COLUMNS) + "\n"
    filtered = _rows(export_allocations_csv(db, policy=CPU_TIME_POLICY_ID))[1]
    assert len(filtered) == len(current)
    with pytest.raises(AllocationPolicyError):
        export_allocations_csv(db, policy="no-such-policy/v9")
    with pytest.raises(AllocationPolicyError):
        export_unattributed_csv(db, policy="no-such-policy/v9")


def test_export_filters_window_service_and_source(db, make_observation, make_span, t0):
    obs1, obs2 = _seed_two_windows(db, make_observation, make_span, t0)
    run_allocation(db)

    # Window filter selects overlapping observations and keeps each full stored window.
    windowed = _rows(export_observations_csv(db, start=t0 + timedelta(seconds=15)))[1]
    assert [r["observation_id"] for r in windowed] == [obs2.observation_id]
    assert datetime.fromisoformat(windowed[0]["period_start"]) == obs2.period_start
    assert datetime.fromisoformat(windowed[0]["period_end"]) == obs2.period_end

    assert len(_rows(export_observations_csv(db, service="api"))[1]) == 2
    assert _rows(export_observations_csv(db, service="worker"))[1] == []
    assert len(_rows(export_observations_csv(db, evidence_class="measured"))[1]) == 2
    assert _rows(export_observations_csv(db, evidence_class="synthetic"))[1] == []
    assert len(_rows(export_observations_csv(db, measurement_type="energy"))[1]) == 2
    assert _rows(export_observations_csv(db, measurement_type="power"))[1] == []
    assert len(_rows(export_observations_csv(db, source="src.a"))[1]) == 2
    assert _rows(export_observations_csv(db, source="other"))[1] == []

    worker_shares = _rows(export_allocations_csv(db, service="worker"))[1]
    assert [r["span_id"] for r in worker_shares] == ["w1"]
    assert _rows(export_allocations_csv(db, source="other"))[1] == []
    assert _rows(export_allocations_csv(db, source="src.a"))[1] == _rows(export_allocations_csv(db))[1]
    late = _rows(export_allocations_csv(db, start=t0 + timedelta(seconds=15)))[1]
    assert {r["span_id"] for r in late} == {"a2"}
    assert len(_rows(export_allocations_csv(db, end=t0 + timedelta(seconds=15)))[1]) == 2
    unattr_late = _rows(export_unattributed_csv(db, start=t0 + timedelta(seconds=15)))[1]
    assert len(unattr_late) == 1
    assert _rows(export_unattributed_csv(db, service="worker"))[1] == []
    assert _rows(export_unattributed_csv(db, source="other"))[1] == []

    with pytest.raises(ValueError, match="end must be later than start"):
        export_observations_csv(db, start=t0, end=t0)
    with pytest.raises(ValueError, match="end must be later than start"):
        export_allocations_csv(db, start=t0 + timedelta(seconds=1), end=t0)
    with pytest.raises(ValueError, match="end must be later than start"):
        export_unattributed_csv(db, start=t0 + timedelta(seconds=1), end=t0)


def test_observation_export_filters_host_and_container_id(db, make_observation, t0, tmp_path, capsys):
    from tracecarbon.storage import Database

    t_name = ResourceIdentity(container_id="c-1", host_name="node-a", host_id="hid-1", service_name="api")
    t_id = ResourceIdentity(container_id="c-2", host_name="node-b", host_id="node-a", service_name="worker")
    t_other = ResourceIdentity(
        container_id="c-3", host_name="node-c", host_id="hid-3", service_name="billing"
    )
    o1 = make_observation(value=10.0, start=t0, end=t0 + timedelta(seconds=10), target=t_name, source="s1")
    o2 = make_observation(
        value=20.0,
        start=t0 + timedelta(seconds=10),
        end=t0 + timedelta(seconds=20),
        target=t_id,
        source="s1",
    )
    o3 = make_observation(
        value=30.0,
        start=t0 + timedelta(seconds=20),
        end=t0 + timedelta(seconds=30),
        target=t_other,
        source="s1",
    )
    db.insert_observations([o1, o2, o3])

    # host matches either host_name or host_id, preserving column order.
    cols, by_host = _rows(export_observations_csv(db, host="node-a"))
    assert cols == list(OBSERVATION_COLUMNS)
    assert [r["observation_id"] for r in by_host] == [o1.observation_id, o2.observation_id]
    assert [r["observation_id"] for r in _rows(export_observations_csv(db, host="hid-1"))[1]] == [
        o1.observation_id
    ]
    assert [r["observation_id"] for r in _rows(export_observations_csv(db, container_id="c-2"))[1]] == [
        o2.observation_id
    ]
    assert [
        r["observation_id"] for r in _rows(export_observations_csv(db, host="node-a", container_id="c-1"))[1]
    ] == [o1.observation_id]
    assert export_observations_csv(db, container_id="missing") == ",".join(OBSERVATION_COLUMNS) + "\n"

    # CLI and HTTP API accept the same filters.
    db_path = tmp_path / "filter.db"
    file_db = Database(db_path)
    file_db.migrate()
    file_db.insert_observations([o1, o2, o3])
    file_db.close()

    code, out, err = _run_cli(capsys, "export", "observations", "--db", str(db_path), "--host", "node-a")
    assert code == 0 and err == ""
    assert [r["observation_id"] for r in _rows(out)[1]] == [o1.observation_id, o2.observation_id]

    code, out, err = _run_cli(capsys, "export", "observations", "--db", str(db_path), "--container-id", "c-3")
    assert code == 0 and err == ""
    assert [r["observation_id"] for r in _rows(out)[1]] == [o3.observation_id]

    with TestClient(create_app(str(db_path))) as client:
        api_host = client.get("/api/v1/export/observations", params={"host": "node-a"})
        assert api_host.status_code == 200
        a_cols, a_rows = _rows(api_host.text)
        assert a_cols == list(OBSERVATION_COLUMNS)
        assert [r["observation_id"] for r in a_rows] == [o1.observation_id, o2.observation_id]

        api_cid = client.get("/api/v1/export/observations", params={"container_id": "c-2"})
        assert api_cid.status_code == 200
        assert [r["observation_id"] for r in _rows(api_cid.text)[1]] == [o2.observation_id]


def test_per_run_export_and_detail_keep_replaced_runs_separate(db, make_observation, make_span, t0):
    obs1, obs2 = _seed_two_windows(db, make_observation, make_span, t0)
    run1, _ = run_allocation(db)
    assert len(run1.unattributed) == 1
    # Cover the second half of obs2 so the rerun has no unattributed energy at all.
    late_span = make_span(
        span_id="w2",
        trace_id="t4",
        service="worker",
        resource=WORKER,
        start=t0 + timedelta(seconds=25),
        end=t0 + timedelta(seconds=30),
    )
    db.insert_spans([late_span])
    run2, _ = run_allocation(db, policy=CPU_TIME_POLICY_ID)
    assert run2.unattributed == []
    assert _rows(export_unattributed_csv(db))[1] == []

    # Current allocations only contain the latest run and its policy.
    current = _rows(export_allocations_csv(db))[1]
    assert {r["run_id"] for r in current} == {run2.run_id}
    assert {r["policy"] for r in current} == {CPU_TIME_POLICY_ID}
    assert {r["span_id"] for r in current} == {"a1", "w1", "a2", "w2"}

    # The replaced run's own shares and unattributed slice remain exportable by run id.
    rows1 = _rows(export_allocations_csv(db, run_id=run1.run_id))[1]
    assert {r["run_id"] for r in rows1} == {run1.run_id}
    assert {r["policy"] for r in rows1} == {ALLOCATION_POLICY_ID}
    assert {r["span_id"] for r in rows1} == {"a1", "w1", "a2"}
    a2_row = next(r for r in rows1 if r["span_id"] == "a2")
    assert json.loads(a2_row["observation_ids"]) == [obs2.observation_id]
    assert float(a2_row["allocated_joules"]) == pytest.approx(30.0)
    rows2 = _rows(export_allocations_csv(db, run_id=run2.run_id))[1]
    assert {r["run_id"] for r in rows2} == {run2.run_id}
    assert {r["policy"] for r in rows2} == {CPU_TIME_POLICY_ID}
    assert {r["span_id"] for r in rows2} == {"a1", "w1", "a2", "w2"}

    u1 = _rows(export_unattributed_csv(db, run_id=run1.run_id))[1]
    assert len(u1) == 1
    assert u1[0]["run_id"] == run1.run_id
    assert u1[0]["observation_id"] == obs2.observation_id
    assert u1[0]["policy"] == ALLOCATION_POLICY_ID
    assert float(u1[0]["unattributed_joules"]) == pytest.approx(30.0)
    assert u1[0]["observation_source"] == "src.a"
    assert _rows(export_unattributed_csv(db, run_id=run2.run_id))[1] == []

    # Filters apply inside the selected run, never across runs.
    worker = _rows(export_allocations_csv(db, run_id=run1.run_id, service="worker"))[1]
    assert [r["span_id"] for r in worker] == ["w1"]
    assert _rows(export_allocations_csv(db, run_id=run1.run_id, policy=CPU_TIME_POLICY_ID))[1] == []
    assert _rows(export_allocations_csv(db, run_id=run1.run_id, source="other"))[1] == []
    late = _rows(export_allocations_csv(db, run_id=run1.run_id, start=t0 + timedelta(seconds=15)))[1]
    assert {r["span_id"] for r in late} == {"a2"}
    assert _rows(export_unattributed_csv(db, run_id=run1.run_id, policy=CPU_TIME_POLICY_ID))[1] == []
    assert _rows(export_unattributed_csv(db, run_id=run1.run_id, service="api"))[1] == u1
    assert _rows(export_unattributed_csv(db, run_id=run1.run_id, service="worker"))[1] == []
    assert _rows(export_unattributed_csv(db, run_id=run1.run_id, source="other"))[1] == []
    assert (
        len(_rows(export_unattributed_csv(db, run_id=run1.run_id, start=t0 + timedelta(seconds=15)))[1]) == 1
    )
    assert _rows(export_unattributed_csv(db, run_id=run1.run_id, end=t0 + timedelta(seconds=15)))[1] == []

    # Run detail returns the append-only run payload plus paginated archived shares.
    detail = allocation_run_detail(db, run1.run_id, limit=2, offset=0)
    assert detail["run"]["run_id"] == run1.run_id
    assert detail["run"]["policy"] == ALLOCATION_POLICY_ID
    assert detail["total"] == 3
    assert detail["limit"] == 2 and detail["offset"] == 0
    assert len(detail["allocations"]) == 2
    assert {a["run_id"] for a in detail["allocations"]} == {run1.run_id}
    assert "policy results" in detail["note"]
    page2 = allocation_run_detail(db, run1.run_id, limit=2, offset=2)
    assert len(page2["allocations"]) == 1 and page2["total"] == 3
    assert allocation_run_detail(db, run1.run_id, limit=2, offset=10)["allocations"] == []

    with pytest.raises(AllocationRunNotFound):
        allocation_run_detail(db, "alr_missing")
    with pytest.raises(AllocationRunNotFound):
        export_allocations_csv(db, run_id="alr_missing")
    with pytest.raises(AllocationRunNotFound):
        export_unattributed_csv(db, run_id="alr_missing")


def test_per_run_export_without_archived_shares_is_header_only(db, make_observation, make_span, t0):
    _seed_two_windows(db, make_observation, make_span, t0)
    run, _ = run_allocation(db)
    # Simulate a run recorded before the archive migration whose shares were overwritten.
    db.conn.execute("DELETE FROM allocation_history WHERE run_id = ?", (run.run_id,))
    db.conn.commit()
    assert export_allocations_csv(db, run_id=run.run_id) == ",".join(ALLOCATION_COLUMNS) + "\n"
    detail = allocation_run_detail(db, run.run_id)
    assert detail["run"]["run_id"] == run.run_id
    assert detail["allocations"] == [] and detail["total"] == 0
    # The run payload still carries its unattributed slice.
    assert len(_rows(export_unattributed_csv(db, run_id=run.run_id))[1]) == 1


def test_run_series_keeps_each_policy_and_missing_history(db, make_observation, make_span, t0):
    _seed_two_windows(db, make_observation, make_span, t0)
    first, shares = run_allocation(db)
    second, _ = run_allocation(db, policy=CPU_TIME_POLICY_ID)
    current = export_allocations_csv(db)
    text = export_allocation_runs_csv(db)
    assert text == export_allocation_runs_csv(db)
    header, rows = _rows(text)
    assert header == list(ALLOCATION_RUN_COLUMNS)
    assert [r["run_id"] for r in rows] == [
        r.run_id for r in sorted([first, second], key=lambda r: (r.created_at, r.run_id))
    ]
    by_id = {r["run_id"]: r for r in rows}
    for run in (first, second):
        row = by_id[run.run_id]
        assert row["policy"] == run.policy
        assert row["policy_version"] == run.policy_version
        assert json.loads(row["policy_parameters"]) == run.policy_parameters
        assert float(row["allocated_joules_total"]) == run.allocated_joules_total
        assert float(row["unattributed_joules_total"]) == run.unattributed_joules_total
        assert row["share_history"] == "present"
    assert int(by_id[first.run_id]["archived_share_count"]) == len(shares)
    assert _rows(export_allocation_runs_csv(db, policy=CPU_TIME_POLICY_ID))[1] == [by_id[second.run_id]]
    assert _rows(export_allocation_runs_csv(db, run_id=first.run_id, policy=CPU_TIME_POLICY_ID))[1] == []
    assert _rows(export_allocation_runs_csv(db, start=first.window_end))[1] == []
    assert _rows(export_allocation_runs_csv(db, end=first.window_start))[1] == []
    assert _rows(export_allocation_runs_csv(db, start=t0 + timedelta(seconds=1)))[1] == rows

    # A pre-v3 run can retain its summary after all its shares have been replaced.
    db.conn.execute("DELETE FROM allocation_history WHERE run_id = ?", (first.run_id,))
    db.conn.commit()
    (missing,) = _rows(export_allocation_runs_csv(db, run_id=first.run_id))[1]
    assert missing["share_history"] == "missing"
    assert missing["archived_share_count"] == "0"
    assert missing["archived_observation_evidence_classes"] == "[]"
    assert missing["allocated_joules_total"] == by_id[first.run_id]["allocated_joules_total"]
    assert export_allocations_csv(db) == current


def test_run_series_breaks_ties_by_id_and_has_no_recent_run_limit(db, t0):
    for n in reversed(range(25)):
        run = AllocationRun(
            run_id=f"r{n:02}",
            created_at=t0,
            window_start=t0,
            window_end=t0 + timedelta(minutes=1),
            engine_version="test",
            warnings=["synthetic, no shares"],
        )
        db.replace_allocations([], [], run)
    rows = _rows(export_allocation_runs_csv(db))[1]
    assert [r["run_id"] for r in rows] == [f"r{n:02}" for n in range(25)]
    assert all(r["share_history"] == "no_shares" for r in rows)
    assert json.loads(rows[0]["warnings"]) == ["synthetic, no shares"]


def test_observation_export_rejects_unknown_enum_filters(db):
    with pytest.raises(ValueError, match="unknown measurement_type"):
        export_observations_csv(db, measurement_type="bogus")
    with pytest.raises(ValueError, match="unknown evidence_class"):
        export_observations_csv(db, evidence_class="bogus")


# ---------------------------------------------------------------------------
# HTTP API
# ---------------------------------------------------------------------------


def test_export_api_returns_csv_with_headers_and_filters(seeded_client):
    response = seeded_client.get("/api/v1/export/observations")
    assert response.status_code == 200
    assert response.headers["content-type"] == "text/csv; charset=utf-8"
    assert response.headers["content-disposition"] == 'attachment; filename="tracecarbon-observations.csv"'
    assert response.headers["cache-control"] == "no-store"
    columns, rows = _rows(response.text)
    assert columns == list(OBSERVATION_COLUMNS)
    assert len(rows) > 0

    allocations = seeded_client.get("/api/v1/export/allocations")
    assert allocations.status_code == 200
    assert allocations.headers["content-disposition"] == 'attachment; filename="tracecarbon-allocations.csv"'
    a_columns, a_rows = _rows(allocations.text)
    assert a_columns == list(ALLOCATION_COLUMNS)
    assert len(a_rows) > 0

    unattributed = seeded_client.get("/api/v1/export/unattributed")
    assert unattributed.status_code == 200
    u_columns, _u_rows = _rows(unattributed.text)
    assert u_columns == list(UNATTRIBUTED_COLUMNS)

    filtered = seeded_client.get("/api/v1/export/observations?source=synthetic.fixture")
    assert filtered.status_code == 200
    _, filtered_rows = _rows(filtered.text)
    assert len(filtered_rows) == len(rows) and {r["source"] for r in filtered_rows} == {"synthetic.fixture"}
    assert seeded_client.get("/api/v1/export/observations?source=nope").text == (
        ",".join(OBSERVATION_COLUMNS) + "\n"
    )

    by_policy = seeded_client.get(f"/api/v1/export/allocations?policy={ALLOCATION_POLICY_ID}")
    assert by_policy.status_code == 200
    assert {r["policy"] for r in _rows(by_policy.text)[1]} == {ALLOCATION_POLICY_ID}

    unknown = seeded_client.get("/api/v1/export/allocations?policy=nope/v1")
    assert unknown.status_code == 422
    assert "unknown allocation policy" in unknown.json()["detail"]
    assert seeded_client.get("/api/v1/export/unattributed?policy=nope/v1").status_code == 422

    inverted = seeded_client.get(
        "/api/v1/export/observations?start=2026-03-01T12:00:00Z&end=2026-03-01T11:00:00Z"
    )
    assert inverted.status_code == 422
    bad_dt = seeded_client.get("/api/v1/export/allocations?start=yesterday")
    assert bad_dt.status_code == 422
    assert seeded_client.get("/api/v1/export/observations?measurement_type=bogus").status_code == 422
    assert seeded_client.get("/api/v1/export/allocations?start=2026-03-02T00:00:00Z").text == (
        ",".join(ALLOCATION_COLUMNS) + "\n"
    )


def test_run_series_cli_and_api_agree(seeded_client, tmp_path, capsys):
    path = "/api/v1/export/allocation-runs"
    response = seeded_client.get(path)
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert "tracecarbon-allocation-runs.csv" in response.headers["content-disposition"]
    rows = _rows(response.text)[1]
    assert rows and json.loads(rows[0]["archived_observation_evidence_classes"]) == ["synthetic"]
    assert seeded_client.get(path, params={"policy": "nope/v1"}).status_code == 422
    run_id = rows[0]["run_id"]
    assert _rows(seeded_client.get(path, params={"run_id": run_id}).text)[1] == [rows[0]]
    dest = tmp_path / "runs.csv"
    code, out, err = _run_cli(
        capsys, "export", "allocation-runs", "--db", str(tmp_path / "seeded.db"), "--out", str(dest)
    )
    assert code == 0 and err == ""
    assert json.loads(out)["rows"] == len(rows)
    assert dest.read_bytes() == response.content

    # Simulate a Windows pipe, including on the Linux test runner.
    raw = io.BytesIO()
    with io.TextIOWrapper(raw, encoding="utf-8", newline="\r\n") as stdout, redirect_stdout(stdout):
        assert main(["export", "allocation-runs", "--db", str(tmp_path / "seeded.db"), "--out", "-"]) == 0
        stdout.flush()
        assert raw.getvalue() == response.content


def test_allocation_run_detail_and_per_run_export_api(seeded_client):
    runs = seeded_client.get("/api/v1/allocations/runs").json()["runs"]
    assert runs
    run_id = runs[0]["run_id"]
    detail = seeded_client.get(f"/api/v1/allocations/runs/{run_id}")
    assert detail.status_code == 200
    body = detail.json()
    assert body["run"]["run_id"] == run_id
    assert body["total"] > 0
    assert len(body["allocations"]) == min(body["total"], 50)
    assert {a["run_id"] for a in body["allocations"]} == {run_id}
    assert body["limit"] == 50 and body["offset"] == 0
    assert "policy results" in body["note"]
    paged = seeded_client.get(f"/api/v1/allocations/runs/{run_id}?limit=1&offset=1").json()
    assert len(paged["allocations"]) == 1 and paged["total"] == body["total"]

    exported = seeded_client.get(f"/api/v1/export/allocations?run_id={run_id}")
    assert exported.status_code == 200
    assert exported.headers["content-disposition"] == 'attachment; filename="tracecarbon-allocations.csv"'
    _columns, rows = _rows(exported.text)
    assert {r["run_id"] for r in rows} == {run_id}
    unattr = seeded_client.get(f"/api/v1/export/unattributed?run_id={run_id}")
    assert unattr.status_code == 200
    assert _rows(unattr.text)[0] == list(UNATTRIBUTED_COLUMNS)
    assert all(r["run_id"] == run_id for r in _rows(unattr.text)[1])
    # Run-level export and run-level filter validation still reject unknown policies.
    bad_policy = seeded_client.get(f"/api/v1/export/allocations?run_id={run_id}&policy=nope/v1")
    assert bad_policy.status_code == 422

    for path in (
        "/api/v1/allocations/runs/alr_missing",
        "/api/v1/export/allocations?run_id=alr_missing",
        "/api/v1/export/allocation-runs?run_id=alr_missing",
        "/api/v1/export/unattributed?run_id=alr_missing",
    ):
        missing = seeded_client.get(path)
        assert missing.status_code == 404, path
        assert "alr_missing" in missing.json()["detail"]


def test_export_api_requires_bearer_token_when_auth_enabled(tmp_path):
    from tracecarbon.demo import seed_demo
    from tracecarbon.storage import Database

    db_path = tmp_path / "auth-export.db"
    database = Database(db_path)
    database.migrate()
    seed_demo(database, now=datetime(2026, 3, 1, 12, 0, 0, tzinfo=UTC), windows=2, window_minutes=2)
    database.close()
    token = "export-test-token-0123456789"
    app = create_app(str(db_path), api_token=token)
    with TestClient(app) as client:
        for path in (
            "/api/v1/export/observations",
            "/api/v1/export/allocations",
            "/api/v1/export/unattributed",
            "/api/v1/export/allocation-runs",
            "/api/v1/export/traces",
        ):
            unauth = client.get(path)
            assert unauth.status_code == 401
            assert unauth.headers["www-authenticate"] == 'Bearer realm="TraceCarbon"'
            assert unauth.headers["content-type"].startswith("application/json")
            ok = client.get(path, headers={"Authorization": f"Bearer {token}"})
            assert ok.status_code == 200
            assert ok.headers["content-type"] == "text/csv; charset=utf-8"
        # Rejected before routing/filter validation, so even a malformed query is a 401.
        assert client.get("/api/v1/export/allocations?policy=nope").status_code == 401
        assert client.get("/api/v1/allocations/runs/alr_missing").status_code == 401
        schema = client.get("/openapi.json").json()
        assert "/api/v1/export/observations" in schema["paths"]


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def test_cli_export_writes_stdout_and_file(tmp_path, capsys):
    db = str(tmp_path / "export.db")
    code, out, err = _run_cli(
        capsys,
        "demo",
        "seed",
        "--db",
        db,
        "--windows",
        "2",
        "--window-minutes",
        "2",
        "--now",
        "2026-03-01T12:00:00Z",
        "--seed",
        "7",
    )
    assert code == 0, err

    code, out, err = _run_cli(capsys, "export", "observations", "--db", db)
    assert code == 0 and err == ""
    columns, rows = _rows(out)
    assert columns == list(OBSERVATION_COLUMNS)
    assert len(rows) > 0
    assert "\r" not in out
    assert out.endswith("\n")

    # --out writes UTF-8 without BOM or CR and prints a JSON summary instead of the CSV.
    target = tmp_path / "allocations.csv"
    code, summary_out, err = _run_cli(
        capsys,
        "export",
        "allocations",
        "--db",
        db,
        "--policy",
        ALLOCATION_POLICY_ID,
        "--out",
        str(target),
    )
    assert code == 0 and err == ""
    summary = json.loads(summary_out)
    assert summary == {"export": "allocations", "rows": summary["rows"], "out": str(target)}
    raw = target.read_bytes()
    assert not raw.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in raw
    a_columns, a_rows = _rows(raw.decode("utf-8"))
    assert a_columns == list(ALLOCATION_COLUMNS)
    assert len(a_rows) == summary["rows"] > 0
    assert {r["policy"] for r in a_rows} == {ALLOCATION_POLICY_ID}

    # "-" means stdout even when an empty --out value is not accepted as a file.
    code, out, err = _run_cli(capsys, "export", "unattributed", "--db", db, "--out", "-")
    assert code == 0 and err == ""
    assert _rows(out)[0] == list(UNATTRIBUTED_COLUMNS)


def test_cli_export_by_run_id(tmp_path, capsys):
    from tracecarbon.storage import Database

    db = str(tmp_path / "export-run.db")
    code, _out, err = _run_cli(
        capsys,
        "demo",
        "seed",
        "--db",
        db,
        "--windows",
        "2",
        "--window-minutes",
        "2",
        "--now",
        "2026-03-01T12:00:00Z",
        "--seed",
        "7",
    )
    assert code == 0, err
    database = Database(db)
    database.migrate()
    try:
        runs = database.allocation_runs(limit=10)
    finally:
        database.close()
    assert runs
    run_id = runs[0].run_id

    code, out, err = _run_cli(capsys, "export", "allocations", "--db", db, "--run-id", run_id)
    assert code == 0 and err == ""
    columns, rows = _rows(out)
    assert columns == list(ALLOCATION_COLUMNS)
    assert rows and {r["run_id"] for r in rows} == {run_id}

    code, out, err = _run_cli(capsys, "export", "unattributed", "--db", db, "--run-id", run_id)
    assert code == 0 and err == ""
    u_columns, u_rows = _rows(out)
    assert u_columns == list(UNATTRIBUTED_COLUMNS)
    assert all(r["run_id"] == run_id for r in u_rows)

    for kind in ("allocations", "unattributed", "allocation-runs"):
        code, out, err = _run_cli(capsys, "export", kind, "--db", db, "--run-id", "alr_missing")
        assert code == 2 and out == ""
        assert "error:" in err and "alr_missing" in err and "not found" in err


def test_cli_export_errors_and_empty_database(tmp_path, capsys):
    db = str(tmp_path / "empty.db")
    code, out, err = _run_cli(capsys, "export", "observations", "--db", db)
    assert code == 0 and err == ""
    assert out == ",".join(OBSERVATION_COLUMNS) + "\n"

    code, out, err = _run_cli(capsys, "export", "allocations", "--db", db, "--policy", "no-such-policy/v9")
    assert code == 2 and out == ""
    assert "error:" in err and "no-such-policy/v9" in err

    code, out, err = _run_cli(capsys, "export", "observations", "--db", db, "--start", "yesterday")
    assert code == 2 and out == ""
    assert "error:" in err and "ISO-8601" in err

    code, out, err = _run_cli(
        capsys,
        "export",
        "unattributed",
        "--db",
        db,
        "--start",
        "2026-03-01T12:00:00Z",
        "--end",
        "2026-03-01T12:00:00Z",
    )
    assert code == 2 and out == ""
    assert "error: --end must be later than --start" in err

    with pytest.raises(SystemExit) as exc:
        _run_cli(
            capsys,
            "export",
            "observations",
            "--db",
            db,
            "--measurement-type",
            "bogus",
        )
    assert exc.value.code == 2
    assert "invalid choice" in capsys.readouterr().err

    code, out, err = _run_cli(
        capsys,
        "export",
        "observations",
        "--db",
        db,
        "--out",
        str(tmp_path),
    )
    assert code == 2 and out == ""
    assert "error: could not write CSV" in err


def test_traces_csv_export_filters_ordering_formula_escaping_and_empty(db, make_observation, make_span, t0):
    assert export_traces_csv(db) == ",".join(TRACE_COLUMNS) + "\n"

    obs = make_observation(
        value=120.0, unit="J", start=t0, end=t0 + timedelta(seconds=20), target=API, source="src.a"
    )
    s1 = make_span(
        span_id="sp1",
        trace_id="trace_b",
        service="api",
        name='=SUM(1,2), "quoted"',
        resource=API,
        start=t0,
        end=t0 + timedelta(seconds=10),
    )
    s2 = make_span(
        span_id="sp2",
        trace_id="trace_a",
        service="api",
        name="GET /health",
        resource=API,
        start=t0,
        end=t0 + timedelta(seconds=5),
    )
    s3 = make_span(
        span_id="sp3",
        trace_id="trace_c",
        service="+worker",
        name="@ failing job",
        resource=ResourceIdentity(container_id="c9", host_name="h9", service_name="+worker"),
        start=t0 + timedelta(seconds=10),
        end=t0 + timedelta(seconds=15),
    ).model_copy(update={"status_code": "STATUS_CODE_ERROR"})
    db.insert_spans([s1, s2, s3])
    db.insert_observations([obs])
    run_allocation(db)

    # Default order is desc by start_time, breaking ties by trace_id asc (trace_c, then trace_a, trace_b).
    desc_csv = export_traces_csv(db)
    cols, desc_rows = _rows(desc_csv)
    assert cols == list(TRACE_COLUMNS)
    assert [r["trace_id"] for r in desc_rows] == ["trace_c", "trace_a", "trace_b"]

    # Formula prefixes (=, +, @) are neutralized with a leading single quote.
    by_tid = {r["trace_id"]: r for r in desc_rows}
    assert by_tid["trace_b"]["root_name"] == '\'=SUM(1,2), "quoted"'
    assert by_tid["trace_c"]["root_service"] == "'+worker"
    assert by_tid["trace_c"]["root_name"] == "'@ failing job"
    assert json.loads(by_tid["trace_c"]["services"]) == ["'+worker"]
    assert by_tid["trace_c"]["status"] == "error"
    assert float(by_tid["trace_a"]["current_allocated_joules"]) > 0.0
    assert float(by_tid["trace_a"]["current_allocated_kwh"]) == pytest.approx(
        float(by_tid["trace_a"]["current_allocated_joules"]) / 3_600_000.0
    )

    # order=asc puts earlier start_time first, ties still broken by trace_id asc.
    _, asc_rows = _rows(export_traces_csv(db, order="asc"))
    assert [r["trace_id"] for r in asc_rows] == ["trace_a", "trace_b", "trace_c"]

    # Filters: status, service, search, window
    assert [r["trace_id"] for r in _rows(export_traces_csv(db, status="error"))[1]] == ["trace_c"]
    assert [r["trace_id"] for r in _rows(export_traces_csv(db, status="ok", order="asc"))[1]] == [
        "trace_a",
        "trace_b",
    ]
    assert [r["trace_id"] for r in _rows(export_traces_csv(db, service="api", order="asc"))[1]] == [
        "trace_a",
        "trace_b",
    ]
    assert [r["trace_id"] for r in _rows(export_traces_csv(db, search="health"))[1]] == ["trace_a"]
    assert [r["trace_id"] for r in _rows(export_traces_csv(db, start=t0 + timedelta(seconds=10)))[1]] == [
        "trace_c"
    ]

    with pytest.raises(ValueError, match="order"):
        export_traces_csv(db, order="sideways")
    with pytest.raises(ValueError, match="status"):
        export_traces_csv(db, status="weird")
    with pytest.raises(ValueError, match="later than"):
        export_traces_csv(db, start=t0 + timedelta(seconds=5), end=t0)
