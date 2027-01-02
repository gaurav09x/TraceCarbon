import gzip
import io
import json
from pathlib import Path

import pytest
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest
from opentelemetry.proto.common.v1.common_pb2 import AnyValue, KeyValue
from opentelemetry.proto.resource.v1.resource_pb2 import Resource
from opentelemetry.proto.trace.v1.trace_pb2 import ResourceSpans, ScopeSpans, Span

CODECARBON = """timestamp,project_name,run_id,duration,emissions,energy_consumed,cpu_energy,gpu_energy,ram_energy,codecarbon_version,tracking_mode
2026-03-01T12:00:00+00:00,checkout,run-1,120,0.5,0.004,0.002,0.0,0.002,3.3.3,machine
2026-03-01T12:01:00+00:00,checkout,run-2,120,0.7,0.006,0.003,0.0,0.003,3.3.3,machine
"""

POWERJOULAR = """Timestamp,CPU Usage,Total Power,CPU Power,GPU Power
1772366400,12.5,45.2,30.1,5.0
1772366401,20.0,48.0,33.0,5.0
1772366402,18.0,46.0,31.0,5.0
"""

KEPLER = """kepler_container_cpu_joules_total{container_id="ctr-1",container_name="storefront",node_name="node-a",zone="package"} 1000 1772366400000
kepler_container_cpu_joules_total{container_id="ctr-1",container_name="storefront",node_name="node-a",zone="package"} 4600 1772366410000
"""


def _otlp_proto(trace_suffix: str = "aa") -> bytes:
    start_ns = 1_772_366_400_000_000_000
    request = ExportTraceServiceRequest(
        resource_spans=[
            ResourceSpans(
                resource=Resource(
                    attributes=[
                        KeyValue(key="service.name", value=AnyValue(string_value="checkout")),
                        KeyValue(key="container.id", value=AnyValue(string_value="ctr-ingested")),
                        KeyValue(key="host.name", value=AnyValue(string_value="node-ingested")),
                    ]
                ),
                scope_spans=[
                    ScopeSpans(
                        spans=[
                            Span(
                                trace_id=bytes.fromhex(trace_suffix * 16),
                                span_id=bytes.fromhex("ab" * 8),
                                name="POST /api/checkout",
                                kind=Span.SPAN_KIND_SERVER,
                                start_time_unix_nano=start_ns,
                                end_time_unix_nano=start_ns + 1_000_000_000,
                                attributes=[
                                    KeyValue(key="http.request.method", value=AnyValue(string_value="POST"))
                                ],
                            )
                        ]
                    )
                ],
            )
        ]
    )
    return request.SerializeToString()


# ---------------------------------------------------------------------------
# meta
# ---------------------------------------------------------------------------


def test_health_reports_versions_and_storage(client):
    response = client.get("/api/v1/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["api_version"] == "v1"
    assert body["schema_version"] == "1.0"
    assert body["storage"]["schema_version"] == 3
    assert body["storage"]["spans"] == 0
    assert body["storage"]["allocation_runs"] == 0
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cache-Control"] == "no-store"


def test_security_headers_csp_on_app_and_api_but_not_docs(client):
    api = client.get("/api/v1/health")
    csp = api.headers["Content-Security-Policy"]
    assert "default-src 'self'" in csp
    assert "script-src 'self'" in csp
    assert "frame-ancestors 'none'" in csp
    assert api.headers["X-Frame-Options"] == "DENY"
    assert api.headers["Referrer-Policy"] == "no-referrer"
    # Static UI responses pass through the same middleware (404 here: no web_dir in tests).
    root = client.get("/")
    assert root.headers["Content-Security-Policy"] == csp
    # Swagger/ReDoc load assets from a CDN, so they are deliberately exempt.
    assert "Content-Security-Policy" not in client.get("/docs").headers
    assert "Content-Security-Policy" not in client.get("/openapi.json").headers


def test_import_size_limit_env_parsing(monkeypatch):
    from tracecarbon.api import app as app_module

    monkeypatch.setenv("TRACECARBON_MAX_IMPORT_BYTES", "1234")
    assert app_module._int_env("TRACECARBON_MAX_IMPORT_BYTES", 99) == 1234
    monkeypatch.setenv("TRACECARBON_MAX_IMPORT_BYTES", "not-a-number")
    assert app_module._int_env("TRACECARBON_MAX_IMPORT_BYTES", 99) == 99
    monkeypatch.setenv("TRACECARBON_MAX_IMPORT_BYTES", "-5")
    assert app_module._int_env("TRACECARBON_MAX_IMPORT_BYTES", 99) == 99
    monkeypatch.delenv("TRACECARBON_MAX_IMPORT_BYTES", raising=False)
    assert app_module._int_env("TRACECARBON_MAX_IMPORT_BYTES", 99) == 99


def test_openapi_documents_versioned_routes(client):
    spec = client.get("/openapi.json").json()
    assert spec["info"]["title"] == "TraceCarbon API"
    assert spec["info"]["license"]["name"] == "Apache-2.0"
    paths = set(spec["paths"])
    expected = {
        "/api/v1/health",
        "/api/v1/overview",
        "/api/v1/services",
        "/api/v1/traces",
        "/api/v1/traces/{trace_id}",
        "/api/v1/measurements",
        "/api/v1/measurements/{observation_id}",
        "/api/v1/correlation/summary",
        "/api/v1/allocations",
        "/api/v1/allocations/run",
        "/api/v1/allocations/runs",
        "/api/v1/allocations/runs/{run_id}",
        "/api/v1/allocations/summary",
        "/api/v1/allocations/{allocation_id}",
        "/api/v1/import",
        "/api/v1/adapters",
        "/api/v1/sci/calculate",
        "/api/v1/sci/reports",
        "/api/v1/sci/reports/{report_id}",
        "/api/v1/sci/reports/{report_id}/export",
        "/v1/traces",
    }
    assert expected <= paths
    assert client.get("/docs").status_code == 200


def test_adapters_lists_available_and_planned(client):
    body = client.get("/api/v1/adapters").json()
    assert set(body["available"]) == {
        "codecarbon-csv",
        "powerjoular-csv",
        "kepler-prometheus",
        "scaphandre-prometheus",
        "scaphandre-json",
        "generic-json",
        "green-metrics-tool-export",
    }
    assert "spanergy" in body["planned"]
    for adapter in body["adapters"]:
        assert adapter["limitations"], adapter["id"]


def test_empty_database_overview_and_lists(client):
    overview = client.get("/api/v1/overview").json()
    assert overview["totals"]["spans"] == 0
    assert overview["synthetic_data_present"] is False
    assert overview["synthetic_notice"] is None
    assert overview["latest_allocation_run"] is None
    assert client.get("/api/v1/services").json() == {"services": [], "total": 0}
    assert client.get("/api/v1/traces").json()["traces"] == []
    assert client.get("/api/v1/measurements").json()["total"] == 0
    assert client.get("/api/v1/allocations").json()["allocations"] == []
    assert client.get("/api/v1/sci/reports").json()["total"] == 0


def test_unknown_resources_return_404(client):
    assert client.get("/api/v1/traces/nope").status_code == 404
    assert client.get("/api/v1/measurements/obs_nope").status_code == 404
    assert client.get("/api/v1/sci/reports/sci_nope").status_code == 404
    assert client.get("/api/v1/sci/reports/sci_nope/export").status_code == 404


def test_invalid_parameters_are_validated(client):
    assert client.get("/api/v1/traces?limit=0").status_code == 422
    assert client.get("/api/v1/traces?limit=500").status_code == 422
    assert client.get("/api/v1/traces?offset=-1").status_code == 422
    assert client.get("/api/v1/traces?status=weird").status_code == 422
    assert client.get("/api/v1/traces?order=sideways").status_code == 422
    assert client.get("/api/v1/measurements?evidence_class=made-up").status_code == 422
    assert client.get("/api/v1/measurements?measurement_type=power").status_code == 200
    assert client.get("/api/v1/traces?start=not-a-date").status_code == 422
    assert client.get("/api/v1/allocations?limit=999").status_code == 422


# ---------------------------------------------------------------------------
# seeded demo through the API
# ---------------------------------------------------------------------------


def test_seeded_overview_marks_data_as_synthetic(seeded_client):
    overview = seeded_client.get("/api/v1/overview").json()
    assert overview["synthetic_data_present"] is True
    assert "SYNTHETIC" in overview["synthetic_notice"]
    assert overview["totals"]["observations"] == 3
    assert overview["observations_by_evidence_class"]["synthetic"]["count"] == 3
    assert overview["sources"][0]["source"] == "synthetic.fixture"
    assert overview["sources"][0]["evidence_classes"] == ["synthetic"]
    run = overview["latest_allocation_run"]
    assert run["policy"] == "concurrent-equal-share/v1"
    assert run["spans_allocated"] > 0
    assert 0 < run["conservation_ratio"] < 1
    assert run["unattributed_joules_total"] > 0
    assert overview["latest_allocation_totals"]["allocated_joules"] > 0
    assert overview["totals"]["sci_reports"] == 2
    assert overview["totals"]["sci_reports_complete"] == 1


def test_seeded_services_and_correlation(seeded_client):
    services = {s["service_name"]: s for s in seeded_client.get("/api/v1/services").json()["services"]}
    assert {"storefront", "billing"} <= set(services)
    storefront = services["storefront"]
    assert storefront["spans"] > 0
    assert storefront["allocated_joules"] > 0
    assert storefront["correlation"]["correlated"] > storefront["correlation"]["unmatched"]
    assert "container_id" in storefront["identities"]
    billing = services["billing"]
    assert billing["allocated_joules"] == 0.0
    assert billing["correlation"]["unmatched"] == billing["spans"]
    summary = seeded_client.get("/api/v1/correlation/summary").json()
    total = (
        summary["status_counts"]["correlated"]
        + summary["status_counts"]["ambiguous"]
        + summary["status_counts"]["unmatched"]
    )
    assert total == summary["spans_considered"] > 0
    assert summary["basis_counts"].get("container_id", 0) > 0
    assert summary["status_counts"]["ambiguous"] == 0


def test_traces_pagination_filters_and_search(seeded_client):
    page1 = seeded_client.get("/api/v1/traces?limit=5&offset=0").json()
    page2 = seeded_client.get("/api/v1/traces?limit=5&offset=5").json()
    assert page1["total"] == page2["total"] > 10
    ids1 = [t["trace_id"] for t in page1["traces"]]
    ids2 = [t["trace_id"] for t in page2["traces"]]
    assert len(ids1) == 5 and len(ids2) == 5 and not set(ids1) & set(ids2)

    billing = seeded_client.get("/api/v1/traces?service=billing&limit=50").json()
    assert billing["total"] > 0
    assert all(t["root_service"] == "billing" for t in billing["traces"])
    assert all(t["correlation"]["correlated"] == 0 for t in billing["traces"])

    errors = seeded_client.get("/api/v1/traces?status=error&limit=50").json()
    assert all(t["status"] == "error" and t["error_count"] > 0 for t in errors["traces"])
    ok = seeded_client.get("/api/v1/traces?status=ok&limit=50").json()
    assert all(t["status"] == "ok" and t["error_count"] == 0 for t in ok["traces"])
    assert errors["total"] + ok["total"] == page1["total"]

    searched = seeded_client.get("/api/v1/traces?search=catalog&limit=100").json()
    assert searched["total"] > 0
    assert all(t["root_name"] == "GET /api/catalog" for t in searched["traces"])

    outside = seeded_client.get("/api/v1/traces?start=2020-01-01T00:00:00Z&end=2020-01-02T00:00:00Z").json()
    assert outside["total"] == 0


def test_traces_order_param(seeded_client):
    default = seeded_client.get("/api/v1/traces?limit=200").json()["traces"]
    desc = seeded_client.get("/api/v1/traces?limit=200&order=desc").json()["traces"]
    asc = seeded_client.get("/api/v1/traces?limit=200&order=asc").json()["traces"]
    assert len(default) > 1
    assert [t["trace_id"] for t in default] == [t["trace_id"] for t in desc]
    desc_starts = [t["start_time"] for t in desc]
    asc_starts = [t["start_time"] for t in asc]
    assert desc_starts == sorted(desc_starts, reverse=True)
    assert asc_starts == sorted(asc_starts)
    assert asc_starts[0] < desc_starts[0]
    assert seeded_client.get("/api/v1/traces?order=invalid").status_code == 422


def test_trace_detail_correlated_trace_has_allocations(seeded_client):
    traces = seeded_client.get("/api/v1/traces?service=storefront&limit=100").json()["traces"]
    target = next(t for t in traces if t["correlation"]["correlated"] == t["span_count"])
    detail = seeded_client.get(f"/api/v1/traces/{target['trace_id']}").json()
    assert detail["trace_id"] == target["trace_id"]
    assert detail["span_count"] == target["span_count"]
    assert detail["correlation_totals"]["correlated"] == detail["span_count"]
    assert detail["allocated_joules_total"] > 0
    assert "not measurements" in detail["allocated_note"]
    total = sum(s["allocated_joules"] for s in detail["spans"])
    assert total == pytest.approx(detail["allocated_joules_total"])
    assert sum(s["allocated_share_of_trace"] for s in detail["spans"]) == pytest.approx(1.0)
    for s in detail["spans"]:
        assert s["correlation"]["status"] == "correlated"
        assert s["allocations"], s["span"]["name"]
        alloc = s["allocations"][0]
        assert alloc["evidence_class"] == "allocated"
        assert alloc["policy"] == "concurrent-equal-share/v1"
        assert alloc["target_basis"] == "container_id"
        assert alloc["basis"]
        assert alloc["assumptions"] and alloc["limitations"]
        assert alloc["inputs"]["observation_evidence_class"] == "synthetic"


def test_trace_detail_unmatched_trace_shows_zero_allocation_and_reason(seeded_client):
    billing = seeded_client.get("/api/v1/traces?service=billing&limit=1").json()["traces"][0]
    detail = seeded_client.get(f"/api/v1/traces/{billing['trace_id']}").json()
    assert detail["allocated_joules_total"] == 0.0
    assert detail["correlation_totals"] == {
        "correlated": 0,
        "ambiguous": 0,
        "unmatched": detail["span_count"],
    }
    for s in detail["spans"]:
        assert s["allocations"] == []
        assert s["correlation"]["status"] == "unmatched"
        assert "identity did not match" in s["correlation"]["reason"]


def test_measurements_filters_and_detail(seeded_client):
    listing = seeded_client.get("/api/v1/measurements?limit=2").json()
    assert listing["total"] == 3
    assert len(listing["measurements"]) == 2
    assert listing["limit"] == 2
    filtered = seeded_client.get(
        "/api/v1/measurements?evidence_class=synthetic&source=synthetic.fixture"
    ).json()
    assert filtered["total"] == 3
    none = seeded_client.get("/api/v1/measurements?evidence_class=measured").json()
    assert none["total"] == 0
    by_container = seeded_client.get("/api/v1/measurements?container_id=ctr-storefront-01").json()
    assert by_container["total"] == 3
    by_host = seeded_client.get("/api/v1/measurements?host=demo-host").json()
    assert by_host["total"] == 3
    window = seeded_client.get(
        "/api/v1/measurements?start=2020-01-01T00:00:00Z&end=2020-01-02T00:00:00Z"
    ).json()
    assert window["total"] == 0

    sample = listing["measurements"][0]
    assert sample["evidence_class"] == "synthetic"
    assert sample["adapter"] == "synthetic-fixture"
    assert sample["normalized_unit"] == "J"
    assert sample["quality"]["warnings"]
    detail = seeded_client.get(f"/api/v1/measurements/{sample['observation_id']}").json()
    assert detail["derived_scalar"]["unit"] == "J"
    assert detail["derived_scalar"]["value"] == pytest.approx(sample["normalized_value"])
    assert detail["raw_reference"]["imported_from"] == "tracecarbon demo seed"
    coverage = detail["coverage"]
    assert coverage["series_observations"] in (1, 3)
    assert coverage["missing_intervals_total"] >= 0
    assert "Nothing is known about time before" in coverage["note"]
    correlation = detail["correlation"]
    assert correlation["traces_total"] >= len(correlation["traces"])
    assert "not stored evidence" in correlation["note"]

    # The seeded energy windows form one contiguous series: no internal gaps.
    energy = seeded_client.get("/api/v1/measurements?measurement_type=energy").json()["measurements"][0]
    energy_detail = seeded_client.get(f"/api/v1/measurements/{energy['observation_id']}").json()
    assert energy_detail["coverage"]["series_observations"] == 3
    assert energy_detail["coverage"]["missing_intervals"] == []
    assert energy_detail["coverage"]["coverage_ratio"] == pytest.approx(1.0)
    assert energy_detail["correlation"]["correlated_spans"] > 0
    trace_ids = {t["trace_id"] for t in energy_detail["correlation"]["traces"]}
    assert trace_ids <= {
        t["trace_id"] for t in seeded_client.get("/api/v1/traces?limit=200").json()["traces"]
    }


def test_allocations_listing_runs_and_summary(seeded_client):
    allocations = seeded_client.get("/api/v1/allocations?limit=3").json()
    assert allocations["total"] > 3
    assert len(allocations["allocations"]) == 3
    sample = allocations["allocations"][0]
    assert sample["evidence_class"] == "allocated"
    single = seeded_client.get(f"/api/v1/allocations/{sample['allocation_id']}")
    assert single.status_code == 200
    assert single.json() == sample
    assert seeded_client.get("/api/v1/allocations/alr_does_not_exist").status_code == 404
    # Literal sibling routes are not swallowed by the {allocation_id} route.
    assert seeded_client.get("/api/v1/allocations/runs").json()["runs"]
    assert "allocated_joules" in seeded_client.get("/api/v1/allocations/summary").json()
    by_trace = seeded_client.get(f"/api/v1/allocations?trace_id={sample['trace_id']}").json()
    assert by_trace["total"] >= 1
    by_service = seeded_client.get("/api/v1/allocations?service=billing").json()
    assert by_service["total"] == 0

    runs = seeded_client.get("/api/v1/allocations/runs").json()["runs"]
    assert len(runs) == 1
    assert runs[0]["spans_allocated"] > 0

    summary = seeded_client.get("/api/v1/allocations/summary?service=storefront").json()
    assert summary["allocated_joules"] > 0
    assert summary["allocated_kwh"] == pytest.approx(summary["allocated_joules"] / 3_600_000)
    assert summary["policy"] == "concurrent-equal-share/v1"
    assert summary["assumptions"] and summary["limitations"]
    assert summary["unattributed_joules_total"] > 0
    assert 0 < summary["conservation_ratio"] < 1

    empty = seeded_client.get("/api/v1/allocations/summary?service=nonexistent").json()
    assert empty["allocated_joules"] == 0.0
    assert "No allocation records" in empty["note"]


def test_allocations_by_service_breakdown_and_filters(seeded_client):
    response = seeded_client.get("/api/v1/allocations/by-service")
    assert response.status_code == 200
    body = response.json()
    assert body["evidence_class"] == "allocated"
    assert body["mixed_policies"] is False
    assert body["policies"][0]["policy"] == "concurrent-equal-share/v1"
    assert body["scope"] == {
        "start": None,
        "end": None,
        "service_name": None,
        "policy": None,
    }
    assert body["totals_by_policy"][0]["allocated_joules"] > 0
    services = body["services"]
    assert services and all(s["evidence_class"] == "allocated" for s in services)
    assert any(s["service_name"] == "storefront" for s in services)
    assert any(w["observation_id"] for s in services for w in s["windows"])
    assert body["unattributed"]
    assert body["totals_by_policy"][0]["unattributed_joules"] > 0

    only_storefront = seeded_client.get("/api/v1/allocations/by-service?service=storefront").json()
    assert {s["service_name"] for s in only_storefront["services"]} == {"storefront"}
    assert only_storefront["scope"]["service_name"] == "storefront"
    assert all(u["service_name"] == "storefront" for u in only_storefront["unattributed"])

    weighted_filter = seeded_client.get("/api/v1/allocations/by-service?policy=cpu-time-weighted/v1").json()
    assert weighted_filter["services"] == []
    assert weighted_filter["totals_by_policy"] == []
    assert weighted_filter["unattributed"] == []

    window = seeded_client.get(
        "/api/v1/allocations/by-service?start=2020-01-01T00:00:00Z&end=2020-01-02T00:00:00Z"
    ).json()
    assert window["services"] == []
    assert window["unattributed"] == []
    assert window["totals_by_policy"] == []

    unknown = seeded_client.get("/api/v1/allocations/by-service?policy=magic-ai-v2")
    assert unknown.status_code == 422
    assert "unknown allocation policy" in unknown.json()["detail"]
    inverted = seeded_client.get(
        "/api/v1/allocations/by-service?start=2026-03-01T13:00:00Z&end=2026-03-01T12:00:00Z"
    )
    assert inverted.status_code == 422
    assert "end must be later than start" in inverted.json()["detail"]
    assert seeded_client.get("/api/v1/allocations/by-service?start=nope").status_code == 422


def test_allocation_run_endpoint_recomputes_window(seeded_client):
    before = seeded_client.get("/api/v1/allocations/runs").json()["runs"]
    response = seeded_client.post(
        "/api/v1/allocations/run",
        json={"window_start": "2020-01-01T00:00:00Z", "window_end": "2020-01-02T00:00:00Z"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["run"]["spans_allocated"] == 0
    assert body["run"]["matched_observation_joules"] == 0.0
    assert any("no energy or power observations" in w for w in body["run"]["warnings"])
    after = seeded_client.get("/api/v1/allocations/runs").json()["runs"]
    assert len(after) == len(before) + 1

    bad_window = seeded_client.post(
        "/api/v1/allocations/run",
        json={"window_start": "2026-03-01T12:00:00Z", "window_end": "2026-03-01T11:00:00Z"},
    )
    assert bad_window.status_code == 422
    bad_policy = seeded_client.post("/api/v1/allocations/run", json={"policy": "magic"})
    assert bad_policy.status_code == 422


def test_allocation_policy_listing_and_selection(seeded_client):
    info = seeded_client.get("/api/v1/allocation-policies").json()
    assert info["default"] == "concurrent-equal-share/v1"
    assert [p["id"] for p in info["policies"]] == [
        "concurrent-equal-share/v1",
        "cpu-time-weighted/v1",
    ]
    weighted = info["policies"][1]
    assert {p["name"] for p in weighted["parameters"]} == {
        "cpu_time_attribute",
        "weight_unit",
        "fallback_weight_basis",
    }
    assert weighted["parameters"][0]["description"]

    before = seeded_client.get("/api/v1/allocations?limit=200").json()
    assert before["total"] >= len(before["allocations"]) > 0
    assert {a["policy"] for a in before["allocations"]} == {"concurrent-equal-share/v1"}
    before_joules = seeded_client.get("/api/v1/allocations/summary").json()["allocated_joules"]

    response = seeded_client.post("/api/v1/allocations/run", json={"policy": "cpu-time-weighted/v1"})
    assert response.status_code == 200
    body = response.json()
    assert body["run"]["policy"] == "cpu-time-weighted/v1"
    assert body["run"]["policy_version"] == "1"
    assert body["run"]["policy_parameters"]["weight_unit"] == "ms"
    assert body["run"]["conservation_ratio"] > 0

    after = seeded_client.get("/api/v1/allocations?limit=200").json()
    assert after["total"] == body["records_stored"]
    assert {a["policy"] for a in after["allocations"]} == {"cpu-time-weighted/v1"}
    assert all(a["policy_parameters"]["weight_unit"] == "ms" for a in after["allocations"])
    assert {a["inputs"]["span_weight_source"] for a in after["allocations"]} == {"duration_proxy"}
    after_joules = seeded_client.get("/api/v1/allocations/summary").json()["allocated_joules"]
    assert after_joules == pytest.approx(before_joules)
    assert after_joules <= body["run"]["matched_observation_joules"]

    filtered = seeded_client.get("/api/v1/allocations?policy=cpu-time-weighted/v1&limit=200").json()
    assert filtered["total"] == after["total"]
    old_policy = seeded_client.get("/api/v1/allocations?policy=concurrent-equal-share/v1").json()
    assert old_policy["total"] == 0
    summary = seeded_client.get("/api/v1/allocations/summary?service=storefront").json()
    assert summary["policy"] == "cpu-time-weighted/v1"
    assert summary["policy_parameters"]["cpu_time_attribute"] == "tracecarbon.cpu_time_ms"

    runs = seeded_client.get("/api/v1/allocations/runs").json()["runs"]
    assert [r["policy"] for r in runs[:2]] == [
        "cpu-time-weighted/v1",
        "concurrent-equal-share/v1",
    ]
    bad = seeded_client.post("/api/v1/allocations/run", json={"policy": "magic-ai-v2"})
    assert bad.status_code == 422
    assert "unknown allocation policy" in bad.json()["detail"]
    # The rejected run stored nothing and left the weighted shares in place.
    unchanged = seeded_client.get("/api/v1/allocations?limit=200").json()
    assert unchanged["total"] == after["total"]
    assert seeded_client.get("/api/v1/allocations/runs").json()["runs"][0]["policy"] == (
        "cpu-time-weighted/v1"
    )


# ---------------------------------------------------------------------------
# SCI
# ---------------------------------------------------------------------------

SCI_BODY = {
    "boundary": "checkout service and its allocated share of supporting infrastructure",
    "functional_unit": "API request",
    "r_value": 50,
    "period_start": "2026-03-01T12:00:00Z",
    "period_end": "2026-03-01T13:00:00Z",
    "energy": {"value": 3.6, "unit": "MJ", "source": "measured fixture", "evidence_class": "measured"},
    "carbon_intensity": {
        "value": 0.25,
        "unit": "kgCO2e/kWh",
        "source": "grid fixture",
        "evidence_class": "measured",
    },
    "embodied": {
        "value": 250,
        "unit": "gCO2e",
        "source": "vendor LCA fixture",
        "evidence_class": "estimated",
    },
    "assumptions": ["fixture values"],
}


def test_sci_calculate_complete_and_export(client):
    response = client.post("/api/v1/sci/calculate", json=SCI_BODY)
    assert response.status_code == 201
    report = response.json()
    # E = 3.6 MJ = 1 kWh; I = 250 g/kWh -> O = 250 g; C = 250 + 250 = 500 g; SCI = 500 / 50 = 10
    assert report["status"] == "complete"
    assert report["normalized"]["energy_kwh"] == pytest.approx(1.0)
    assert report["normalized"]["carbon_intensity_g_per_kwh"] == pytest.approx(250.0)
    assert report["result"]["sci_value"] == pytest.approx(10.0)
    assert report["result"]["unit"] == "gCO2e per API request"
    assert report["specification_version"] == "1.1.0"
    assert report["iso_reference"] == "ISO/IEC 21031:2024"
    assert any("not a direct measurement" in w or "estimated" in w for w in report["warnings"])
    assert len(report["report_sha256"]) == 64
    assert report["disclaimer"]

    listed = client.get("/api/v1/sci/reports").json()
    assert listed["total"] == 1
    fetched = client.get(f"/api/v1/sci/reports/{report['report_id']}").json()
    assert fetched["report_sha256"] == report["report_sha256"]

    md = client.get(f"/api/v1/sci/reports/{report['report_id']}/export?format=markdown")
    assert md.status_code == 200
    assert md.headers["content-type"].startswith("text/markdown")
    assert "attachment" in md.headers["content-disposition"]
    assert "SCI = (O + M) / R" in md.text
    assert "ISO/IEC 21031:2024" in md.text
    assert "does not certify compliance" in md.text

    as_json = client.get(f"/api/v1/sci/reports/{report['report_id']}/export?format=json")
    assert as_json.status_code == 200
    assert as_json.json()["report_id"] == report["report_id"]
    assert client.get(f"/api/v1/sci/reports/{report['report_id']}/export?format=pdf").status_code == 422


def test_sci_calculate_incomplete_when_inputs_missing(client):
    body = {**SCI_BODY, "embodied": None}
    response = client.post("/api/v1/sci/calculate", json=body)
    assert response.status_code == 201
    report = response.json()
    assert report["status"] == "incomplete"
    assert report["result"] is None
    assert report["missing_inputs"] == ["embodied emissions (M)"]
    assert report["operational_emissions_g"] == pytest.approx(250.0)
    md = client.get(f"/api/v1/sci/reports/{report['report_id']}/export?format=markdown").text
    assert "Incomplete — no SCI value was produced." in md


def test_sci_calculate_validation_errors(client):
    assert client.post("/api/v1/sci/calculate", json={**SCI_BODY, "r_value": 0}).status_code == 422
    assert client.post("/api/v1/sci/calculate", json={**SCI_BODY, "functional_unit": ""}).status_code == 422
    bad_unit = {**SCI_BODY, "energy": {"value": 1, "unit": "W", "source": "x", "evidence_class": "measured"}}
    assert client.post("/api/v1/sci/calculate", json=bad_unit).status_code == 422
    missing_source = {
        **SCI_BODY,
        "energy": {"value": 1, "unit": "kWh", "source": "", "evidence_class": "measured"},
    }
    assert client.post("/api/v1/sci/calculate", json=missing_source).status_code == 422
    bad_period = {**SCI_BODY, "period_end": "2026-03-01T11:00:00Z"}
    assert client.post("/api/v1/sci/calculate", json=bad_period).status_code == 422
    assert client.get("/api/v1/sci/reports").json()["total"] == 0


# ---------------------------------------------------------------------------
# import
# ---------------------------------------------------------------------------


def _import(client, adapter: str, content: str | bytes, filename: str = "snapshot.txt", **fields):
    data = {k: str(v) for k, v in fields.items() if v is not None}
    payload = content.encode("utf-8") if isinstance(content, str) else content
    return client.post(
        "/api/v1/import",
        data={"adapter": adapter, **data},
        files={"file": (filename, io.BytesIO(payload), "text/plain")},
    )


def test_import_gmt_runtime(client):
    text = (Path(__file__).resolve().parents[1] / "examples/green-metrics-tool/runtime.json").read_text()
    response = _import(client, "green-metrics-tool-export", text, "runtime.json", host="demo")
    assert response.status_code == 200
    assert response.json()["inserted"] == 2
    assert response.json()["evidence_classes"] == ["synthetic"]
    again = _import(client, "green-metrics-tool-export", text, "runtime.json", host="demo")
    assert again.json()["duplicates_skipped"] == 2


def test_import_utc_offset_form_field(client):
    csv_text = "timestamp,duration,energy_consumed\n2026-12-29T16:12:02,10,0.001\n"
    ok = _import(client, "codecarbon-csv", csv_text, "emissions.csv", host="h", utc_offset="+05:30")
    assert ok.status_code == 200
    assert ok.json()["preview"][0]["period_end"] == "2026-12-29T10:42:02+00:00"
    bad = _import(client, "codecarbon-csv", csv_text, "emissions.csv", host="h", utc_offset="IST")
    assert bad.status_code == 422
    assert "utc_offset" in bad.json()["detail"]


def test_import_codecarbon_is_idempotent(client):
    first = _import(
        client,
        "codecarbon-csv",
        CODECARBON,
        "emissions.csv",
        host="node-1",
        container_id="ctr-1",
        service="checkout",
    )
    assert first.status_code == 200
    body = first.json()
    assert body["inserted"] == 2
    assert body["duplicates_skipped"] == 0
    assert body["evidence_classes"] == ["estimated"]
    assert body["sources"] == ["codecarbon"]
    assert body["synthetic"] is False
    assert body["adapter"] == "codecarbon-csv"
    assert body["preview"][0]["normalized_unit"] == "J"
    assert body["preview"][0]["value"] == pytest.approx(0.004)
    assert body["preview"][0]["period_end"] == "2026-03-01T12:00:00+00:00"
    assert body["preview"][0]["evidence_class"] == "estimated"

    again = _import(
        client,
        "codecarbon-csv",
        CODECARBON,
        "emissions.csv",
        host="node-1",
        container_id="ctr-1",
        service="checkout",
    )
    assert again.json()["inserted"] == 0
    assert again.json()["duplicates_skipped"] == 2

    stored = client.get("/api/v1/measurements?source=codecarbon").json()
    assert stored["total"] == 2
    item = stored["measurements"][0]
    assert item["raw_reference"]["source_file"] == "emissions.csv"
    assert item["hardware"]["tracking_mode"] == "machine"


def test_import_powerjoular_requires_identity_and_keeps_measured_class(client):
    rejected = _import(client, "powerjoular-csv", POWERJOULAR, "power.csv")
    assert rejected.status_code == 422
    assert "identity" in rejected.json()["detail"]

    ok = _import(client, "powerjoular-csv", POWERJOULAR, "power.csv", host="node-1", container_id="ctr-pj")
    assert ok.status_code == 200
    body = ok.json()
    assert body["inserted"] == 2
    assert body["evidence_classes"] == ["measured"]
    stored = client.get("/api/v1/measurements?source=powerjoular").json()
    assert stored["total"] == 2
    assert all(m["measurement_type"] == "power" for m in stored["measurements"])


def test_import_kepler_snapshot_without_identity_flags(client):
    ok = _import(client, "kepler-prometheus", KEPLER, "kepler.txt")
    assert ok.status_code == 200
    body = ok.json()
    assert body["inserted"] == 1
    assert body["evidence_classes"] == ["measured"]
    preview = body["preview"][0]
    assert preview["target"]["container_id"] == "ctr-1"
    assert preview["target"]["host_name"] == "node-a"
    assert preview["value"] == pytest.approx(3600.0)
    assert preview["normalized_unit"] == "J"


def test_import_scaphandre_snapshot_keeps_evidence_split(client):
    snapshot = (
        'scaph_host_energy_microjoules{value_source="powercap_rapl_psys"} 1000000 1772366400000\n'
        'scaph_host_energy_microjoules{value_source="powercap_rapl_psys"} 4000000 1772366410000\n'
        'scaph_process_power_consumption_microwatts{pid="42",exe="/srv/app",'
        'cmdline="/srv/app --token=synthetic-api-value"} 6000000 1772366400000\n'
        'scaph_process_power_consumption_microwatts{pid="42",exe="/srv/app",'
        'cmdline="/srv/app --token=synthetic-api-value"} 7000000 1772366410000\n'
    )
    ok = _import(client, "scaphandre-prometheus", snapshot, "scaphandre.txt", host="node-s")
    assert ok.status_code == 200
    body = ok.json()
    assert body["inserted"] == 2
    assert body["evidence_classes"] == ["estimated", "measured"]
    stored = client.get("/api/v1/measurements?source=scaphandre").json()
    assert stored["total"] == 2
    by_type = {m["measurement_type"]: m for m in stored["measurements"]}
    assert by_type["energy"]["evidence_class"] == "measured"
    assert by_type["energy"]["normalized_value"] == pytest.approx(3.0)
    assert by_type["energy"]["target"]["host_name"] == "node-s"
    assert by_type["power"]["evidence_class"] == "estimated"
    assert by_type["power"]["target"]["process_pid"] == 42
    assert by_type["power"]["target"]["host_name"] == "node-s"
    assert "synthetic-api-value" not in json.dumps(stored)

    # A raw scrape with no timestamps is refused with an explanation, not given invented times.
    untimestamped = 'scaph_host_energy_microjoules{value_source="powercap_rapl_psys"} 4000000\n'
    refused = _import(client, "scaphandre-prometheus", untimestamped, "raw.txt", host="node-s")
    assert refused.status_code == 422
    assert "timestamp" in refused.json()["detail"].lower()


def test_import_scaphandre_json_export_keeps_evidence_split(client):
    report = {
        "host": {"consumption": 40_000_000.0, "timestamp": 1772366400.0, "components": {"disks": []}},
        "consumers": [
            {
                "exe": "/srv/app",
                "cmdline": "/srv/app --token=synthetic-json-value",
                "pid": 42,
                "resources_usage": None,
                "consumption": 6_000_000.0,
                "timestamp": 1772366400.0,
                "container": {"id": "ctr-1", "name": "/app", "runtime": "runc", "scheduler": "docker"},
            }
        ],
        "sockets": [],
    }
    second = json.loads(json.dumps(report))
    second["host"]["consumption"] = 42_000_000.0
    second["host"]["timestamp"] = 1772366410.0
    second["consumers"][0]["consumption"] = 7_000_000.0
    second["consumers"][0]["timestamp"] = 1772366410.0
    payload = json.dumps([report, second])
    # The existing metric form field forwards to the JSON adapter: first process-only power.
    process_only = _import(
        client,
        "scaphandre-json",
        payload,
        "scaphandre_export.json",
        host="node-j",
        metric="scaph_process_power_consumption_microwatts",
    )
    assert process_only.status_code == 200
    assert process_only.json()["inserted"] == 1
    assert process_only.json()["evidence_classes"] == ["estimated"]
    # Then the full export: the already stored process window is skipped, the host window is added.
    full = _import(client, "scaphandre-json", payload, "scaphandre_export.json", host="node-j")
    assert full.status_code == 200
    assert full.json()["inserted"] == 1
    assert full.json()["duplicates_skipped"] == 1
    assert full.json()["evidence_classes"] == ["estimated", "measured"]
    stored = client.get("/api/v1/measurements?source=scaphandre").json()
    assert stored["total"] == 2
    power = stored["measurements"]
    assert {m["target"]["host_name"] for m in power} == {"node-j"}
    assert {m["evidence_class"] for m in power} == {"estimated", "measured"}
    assert "synthetic-json-value" not in json.dumps(stored)
    bad = _import(client, "scaphandre-json", "[{", "scaphandre_export.json", host="node-j")
    assert bad.status_code == 422
    assert "not valid JSON" in bad.json()["detail"]


def test_import_errors(client):
    unknown = _import(client, "not-an-adapter", CODECARBON, "x.csv", host="h")
    assert unknown.status_code == 422
    assert "unknown or non-import adapter" in unknown.json()["detail"]
    bad_content = _import(client, "kepler-prometheus", "nothing here\n", "x.txt")
    assert bad_content.status_code == 422
    not_utf8 = _import(client, "powerjoular-csv", b"\xff\xfe\x00", "x.csv", host="h")
    assert not_utf8.status_code == 422
    assert "UTF-8" in not_utf8.json()["detail"]
    planned = _import(client, "spanergy", "data", "x.txt", host="h")
    assert planned.status_code == 422


def test_import_enforces_max_bytes(client, monkeypatch):
    from tracecarbon.api import app as app_module

    monkeypatch.setattr(app_module, "MAX_IMPORT_BYTES", 256)
    too_big = _import(
        client, "codecarbon-csv", CODECARBON, "emissions.csv", host="node-1", container_id="ctr-1"
    )
    assert too_big.status_code == 413
    assert "file exceeds 256 bytes" in too_big.json()["detail"]
    # Nothing was stored by the rejected upload.
    assert client.get("/api/v1/measurements").json()["total"] == 0
    # A payload within the limit still works when it is a valid snapshot.
    small = (
        '{"observations":[{"source":"s","measurement_type":"energy","value":1,"unit":"J",'
        '"period_start":"2026-03-01T12:00:00Z","period_end":"2026-03-01T12:00:10Z",'
        '"method":"synthetic_fixture","direct_measurement":false}]}'
    )
    assert len(small.encode("utf-8")) <= 256
    accepted = _import(client, "generic-json", small, "small.json")
    assert accepted.status_code == 200
    assert accepted.json()["inserted"] == 1


# ---------------------------------------------------------------------------
# OTLP receiver
# ---------------------------------------------------------------------------


def test_otlp_protobuf_ingestion_and_trace_detail(client):
    response = client.post(
        "/v1/traces", content=_otlp_proto(), headers={"content-type": "application/x-protobuf"}
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-protobuf")

    traces = client.get("/api/v1/traces").json()
    assert traces["total"] == 1
    trace_id = traces["traces"][0]["trace_id"]
    assert trace_id == "aa" * 16
    detail = client.get(f"/api/v1/traces/{trace_id}").json()
    assert detail["span_count"] == 1
    span = detail["spans"][0]["span"]
    assert span["service_name"] == "checkout"
    assert span["resource"]["container_id"] == "ctr-ingested"
    assert span["attributes"] == {"http.request.method": "POST"}
    assert detail["spans"][0]["correlation"]["status"] == "unmatched"
    assert client.get("/api/v1/services").json()["services"][0]["service_name"] == "checkout"


def test_otlp_gzip_ingestion_and_receiver_limits(client, monkeypatch):
    from tracecarbon.api import app as app_module

    payload = gzip.compress(_otlp_proto("ee"))
    response = client.post(
        "/v1/traces",
        content=payload,
        headers={"content-type": "application/x-protobuf", "content-encoding": "gzip"},
    )
    assert response.status_code == 200
    assert client.get(f"/api/v1/traces/{'ee' * 16}").json()["span_count"] == 1

    unsupported = client.post(
        "/v1/traces",
        content=payload,
        headers={"content-type": "application/x-protobuf", "content-encoding": "br"},
    )
    assert unsupported.status_code == 400
    assert "unsupported content encoding" in unsupported.json()["detail"]

    monkeypatch.setattr(app_module, "MAX_OTLP_BODY_BYTES", 100)
    # Compressed request bodies over the cap are refused before decoding.
    too_large = client.post(
        "/v1/traces", content=b"x" * 101, headers={"content-type": "application/x-protobuf"}
    )
    assert too_large.status_code == 413
    assert "exceeds 100 bytes" in too_large.json()["detail"]
    # A gzip bomb below the compressed cap but above the decoded cap is rejected.
    bomb = client.post(
        "/v1/traces",
        content=gzip.compress(b"x" * 5000),
        headers={"content-type": "application/x-protobuf", "content-encoding": "gzip"},
    )
    assert bomb.status_code == 400
    assert "decompressed OTLP request exceeds 100 bytes" in bomb.json()["detail"]


def test_otlp_json_ingestion_and_duplicate_span_is_idempotent(client):
    body = json.loads(
        '{"resourceSpans":[{"resource":{"attributes":[{"key":"service.name","value":{"stringValue":"billing"}}]},'
        '"scopeSpans":[{"spans":[{"traceId":"' + "bb" * 16 + '","spanId":"' + "cd" * 8 + '","name":"job",'
        '"startTimeUnixNano":"1772366400000000000","endTimeUnixNano":"1772366401000000000"}]}]}]}'
    )
    response = client.post("/v1/traces", json=body)
    assert response.status_code == 200
    assert response.json() == {"partialSuccess": {}}
    assert client.post("/v1/traces", json=body).status_code == 200
    assert client.get("/api/v1/health").json()["storage"]["spans"] == 1
    trace = client.get(f"/api/v1/traces/{'bb' * 16}").json()
    assert trace["root"]["service_name"] == "billing"
    assert trace["root"]["duration_ms"] == pytest.approx(1000.0)


def test_redaction_settings_are_configurable_by_environment(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    from tracecarbon.api import create_app

    # Extra redaction terms are literal (the "." must not act as a regex wildcard) and
    # extra span allow-list keys extend the default list from the environment.
    monkeypatch.setenv("TRACECARBON_REDACT_PATTERNS", "customer, a.b")
    monkeypatch.setenv(
        "TRACECARBON_EXTRA_SPAN_ATTRIBUTES", "custom.tenant, custom.axb, custom.a.b, custom.mixed"
    )
    app = create_app(str(tmp_path / "redact.db"))
    attrs = [
        {"key": "custom.tenant", "value": {"stringValue": "team-a"}},
        {"key": "custom.customer_ref", "value": {"stringValue": "c-1"}},
        {"key": "custom.axb", "value": {"stringValue": "kept"}},
        {"key": "custom.a.b", "value": {"stringValue": "dropped"}},
        {"key": "custom.mixed", "value": {"stringValue": "kept"}},
        {"key": "user.email", "value": {"stringValue": "a@b.c"}},
        {"key": "http.request.method", "value": {"stringValue": "POST"}},
    ]
    body = {
        "resourceSpans": [
            {
                "resource": {"attributes": [{"key": "service.name", "value": {"stringValue": "billing"}}]},
                "scopeSpans": [
                    {
                        "spans": [
                            {
                                "traceId": "cc" * 16,
                                "spanId": "ce" * 8,
                                "name": "job",
                                "startTimeUnixNano": "1772366400000000000",
                                "endTimeUnixNano": "1772366401000000000",
                                "attributes": attrs,
                            }
                        ]
                    }
                ],
            }
        ]
    }
    with TestClient(app) as c:
        assert c.post("/v1/traces", json=body).status_code == 200
        trace = c.get(f"/api/v1/traces/{'cc' * 16}").json()
    assert len(trace["spans"]) == 1
    assert trace["spans"][0]["span"]["attributes"] == {
        "custom.tenant": "team-a",
        "custom.axb": "kept",
        "custom.mixed": "kept",
        "http.request.method": "POST",
    }


def test_otlp_rejects_malformed_payloads(client):
    bad_proto = client.post(
        "/v1/traces", content=b"\xff\xff\xff", headers={"content-type": "application/x-protobuf"}
    )
    assert bad_proto.status_code == 400
    bad_json = client.post("/v1/traces", content=b"{nope", headers={"content-type": "application/json"})
    assert bad_json.status_code == 400
    bad_type = client.post("/v1/traces", content=b"hi", headers={"content-type": "text/plain"})
    assert bad_type.status_code == 400


def test_end_to_end_import_otlp_then_allocate(client):
    """The core journey: ingest a trace and a matching source, allocate, build an SCI draft."""
    assert (
        client.post(
            "/v1/traces", content=_otlp_proto("cc"), headers={"content-type": "application/x-protobuf"}
        ).status_code
        == 200
    )
    # Kepler counter spans 12:00:00 -> 12:00:10 for container ctr-1 on node-a; align the span inside it.
    kepler = (
        'kepler_container_cpu_joules_total{container_id="ctr-1",zone="package"} 1000 1772366400000\n'
        'kepler_container_cpu_joules_total{container_id="ctr-1",zone="package"} 4600 1772366410000\n'
    )
    assert _import(client, "kepler-prometheus", kepler, "k.txt").status_code == 200
    # The ingested span is container ctr-ingested/host node-ingested -> must NOT match ctr-1.
    run = client.post("/api/v1/allocations/run", json={}).json()["run"]
    assert run["spans_allocated"] == 0
    assert run["unattributed_joules_total"] == pytest.approx(3600.0)

    # Now ingest an observation whose explicit identity matches the span's resource.
    import json as _json

    payload = _json.dumps(
        {
            "observations": [
                {
                    "source": "generic.test",
                    "measurement_type": "energy",
                    "value": 100.0,
                    "unit": "J",
                    "period_start": "2026-03-01T12:00:00Z",
                    "period_end": "2026-03-01T12:00:10Z",
                    "target": {"container_id": "ctr-ingested", "host_name": "node-ingested"},
                    "direct_measurement": True,
                    "method": "measured_hardware_counter",
                }
            ]
        }
    )
    assert _import(client, "generic-json", payload, "g.json").status_code == 200
    run2 = client.post("/api/v1/allocations/run", json={}).json()["run"]
    assert run2["allocated_joules_total"] == pytest.approx(10.0)  # 100 J over 10 s, span is 1 s
    assert run2["spans_allocated"] == 1
    assert run2["unattributed_joules_total"] == pytest.approx(3690.0)  # 3600 J (unmatched ctr-1) + 90 J
    assert run2["matched_observation_joules"] == pytest.approx(3700.0)
    summary = client.get("/api/v1/allocations/summary?service=checkout").json()
    assert summary["allocated_joules"] == pytest.approx(10.0)
    report = client.post(
        "/api/v1/sci/calculate",
        json={
            **SCI_BODY,
            "energy": {
                "value": summary["allocated_kwh"],
                "unit": "kWh",
                "source": f"tracecarbon allocation {summary['run_ids'][0]}",
                "evidence_class": "allocated",
            },
            "embodied": None,
        },
    ).json()
    assert report["status"] == "incomplete"
    assert any("allocated share" in w for w in report["warnings"])

    # Trace detail now shows the allocation.
    detail = client.get(f"/api/v1/traces/{'cc' * 16}").json()
    assert detail["spans"][0]["correlation"]["status"] == "correlated"
    assert detail["spans"][0]["allocated_joules"] == pytest.approx(10.0)


def test_export_traces_api_filters_ordering_and_validation(client, seeded_client):
    import csv as _csv

    empty_resp = client.get("/api/v1/export/traces")
    assert empty_resp.status_code == 200
    assert empty_resp.headers["content-type"] == "text/csv; charset=utf-8"
    assert empty_resp.headers["content-disposition"] == 'attachment; filename="tracecarbon-traces.csv"'
    empty_rows = list(_csv.DictReader(io.StringIO(empty_resp.text)))
    assert empty_rows == []

    all_json = seeded_client.get("/api/v1/traces?limit=200&order=asc").json()
    csv_asc = seeded_client.get("/api/v1/export/traces?order=asc")
    assert csv_asc.status_code == 200
    rows_asc = list(_csv.DictReader(io.StringIO(csv_asc.text)))
    assert len(rows_asc) == all_json["total"] > len(all_json["traces"])
    assert [r["trace_id"] for r in rows_asc[: len(all_json["traces"])]] == [
        t["trace_id"] for t in all_json["traces"]
    ]

    err_rows = list(
        _csv.DictReader(io.StringIO(seeded_client.get("/api/v1/export/traces?status=error").text))
    )
    assert err_rows and all(r["status"] == "error" and int(r["error_count"]) > 0 for r in err_rows)

    billing_rows = list(
        _csv.DictReader(io.StringIO(seeded_client.get("/api/v1/export/traces?service=billing").text))
    )
    assert billing_rows and all("billing" in json.loads(r["services"]) for r in billing_rows)

    assert client.get("/api/v1/export/traces?status=weird").status_code == 422
    assert client.get("/api/v1/export/traces?order=sideways").status_code == 422
    assert client.get("/api/v1/export/traces?start=not-a-date").status_code == 422
    assert (
        client.get("/api/v1/export/traces?start=2026-03-01T12:00:00Z&end=2026-03-01T11:00:00Z").status_code
        == 422
    )
