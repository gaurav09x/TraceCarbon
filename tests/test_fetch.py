from __future__ import annotations

import json
import threading
import time
from datetime import UTC, datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlsplit

import pytest

from tracecarbon.adapters import AdapterError, ImportOptions
from tracecarbon.adapters.kepler import parse_kepler
from tracecarbon.adapters.scaphandre import parse_scaphandre
from tracecarbon.cli import main
from tracecarbon.fetch import (
    DEFAULT_KEPLER_METRIC,
    DEFAULT_SCAPHANDRE_METRIC,
    FetchRequestError,
    FetchUpstreamError,
    build_query,
    build_scaphandre_query,
    fetch_kepler_snapshot,
    fetch_scaphandre_snapshot,
    parse_step_seconds,
    render_prometheus_snapshot,
)
from tracecarbon.service import import_kepler_fetch, import_scaphandre_fetch, import_text
from tracecarbon.storage import Database

START = datetime(2026, 3, 1, 12, 0, 0, tzinfo=UTC)
END = datetime(2026, 3, 1, 12, 0, 30, tzinfo=UTC)


class _QuietThreadingHTTPServer(ThreadingHTTPServer):
    # Wait for handler threads on close so none outlive the test interpreter, and
    # suppress tracebacks from connections the client deliberately abandons.
    daemon_threads = False

    def handle_error(self, request: Any, client_address: Any) -> None:
        pass


class PrometheusStub:
    """Tiny in-process HTTP server that mimics Prometheus /api/v1/query_range."""

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.status = 200
        self.body: bytes = b'{"status":"success","data":{"resultType":"matrix","result":[]}}'
        self.delay = 0.0
        self.redirect: str | None = None
        self.drop_connection = False
        stub = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802
                parsed = urlsplit(self.path)
                stub.requests.append(
                    {
                        "path": self.path,
                        "raw_path": parsed.path,
                        "query": parse_qs(parsed.query),
                    }
                )
                if stub.delay:
                    time.sleep(stub.delay)
                if stub.drop_connection:
                    self.close_connection = True
                    self.connection.close()
                    return
                if stub.redirect:
                    self.send_response(302)
                    self.send_header("Location", stub.redirect)
                    self.end_headers()
                    return
                self.send_response(stub.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(stub.body)))
                self.end_headers()
                self.wfile.write(stub.body)

            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                pass

        self.server = _QuietThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(
            target=self.server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
        )
        self.thread.start()

    @property
    def url(self) -> str:
        host, port = self.server.server_address[:2]
        return f"http://{host}:{port}"

    def set_json(self, payload: dict[str, Any]) -> None:
        self.status = 200
        self.body = json.dumps(payload).encode("utf-8")

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)


@pytest.fixture
def stub():
    server = PrometheusStub()
    yield server
    server.close()


def matrix_payload() -> dict[str, Any]:
    return {
        "status": "success",
        "data": {
            "resultType": "matrix",
            "result": [
                {
                    "metric": {
                        "__name": "kepler_container_cpu_joules_total",
                        "container_id": "ctr-1",
                        "container_name": 'store"front',
                        "node_name": "node-a",
                        "runtime": "containerd",
                        "zone": "package",
                        "note": "a\\b\nc",
                    },
                    "values": [
                        [1772366400, "1000"],
                        [1772366415, "2500"],
                        [1772366430.0, "4000"],
                    ],
                },
                {
                    "metric": {
                        "__name__": "kepler_container_cpu_joules_total",
                        "container_id": "ctr-2",
                        "container_name": "billing",
                        "node_name": "node-a",
                        "runtime": "containerd",
                        "zone": "package",
                    },
                    "values": [
                        [1772366400, "200"],
                        [1772366415, "NaN"],
                        [1772366430, "500"],
                    ],
                },
            ],
        },
    }


def _fetch(stub: PrometheusStub, **overrides: Any) -> Any:
    kwargs: dict[str, Any] = {
        "url": stub.url,
        "start": START,
        "end": END,
        "step": "15s",
    }
    kwargs.update(overrides)
    return fetch_kepler_snapshot(**kwargs)


def _cli_args(
    stub: PrometheusStub, db: Path, *, step: str = "15s", extra: list[str] | None = None
) -> list[str]:
    return [
        "fetch",
        "kepler",
        "--url",
        stub.url,
        "--start",
        "2026-03-01T12:00:00Z",
        "--end",
        "2026-03-01T12:00:30Z",
        "--step",
        step,
        "--db",
        str(db),
        *(extra or []),
    ]


def _api_fetch(client: Any, stub: PrometheusStub, **overrides: Any) -> Any:
    payload: dict[str, Any] = {
        "url": stub.url,
        "start": "2026-03-01T12:00:00Z",
        "end": "2026-03-01T12:00:30Z",
        "step": "15s",
    }
    payload.update(overrides)
    return client.post("/api/v1/fetch/kepler", json=payload)


# ---------------------------------------------------------------------------
# core fetcher
# ---------------------------------------------------------------------------


def test_fetch_kepler_queries_range_and_renders_parser_compatible_snapshot(stub):
    stub.set_json(matrix_payload())
    fetched = _fetch(stub)

    assert len(stub.requests) == 1
    request = stub.requests[0]
    assert request["raw_path"] == "/api/v1/query_range"
    assert request["query"] == {
        "query": ['kepler_container_cpu_joules_total{zone="package"}'],
        "start": ["2026-03-01T12:00:00Z"],
        "end": ["2026-03-01T12:00:30Z"],
        "step": ["15s"],
    }
    assert fetched.query_url == stub.url + request["path"]
    assert fetched.promql == 'kepler_container_cpu_joules_total{zone="package"}'
    assert fetched.metric == DEFAULT_KEPLER_METRIC
    assert fetched.zone == "package"
    assert fetched.step == "15s"
    assert (fetched.series, fetched.samples, fetched.skipped_non_finite) == (2, 5, 1)

    summary = fetched.summary()
    assert summary["query_url"] == fetched.query_url
    assert summary["promql"] == fetched.promql
    assert summary["query_start"] == "2026-03-01T12:00:00Z"
    assert summary["query_end"] == "2026-03-01T12:00:30Z"
    assert summary["query_step"] == "15s"
    assert summary["adapter"] == "kepler-prometheus"
    assert summary["series"] == 2
    assert summary["samples"] == 5
    assert summary["skipped_non_finite"] == 1

    text = fetched.snapshot
    assert text.startswith("# TraceCarbon Prometheus text snapshot\n")
    assert f"# query_url: {fetched.query_url}\n" in text
    assert f"# query: {fetched.promql}\n" in text
    assert "# start: 2026-03-01T12:00:00Z\n# end: 2026-03-01T12:00:30Z\n# step: 15s\n" in text
    assert "# TYPE kepler_container_cpu_joules_total counter\n" in text
    assert "kepler_container_cpu_joules_total{" in text
    assert "1772366400000" in text
    assert "NaN" not in text

    # The existing pure adapter parses the rendered snapshot unchanged.
    observations = parse_kepler(text, ImportOptions(raw_extra=fetched.provenance()))
    assert [o.value for o in observations] == pytest.approx([1500.0, 1500.0, 300.0])
    first = observations[0]
    assert first.source == "kepler"
    assert first.evidence_class.value == "measured"
    assert first.method.value == "measured_hardware_counter"
    assert first.target.container_id == "ctr-1"
    assert first.target.host_name == "node-a"
    # Escaped quotes, backslashes and newlines survive the render/parse round trip.
    assert first.hardware["labels"]["container_name"] == 'store"front'
    assert first.hardware["labels"]["note"] == "a\\b\nc"
    extra = first.raw_reference.extra
    assert extra["query_url"] == fetched.query_url
    assert extra["promql"] == fetched.promql
    assert extra["query_start"] == "2026-03-01T12:00:00Z"
    assert extra["query_end"] == "2026-03-01T12:00:30Z"
    assert extra["query_step"] == "15s"
    assert extra["metric"] == DEFAULT_KEPLER_METRIC
    assert extra["counter_start_joules"] == pytest.approx(1000.0)
    assert extra["counter_end_joules"] == pytest.approx(2500.0)


def test_fetch_kepler_appends_query_range_or_keeps_full_endpoint(stub):
    stub.set_json(matrix_payload())
    _fetch(stub, url=stub.url + "/prometheus")
    assert stub.requests[-1]["raw_path"] == "/prometheus/api/v1/query_range"
    _fetch(stub, url=stub.url + "/api/v1/query_range/")
    assert stub.requests[-1]["raw_path"] == "/api/v1/query_range"


def test_build_query_escapes_zone_and_rejects_bad_metric():
    assert build_query(DEFAULT_KEPLER_METRIC, 'pack"age\\x\n') == (
        'kepler_container_cpu_joules_total{zone="pack\\"age\\\\x\\n"}'
    )
    with pytest.raises(FetchRequestError, match="invalid Prometheus metric name"):
        build_query("bad-metric{", "package")
    with pytest.raises(FetchRequestError, match="zone is required"):
        build_query(DEFAULT_KEPLER_METRIC, "")


@pytest.mark.parametrize(
    ("text", "seconds"),
    [
        ("15s", 15.0),
        ("1m", 60.0),
        ("1h30m", 5400.0),
        ("500ms", 0.5),
        ("2d", 172800.0),
        ("1w", 604800.0),
        ("30", 30.0),
        ("2.5", 2.5),
        (" 10s ", 10.0),
    ],
)
def test_parse_step_seconds_accepts_prometheus_durations(text, seconds):
    assert parse_step_seconds(text) == pytest.approx(seconds)


@pytest.mark.parametrize("text", ["", " ", "0", "-1", "abc", "1m30", "10x", "NaN", "inf", "1e3", "s"])
def test_parse_step_seconds_rejects_invalid_steps(text):
    with pytest.raises(FetchRequestError):
        parse_step_seconds(text)


@pytest.mark.parametrize(
    ("overrides", "match"),
    [
        ({"url": ""}, "url is required"),
        ({"url": "ftp://127.0.0.1:9090"}, "http:// or https://"),
        ({"url": "http://"}, "must include a host"),
        ({"url": "http://user:pass@127.0.0.1:9090"}, "must not contain credentials"),
        ({"url": "http://127.0.0.1:9090/prom?x=1"}, "query string"),
        ({"url": "http://127.0.0.1:9090/#frag"}, "query string"),
        ({"url": "http://127.0.0.1:99999"}, "invalid port"),
        ({"metric": "bad-metric{"}, "invalid Prometheus metric name"),
        ({"zone": ""}, "zone is required"),
        ({"step": "0s"}, "step must be positive"),
        ({"step": "abc"}, "Prometheus duration"),
        ({"step": "1m30"}, "Prometheus duration"),
        ({"step": "1h"}, "larger than the query range"),
        ({"start": END, "end": START}, "end must be later"),
        ({"start": START, "end": START}, "end must be later"),
        ({"timeout_seconds": 0}, "timeout_seconds"),
        ({"timeout_seconds": 61}, "timeout_seconds"),
        ({"timeout_seconds": float("nan")}, "timeout_seconds"),
        ({"max_bytes": 0}, "max_bytes"),
    ],
)
def test_fetch_kepler_rejects_bad_requests_without_network(stub, overrides, match):
    with pytest.raises(FetchRequestError, match=match):
        _fetch(stub, **overrides)
    assert stub.requests == []


def test_fetch_kepler_http_error_includes_status_and_body_snippet(stub):
    stub.status = 500
    stub.body = b"prometheus is overloaded"
    with pytest.raises(FetchUpstreamError, match="HTTP 500") as exc:
        _fetch(stub)
    assert "overloaded" in str(exc.value)


def test_fetch_kepler_query_error_status(stub):
    stub.set_json({"status": "error", "errorType": "bad_data", "error": 'invalid parameter "step"'})
    with pytest.raises(FetchUpstreamError, match="bad_data") as exc:
        _fetch(stub)
    assert "invalid parameter" in str(exc.value)


def test_fetch_kepler_invalid_json_and_non_object(stub):
    stub.body = b"not json"
    with pytest.raises(FetchUpstreamError, match="not valid JSON"):
        _fetch(stub)
    stub.body = b"[]"
    with pytest.raises(FetchUpstreamError, match="must be an object"):
        _fetch(stub)


def test_fetch_kepler_rejects_non_matrix_result(stub):
    stub.set_json({"status": "success", "data": {"resultType": "vector", "result": []}})
    with pytest.raises(FetchUpstreamError, match="matrix"):
        _fetch(stub)
    stub.set_json({"status": "success", "data": {"resultType": "matrix", "result": "no"}})
    with pytest.raises(FetchUpstreamError, match="must be a list"):
        _fetch(stub)
    stub.set_json({"status": "success"})
    with pytest.raises(FetchUpstreamError, match="no data object"):
        _fetch(stub)


def test_fetch_kepler_empty_and_all_non_finite_results_are_refused(stub):
    stub.set_json({"status": "success", "data": {"resultType": "matrix", "result": []}})
    with pytest.raises(FetchRequestError, match="no series"):
        _fetch(stub)
    stub.set_json(
        {
            "status": "success",
            "data": {
                "resultType": "matrix",
                "result": [
                    {
                        "metric": {
                            "__name__": "kepler_container_cpu_joules_total",
                            "container_id": "ctr-x",
                            "zone": "package",
                        },
                        "values": [[1772366400, "NaN"], [1772366415, "+Inf"]],
                    }
                ],
            },
        }
    )
    with pytest.raises(FetchRequestError, match="no finite samples"):
        _fetch(stub)


def test_fetch_kepler_enforces_response_size_cap(stub):
    stub.set_json(matrix_payload())
    with pytest.raises(FetchUpstreamError, match="exceeds 32 bytes"):
        _fetch(stub, max_bytes=32)


def test_fetch_kepler_times_out(stub):
    stub.set_json(matrix_payload())
    stub.delay = 0.4
    with pytest.raises(FetchUpstreamError, match="timed out"):
        _fetch(stub, timeout_seconds=0.15)


def test_fetch_kepler_refuses_redirects(stub):
    stub.redirect = "http://127.0.0.1:1/elsewhere"
    with pytest.raises(FetchUpstreamError, match="redirect"):
        _fetch(stub)
    assert len(stub.requests) == 1


def test_fetch_kepler_reports_unreachable_endpoint(stub):
    stub.drop_connection = True
    with pytest.raises(FetchUpstreamError, match="could not reach"):
        _fetch(stub, timeout_seconds=1)


def test_render_rejects_malformed_matrix_entries():
    with pytest.raises(FetchRequestError, match="invalid Prometheus metric name"):
        render_prometheus_snapshot("bad-name", [])
    cases: list[tuple[Any, str]] = [
        (["not a dict"], "must be an object"),
        ([{"metric": [], "values": []}], "labels must be an object"),
        ([{"metric": {"bad-label": "x"}, "values": []}], "invalid label name"),
        ([{"metric": {"ok": 5}, "values": []}], "must be a string"),
        ([{"metric": {"ok": "v"}, "values": "nope"}], "must be a list"),
        ([{"metric": {"ok": "v"}, "values": [["a", "1"]]}], "timestamp must be a number"),
        ([{"metric": {"ok": "v"}, "values": [[float("nan"), "1"]]}], "timestamp must be finite"),
        ([{"metric": {"ok": "v"}, "values": [[1, "abc"]]}], "not numeric"),
        ([{"metric": {"ok": "v"}, "values": [[1, True]]}], "value must be a string or number"),
        ([{"metric": {"ok": "v"}, "values": [[1]]}], "timestamp, value"),
    ]
    for result, match in cases:
        with pytest.raises(FetchUpstreamError, match=match):
            render_prometheus_snapshot(DEFAULT_KEPLER_METRIC, result)


# ---------------------------------------------------------------------------
# service layer: provenance and idempotency
# ---------------------------------------------------------------------------


def test_import_kepler_fetch_records_provenance_and_is_idempotent(tmp_path, stub):
    stub.set_json(matrix_payload())
    db = Database(tmp_path / "fetch.db")
    db.migrate()
    try:
        fetched = _fetch(stub)
        options = ImportOptions(service_name="checkout", raw_extra={"custom": "kept"})
        first = import_kepler_fetch(db, fetched, options=options, saved_path="snapshot.txt")
        assert first["inserted"] == 3
        assert first["duplicates_skipped"] == 0

        second_fetched = _fetch(stub)
        second = import_kepler_fetch(db, second_fetched, options=options, saved_path="snapshot.txt")
        assert second["inserted"] == 0
        assert second["duplicates_skipped"] == 3

        observations, total = db.query_observations(source="kepler")
        assert total == 3
        observation = observations[0]
        assert observation.target.service_name == "checkout"
        assert observation.raw_reference.source_file == "snapshot.txt"
        extra = observation.raw_reference.extra
        assert extra["custom"] == "kept"
        assert extra["query_url"] == fetched.query_url
        assert extra["promql"] == fetched.promql
        assert extra["query_start"] == "2026-03-01T12:00:00Z"
        assert extra["query_end"] == "2026-03-01T12:00:30Z"
        assert extra["query_step"] == "15s"
        assert extra["metric"] == DEFAULT_KEPLER_METRIC
    finally:
        db.close()


def test_import_kepler_fetch_without_deltas_raises_adapter_error(tmp_path, stub):
    stub.set_json(
        {
            "status": "success",
            "data": {
                "resultType": "matrix",
                "result": [
                    {
                        "metric": {
                            "__name__": DEFAULT_KEPLER_METRIC,
                            "container_id": "ctr-1",
                            "node_name": "node-a",
                            "zone": "package",
                        },
                        "values": [[1772366400, "100"]],
                    }
                ],
            },
        }
    )
    db = Database(tmp_path / "one-sample.db")
    db.migrate()
    try:
        fetched = _fetch(stub)
        with pytest.raises(AdapterError, match="no energy deltas"):
            import_kepler_fetch(db, fetched)
    finally:
        db.close()


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def test_cli_fetch_kepler_imports_saves_snapshot_and_is_idempotent(tmp_path, capsys, stub):
    stub.set_json(matrix_payload())
    db = tmp_path / "cli-fetch.db"
    out = tmp_path / "kepler_snapshot.txt"
    argv = _cli_args(
        stub,
        db,
        extra=["--out", str(out), "--service", "checkout", "--preview"],
    )

    assert main(argv) == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["fetch"]["series"] == 2
    assert payload["fetch"]["samples"] == 5
    assert payload["fetch"]["skipped_non_finite"] == 1
    assert payload["fetch"]["promql"] == 'kepler_container_cpu_joules_total{zone="package"}'
    assert payload["fetch"]["query_url"] == stub.url + stub.requests[0]["path"]
    assert payload["import"]["inserted"] == 3
    assert payload["import"]["duplicates_skipped"] == 0
    assert payload["import"]["adapter"] == "kepler-prometheus"
    assert payload["import"]["preview"][0]["evidence_class"] == "measured"
    assert payload["snapshot_path"] == str(out)

    text = out.read_text(encoding="utf-8")
    assert text.startswith("# TraceCarbon Prometheus text snapshot\n")
    assert "1772366400000" in text
    # The saved snapshot re-imports on its own through the existing adapter.
    db2 = Database(tmp_path / "file.db")
    db2.migrate()
    try:
        reimported = import_text(
            db2, "kepler-prometheus", text, options=ImportOptions(service_name="checkout")
        )
        assert reimported["inserted"] == 3
    finally:
        db2.close()

    # The same fetch again carries identical provenance and is idempotent.
    argv_again = _cli_args(stub, db, extra=["--out", str(out), "--service", "checkout"])
    assert main(argv_again) == 0
    captured = capsys.readouterr()
    again = json.loads(captured.out)
    assert again["import"]["inserted"] == 0
    assert again["import"]["duplicates_skipped"] == 3
    assert "preview" not in again["import"]

    check = Database(db)
    check.migrate()
    try:
        observations, total = check.query_observations(source="kepler")
        assert total == 3
        assert all(o.target.service_name == "checkout" for o in observations)
        extra = observations[0].raw_reference.extra
        assert extra["query_step"] == "15s"
        assert extra["query_url"] == payload["fetch"]["query_url"]
        assert observations[0].raw_reference.source_file == out.name
    finally:
        check.close()


def test_cli_fetch_kepler_no_import_stdout_and_out(tmp_path, capsys, stub):
    stub.set_json(matrix_payload())
    db = tmp_path / "untouched.db"
    base = _cli_args(stub, db, extra=["--no-import"])

    assert main(base) == 0
    captured = capsys.readouterr()
    assert captured.out.startswith("# TraceCarbon Prometheus text snapshot\n")
    assert "kepler_container_cpu_joules_total{" in captured.out
    assert not db.exists()
    assert len(parse_kepler(captured.out, ImportOptions())) == 3

    out = tmp_path / "saved.txt"
    assert main([*base, "--out", str(out)]) == 0
    captured = capsys.readouterr()
    payload = json.loads(captured.out)
    assert payload["imported"] is False
    assert payload["snapshot_path"] == str(out)
    assert payload["fetch"]["query_url"].startswith(stub.url + "/api/v1/query_range?")
    assert out.read_text(encoding="utf-8").startswith("# TraceCarbon Prometheus text snapshot\n")
    assert not db.exists()


def test_cli_fetch_kepler_error_paths(tmp_path, capsys, stub):
    db = tmp_path / "cli-errors.db"

    # Upstream HTTP failure: exit 2 and nothing is stored.
    stub.status = 500
    stub.body = b"boom"
    assert main(_cli_args(stub, db)) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "error:" in captured.err and "HTTP 500" in captured.err
    assert not db.exists()

    # Invalid step is rejected before any request.
    stub.set_json(matrix_payload())
    before = len(stub.requests)
    assert main(_cli_args(stub, db, step="bogus")) == 2
    captured = capsys.readouterr()
    assert "step" in captured.err
    assert len(stub.requests) == before

    # A response with one sample per series fetches but the adapter refuses it.
    stub.set_json(
        {
            "status": "success",
            "data": {
                "resultType": "matrix",
                "result": [
                    {
                        "metric": {
                            "__name__": DEFAULT_KEPLER_METRIC,
                            "container_id": "ctr-1",
                            "node_name": "node-a",
                            "zone": "package",
                        },
                        "values": [[1772366400, "100"]],
                    }
                ],
            },
        }
    )
    assert main(_cli_args(stub, db)) == 2
    captured = capsys.readouterr()
    assert "no energy deltas" in captured.err
    assert main(["status", "--db", str(db)]) == 0
    assert json.loads(capsys.readouterr().out)["observations"] == 0

    # Output write failure is reported before importing.
    stub.set_json(matrix_payload())
    bad_out = tmp_path / "missing-dir" / "snap.txt"
    assert main(_cli_args(stub, db, extra=["--out", str(bad_out)])) == 2
    captured = capsys.readouterr()
    assert "could not write snapshot" in captured.err
    assert main(["status", "--db", str(db)]) == 0
    assert json.loads(capsys.readouterr().out)["observations"] == 0


# ---------------------------------------------------------------------------
# API
# ---------------------------------------------------------------------------


def test_api_fetch_kepler_imports_and_records_provenance(client, stub):
    stub.set_json(matrix_payload())
    response = _api_fetch(client, stub, service="checkout", container_name="checkout-web")
    assert response.status_code == 200
    body = response.json()
    assert body["fetch"]["series"] == 2
    assert body["fetch"]["samples"] == 5
    assert body["fetch"]["query_url"] == stub.url + stub.requests[0]["path"]
    assert body["fetch"]["promql"] == 'kepler_container_cpu_joules_total{zone="package"}'
    assert body["fetch"]["query_step"] == "15s"
    assert body["import"]["inserted"] == 3
    assert body["import"]["evidence_classes"] == ["measured"]

    stored = client.get("/api/v1/measurements?source=kepler").json()
    assert stored["total"] == 3
    item = stored["measurements"][0]
    extra = item["raw_reference"]["extra"]
    assert extra["query_url"] == body["fetch"]["query_url"]
    assert extra["promql"] == body["fetch"]["promql"]
    assert extra["query_start"] == "2026-03-01T12:00:00Z"
    assert extra["query_end"] == "2026-03-01T12:00:30Z"
    assert extra["query_step"] == "15s"
    assert item["target"]["service_name"] == "checkout"
    assert item["target"]["container_name"] == "checkout-web"
    assert item["evidence_class"] == "measured"

    again = _api_fetch(client, stub, service="checkout", container_name="checkout-web")
    assert again.status_code == 200
    assert again.json()["import"]["inserted"] == 0
    assert again.json()["import"]["duplicates_skipped"] == 3
    assert client.get("/api/v1/measurements?source=kepler").json()["total"] == 3


def test_api_fetch_kepler_validation_errors(client, stub):
    bad_step = _api_fetch(client, stub, step="bogus")
    assert bad_step.status_code == 422
    assert "step" in bad_step.json()["detail"]
    assert _api_fetch(client, stub, url="ftp://example.test").status_code == 422
    assert _api_fetch(client, stub, url="http://user:pass@example.test").status_code == 422
    assert _api_fetch(client, stub, end="2026-03-01T11:00:00Z").status_code == 422
    assert _api_fetch(client, stub, start="not-a-date").status_code == 422
    assert _api_fetch(client, stub, timeout_seconds=0).status_code == 422
    assert _api_fetch(client, stub, timeout_seconds=61).status_code == 422
    assert _api_fetch(client, stub, metric="bad metric").status_code == 422
    assert _api_fetch(client, stub, zone="").status_code == 422
    assert stub.requests == []
    assert client.get("/api/v1/measurements").json()["total"] == 0


def test_api_fetch_kepler_upstream_and_parser_errors(client, stub):
    stub.status = 500
    stub.body = b"boom"
    upstream = _api_fetch(client, stub)
    assert upstream.status_code == 502
    assert "HTTP 500" in upstream.json()["detail"]

    stub.set_json({"status": "error", "errorType": "bad_data", "error": "nope"})
    query_error = _api_fetch(client, stub)
    assert query_error.status_code == 502
    assert "bad_data" in query_error.json()["detail"]

    stub.body = b"not json"
    invalid = _api_fetch(client, stub)
    assert invalid.status_code == 502
    assert "not valid JSON" in invalid.json()["detail"]

    # One sample per series is a valid response that the adapter refuses.
    stub.set_json(
        {
            "status": "success",
            "data": {
                "resultType": "matrix",
                "result": [
                    {
                        "metric": {
                            "__name__": DEFAULT_KEPLER_METRIC,
                            "container_id": "ctr-1",
                            "node_name": "node-a",
                            "zone": "package",
                        },
                        "values": [[1772366400, "10"]],
                    }
                ],
            },
        }
    )
    no_deltas = _api_fetch(client, stub)
    assert no_deltas.status_code == 422
    assert "no energy deltas" in no_deltas.json()["detail"]
    assert client.get("/api/v1/measurements").json()["total"] == 0


def test_api_fetch_kepler_timeout_returns_502(client, stub):
    stub.set_json(matrix_payload())
    stub.delay = 0.4
    response = _api_fetch(client, stub, timeout_seconds=0.15)
    assert response.status_code == 502
    assert "timed out" in response.json()["detail"]


def test_api_fetch_kepler_enforces_size_cap(client, stub, monkeypatch):
    from tracecarbon.api import app as app_module

    monkeypatch.setattr(app_module, "MAX_IMPORT_BYTES", 64)
    stub.set_json(matrix_payload())
    response = _api_fetch(client, stub)
    assert response.status_code == 502
    assert "exceeds 64 bytes" in response.json()["detail"]


# ---------------------------------------------------------------------------
# Scaphandre Prometheus fetcher
# ---------------------------------------------------------------------------


def scaphandre_host_power_payload() -> dict[str, Any]:
    return {
        "status": "success",
        "data": {
            "resultType": "matrix",
            "result": [
                {
                    "metric": {
                        "__name__": "scaph_host_power_microwatts",
                        "hostname": "demo-host",
                        "source": "rapl",
                    },
                    "values": [
                        [1772366400, "50000000"],
                        [1772366415, "60000000"],
                        [1772366430, "70000000"],
                    ],
                },
            ],
        },
    }


def scaphandre_host_energy_payload() -> dict[str, Any]:
    return {
        "status": "success",
        "data": {
            "resultType": "matrix",
            "result": [
                {
                    "metric": {"__name__": "scaph_host_energy_microjoules", "hostname": "demo-host"},
                    "values": [
                        [1772366400, "1000000"],
                        [1772366415, "16000000"],
                        [1772366430, "46000000"],
                    ],
                }
            ],
        },
    }


def scaphandre_process_power_payload() -> dict[str, Any]:
    return {
        "status": "success",
        "data": {
            "resultType": "matrix",
            "result": [
                {
                    "metric": {
                        "__name__": "scaph_process_power_consumption_microwatts",
                        "pid": "4321",
                        "exe": "/usr/bin/python3",
                        "cmdline": "python3 -m app --token=secret-value",
                        "container_id": "ctr-1",
                        "container_names": "/storefront",
                        "container_runtime": "containerd",
                        "container_scheduler": "docker",
                    },
                    "values": [
                        [1772366400, "5000000"],
                        [1772366415, "7500000"],
                        [1772366430, "10000000"],
                    ],
                }
            ],
        },
    }


def _scaph_fetch(stub: PrometheusStub, **overrides: Any) -> Any:
    kwargs: dict[str, Any] = {
        "url": stub.url,
        "start": START,
        "end": END,
        "step": "15s",
    }
    kwargs.update(overrides)
    return fetch_scaphandre_snapshot(**kwargs)


def _scaph_cli_args(
    stub: PrometheusStub, db: Path, *, step: str = "15s", extra: list[str] | None = None
) -> list[str]:
    return [
        "fetch",
        "scaphandre",
        "--url",
        stub.url,
        "--start",
        "2026-03-01T12:00:00Z",
        "--end",
        "2026-03-01T12:00:30Z",
        "--step",
        step,
        "--db",
        str(db),
        *(extra or []),
    ]


def _scaph_api_fetch(client: Any, stub: PrometheusStub, **overrides: Any) -> Any:
    payload: dict[str, Any] = {
        "url": stub.url,
        "start": "2026-03-01T12:00:00Z",
        "end": "2026-03-01T12:00:30Z",
        "step": "15s",
    }
    payload.update(overrides)
    return client.post("/api/v1/fetch/scaphandre", json=payload)


def test_fetch_scaphandre_host_power_queries_one_range_and_renders_gauge(stub):
    stub.set_json(scaphandre_host_power_payload())
    fetched = _scaph_fetch(stub)

    assert len(stub.requests) == 1
    request = stub.requests[0]
    assert request["raw_path"] == "/api/v1/query_range"
    assert request["query"] == {
        "query": ["scaph_host_power_microwatts"],
        "start": ["2026-03-01T12:00:00Z"],
        "end": ["2026-03-01T12:00:30Z"],
        "step": ["15s"],
    }
    assert fetched.query_url == stub.url + request["path"]
    assert fetched.promql == "scaph_host_power_microwatts"
    assert fetched.metric == DEFAULT_SCAPHANDRE_METRIC
    assert fetched.metric_type == "gauge"
    assert fetched.step == "15s"
    assert (fetched.series, fetched.samples, fetched.skipped_non_finite) == (1, 3, 0)

    summary = fetched.summary()
    assert summary["adapter"] == "scaphandre-prometheus"
    assert summary["metric"] == "scaph_host_power_microwatts"
    assert summary["metric_type"] == "gauge"
    assert summary["promql"] == "scaph_host_power_microwatts"
    assert summary["query_url"] == fetched.query_url
    assert summary["query_start"] == "2026-03-01T12:00:00Z"
    assert summary["query_end"] == "2026-03-01T12:00:30Z"
    assert summary["query_step"] == "15s"
    assert summary["series"] == 1
    assert summary["samples"] == 3

    text = fetched.snapshot
    assert text.startswith("# TraceCarbon Prometheus text snapshot\n")
    assert f"# query_url: {fetched.query_url}\n" in text
    assert "# query: scaph_host_power_microwatts\n" in text
    assert "# TYPE scaph_host_power_microwatts gauge\n" in text
    assert "# TYPE scaph_host_power_microwatts counter\n" not in text
    assert "1772366400000" in text

    observations = parse_scaphandre(text, ImportOptions(host_name="demo-host"))
    assert [o.value for o in observations] == pytest.approx([50.0, 60.0])
    assert [o.unit for o in observations] == ["W", "W"]
    first = observations[0]
    assert first.adapter == "scaphandre-prometheus"
    assert first.evidence_class.value == "measured"
    assert first.method.value == "measured_platform_telemetry"
    assert first.target.host_name == "demo-host"
    assert first.period_start == datetime(2026, 3, 1, 12, 0, tzinfo=UTC)
    assert first.period_end == datetime(2026, 3, 1, 12, 0, 15, tzinfo=UTC)


def test_fetch_scaphandre_host_energy_uses_counter_type_and_measurable_deltas(stub):
    stub.set_json(scaphandre_host_energy_payload())
    fetched = _scaph_fetch(stub, metric="scaph_host_energy_microjoules")
    assert fetched.metric_type == "counter"
    assert fetched.promql == "scaph_host_energy_microjoules"
    assert len(stub.requests) == 1
    assert "# TYPE scaph_host_energy_microjoules counter\n" in fetched.snapshot

    observations = parse_scaphandre(fetched.snapshot, ImportOptions(host_name="demo-host"))
    assert [o.value for o in observations] == pytest.approx([15.0, 30.0])
    assert [o.unit for o in observations] == ["J", "J"]
    assert observations[0].evidence_class.value == "measured"
    assert observations[0].method.value == "measured_hardware_counter"


def test_fetch_scaphandre_process_power_is_estimated_and_redacts_cmdline(stub):
    stub.set_json(scaphandre_process_power_payload())
    fetched = _scaph_fetch(stub, metric="scaph_process_power_consumption_microwatts")
    assert fetched.metric_type == "gauge"
    assert "# TYPE scaph_process_power_consumption_microwatts gauge\n" in fetched.snapshot
    assert "secret-value" in fetched.snapshot

    observations = parse_scaphandre(fetched.snapshot, ImportOptions())
    assert [o.value for o in observations] == pytest.approx([5.0, 7.5])
    first = observations[0]
    assert first.evidence_class.value == "estimated"
    assert first.method.value == "modeled_estimate"
    assert first.direct_measurement is False
    assert first.target.container_id == "ctr-1"
    assert first.target.container_name == "storefront"
    assert first.target.process_pid == 4321
    assert first.hardware["labels"]["cmdline"] == "[redacted]"  # type: ignore[index]
    assert "secret-value" not in str(first.model_dump())


def test_build_scaphandre_query_and_unsupported_metrics():
    assert build_scaphandre_query("scaph_host_power_microwatts") == "scaph_host_power_microwatts"
    for metric in ("", "bad-metric{", "kepler_container_cpu_joules_total", "scaph_unknown", "all"):
        with pytest.raises(FetchRequestError):
            build_scaphandre_query(metric)


def test_fetch_scaphandre_rejects_bad_requests_without_network(stub):
    cases = [
        {"url": ""},
        {"url": "ftp://127.0.0.1:9090"},
        {"url": "http://127.0.0.1:9090/prom?x=1"},
        {"metric": "scaph_unknown"},
        {"metric": "kepler_container_cpu_joules_total"},
        {"step": "0s"},
        {"step": "1h"},
        {"start": END, "end": START},
        {"timeout_seconds": 0},
        {"timeout_seconds": 61},
        {"max_bytes": 0},
    ]
    for overrides in cases:
        with pytest.raises(FetchRequestError):
            _scaph_fetch(stub, **overrides)
    assert stub.requests == []


def test_fetch_scaphandre_upstream_failures_use_shared_bounded_client(stub):
    stub.status = 503
    stub.body = b"prometheus unavailable"
    with pytest.raises(FetchUpstreamError, match="HTTP 503"):
        _scaph_fetch(stub)

    stub.set_json({"status": "error", "errorType": "bad_data", "error": "invalid query"})
    with pytest.raises(FetchUpstreamError, match="bad_data"):
        _scaph_fetch(stub)

    stub.body = b"not json"
    with pytest.raises(FetchUpstreamError, match="not valid JSON"):
        _scaph_fetch(stub)

    stub.set_json({"status": "success", "data": {"resultType": "vector", "result": []}})
    with pytest.raises(FetchUpstreamError, match="matrix"):
        _scaph_fetch(stub)

    stub.set_json({"status": "success", "data": {"resultType": "matrix", "result": []}})
    with pytest.raises(FetchRequestError, match="no series"):
        _scaph_fetch(stub)

    stub.set_json(
        {
            "status": "success",
            "data": {
                "resultType": "matrix",
                "result": [
                    {
                        "metric": {"__name__": "scaph_host_power_microwatts"},
                        "values": [[1772366400, "NaN"], [1772366415, "+Inf"]],
                    }
                ],
            },
        }
    )
    with pytest.raises(FetchRequestError, match="no finite samples"):
        _scaph_fetch(stub)

    stub.set_json(scaphandre_host_power_payload())
    with pytest.raises(FetchUpstreamError, match="exceeds 32 bytes"):
        _scaph_fetch(stub, max_bytes=32)

    stub.redirect = "http://127.0.0.1:1/elsewhere"
    with pytest.raises(FetchUpstreamError, match="redirect"):
        _scaph_fetch(stub)

    stub.redirect = None
    stub.drop_connection = True
    with pytest.raises(FetchUpstreamError, match="could not reach"):
        _scaph_fetch(stub, timeout_seconds=1)


def test_fetch_scaphandre_times_out(stub):
    stub.set_json(scaphandre_host_power_payload())
    stub.delay = 0.4
    with pytest.raises(FetchUpstreamError, match="timed out"):
        _scaph_fetch(stub, timeout_seconds=0.15)


def test_fetch_scaphandre_requires_host_identity_for_host_series(tmp_path, stub):
    stub.set_json(scaphandre_host_power_payload())
    db = Database(tmp_path / "scaph-identity.db")
    db.migrate()
    try:
        fetched = _scaph_fetch(stub)
        with pytest.raises(AdapterError, match="pass --host"):
            import_scaphandre_fetch(db, fetched)
    finally:
        db.close()


def test_import_scaphandre_fetch_records_provenance_and_is_idempotent(tmp_path, stub):
    stub.set_json(scaphandre_host_energy_payload())
    db = Database(tmp_path / "scaph-fetch.db")
    db.migrate()
    try:
        fetched = _scaph_fetch(stub, metric="scaph_host_energy_microjoules")
        options = ImportOptions(host_name="demo-host", service_name="checkout", raw_extra={"custom": "kept"})
        first = import_scaphandre_fetch(db, fetched, options=options, saved_path="scaph.txt")
        assert first["inserted"] == 2
        assert first["duplicates_skipped"] == 0
        assert first["adapter"] == "scaphandre-prometheus"
        assert first["evidence_classes"] == ["measured"]

        again = import_scaphandre_fetch(
            db,
            _scaph_fetch(stub, metric="scaph_host_energy_microjoules"),
            options=options,
            saved_path="scaph.txt",
        )
        assert again["inserted"] == 0
        assert again["duplicates_skipped"] == 2

        observations, total = db.query_observations(source="scaphandre")
        assert total == 2
        observation = observations[0]
        assert observation.target.host_name == "demo-host"
        assert observation.target.service_name == "checkout"
        assert observation.raw_reference.source_file == "scaph.txt"
        extra = observation.raw_reference.extra
        assert extra["custom"] == "kept"
        assert extra["query_url"] == fetched.query_url
        assert extra["promql"] == "scaph_host_energy_microjoules"
        assert extra["query_start"] == "2026-03-01T12:00:00Z"
        assert extra["query_end"] == "2026-03-01T12:00:30Z"
        assert extra["query_step"] == "15s"
        assert extra["metric"] == "scaph_host_energy_microjoules"
        assert sorted(o.raw_reference.extra["delta_microjoules"] for o in observations) == pytest.approx(
            [15_000_000.0, 30_000_000.0]
        )
    finally:
        db.close()


def test_cli_fetch_scaphandre_imports_saves_and_is_idempotent(tmp_path, capsys, stub):
    stub.set_json(scaphandre_host_power_payload())
    db = tmp_path / "cli-scaph.db"
    out = tmp_path / "scaph_snapshot.txt"
    argv = _scaph_cli_args(
        stub, db, extra=["--host", "demo-host", "--service", "checkout", "--out", str(out), "--preview"]
    )
    assert main(argv) == 0
    payload = json.loads(capsys.readouterr().out)
    assert payload["fetch"]["adapter"] == "scaphandre-prometheus"
    assert payload["fetch"]["metric"] == "scaph_host_power_microwatts"
    assert payload["fetch"]["metric_type"] == "gauge"
    assert payload["fetch"]["promql"] == "scaph_host_power_microwatts"
    assert payload["fetch"]["series"] == 1
    assert payload["fetch"]["samples"] == 3
    assert payload["fetch"]["query_url"] == stub.url + stub.requests[0]["path"]
    assert payload["import"]["adapter"] == "scaphandre-prometheus"
    assert payload["import"]["inserted"] == 2
    assert payload["import"]["evidence_classes"] == ["measured"]
    assert payload["import"]["preview"][0]["evidence_class"] == "measured"
    assert payload["snapshot_path"] == str(out)
    text = out.read_text(encoding="utf-8")
    assert "# TYPE scaph_host_power_microwatts gauge\n" in text
    assert "1772366400000" in text

    db2 = Database(tmp_path / "scaph-file.db")
    db2.migrate()
    try:
        reimported = import_text(
            db2, "scaphandre-prometheus", text, options=ImportOptions(host_name="demo-host")
        )
        assert reimported["inserted"] == 2
    finally:
        db2.close()

    again = main(
        _scaph_cli_args(stub, db, extra=["--host", "demo-host", "--service", "checkout", "--out", str(out)])
    )
    assert again == 0
    again_payload = json.loads(capsys.readouterr().out)
    assert again_payload["import"]["inserted"] == 0
    assert again_payload["import"]["duplicates_skipped"] == 2
    assert "preview" not in again_payload["import"]

    check = Database(db)
    check.migrate()
    try:
        observations, total = check.query_observations(source="scaphandre")
        assert total == 2
        assert all(o.target.host_name == "demo-host" for o in observations)
        assert observations[0].raw_reference.extra["query_step"] == "15s"
        assert observations[0].raw_reference.source_file == out.name
    finally:
        check.close()


def test_cli_fetch_scaphandre_no_import_and_error_paths(tmp_path, capsys, stub):
    stub.set_json(scaphandre_host_power_payload())
    db = tmp_path / "untouched-scaph.db"
    base = _scaph_cli_args(stub, db, extra=["--no-import"])

    assert main(base) == 0
    captured = capsys.readouterr()
    assert captured.out.startswith("# TraceCarbon Prometheus text snapshot\n")
    assert "# TYPE scaph_host_power_microwatts gauge\n" in captured.out
    assert not db.exists()

    out = tmp_path / "saved.txt"
    assert main([*base, "--out", str(out)]) == 0
    saved = json.loads(capsys.readouterr().out)
    assert saved["imported"] is False
    assert saved["snapshot_path"] == str(out)
    assert saved["fetch"]["query_url"].startswith(stub.url + "/api/v1/query_range?")
    assert not db.exists()

    stub.status = 500
    stub.body = b"boom"
    assert main(_scaph_cli_args(stub, db)) == 2
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "error:" in captured.err and "HTTP 500" in captured.err
    assert not db.exists()

    stub.set_json(scaphandre_host_power_payload())
    before = len(stub.requests)
    assert main(_scaph_cli_args(stub, db, extra=["--metric", "scaph_unknown"])) == 2
    assert "unsupported" in capsys.readouterr().err
    assert len(stub.requests) == before
    assert main(_scaph_cli_args(stub, db, step="bogus")) == 2
    assert "step" in capsys.readouterr().err
    assert len(stub.requests) == before

    # Valid fetch without host identity: adapter refuses, nothing stored.
    assert main(_scaph_cli_args(stub, db)) == 2
    assert "pass --host" in capsys.readouterr().err
    assert main(["status", "--db", str(db)]) == 0
    assert json.loads(capsys.readouterr().out)["observations"] == 0

    bad_out = tmp_path / "missing-dir" / "snap.txt"
    assert main(_scaph_cli_args(stub, db, extra=["--host", "demo-host", "--out", str(bad_out)])) == 2
    assert "could not write snapshot" in capsys.readouterr().err
    assert main(["status", "--db", str(db)]) == 0
    assert json.loads(capsys.readouterr().out)["observations"] == 0


def test_api_fetch_scaphandre_imports_and_records_provenance(client, stub):
    stub.set_json(scaphandre_host_power_payload())
    response = _scaph_api_fetch(client, stub, host="demo-host", service="checkout")
    assert response.status_code == 200
    body = response.json()
    assert body["fetch"]["adapter"] == "scaphandre-prometheus"
    assert body["fetch"]["metric"] == "scaph_host_power_microwatts"
    assert body["fetch"]["metric_type"] == "gauge"
    assert body["fetch"]["promql"] == "scaph_host_power_microwatts"
    assert body["fetch"]["series"] == 1
    assert body["fetch"]["samples"] == 3
    assert body["fetch"]["query_url"] == stub.url + stub.requests[0]["path"]
    assert body["fetch"]["query_step"] == "15s"
    assert body["import"]["inserted"] == 2
    assert body["import"]["evidence_classes"] == ["measured"]

    stored = client.get("/api/v1/measurements?source=scaphandre").json()
    assert stored["total"] == 2
    item = stored["measurements"][0]
    extra = item["raw_reference"]["extra"]
    assert extra["query_url"] == body["fetch"]["query_url"]
    assert extra["promql"] == "scaph_host_power_microwatts"
    assert extra["query_start"] == "2026-03-01T12:00:00Z"
    assert extra["query_end"] == "2026-03-01T12:00:30Z"
    assert extra["query_step"] == "15s"
    assert item["target"]["host_name"] == "demo-host"
    assert item["target"]["service_name"] == "checkout"
    assert item["evidence_class"] == "measured"

    again = _scaph_api_fetch(client, stub, host="demo-host", service="checkout")
    assert again.status_code == 200
    assert again.json()["import"]["inserted"] == 0
    assert again.json()["import"]["duplicates_skipped"] == 2
    assert client.get("/api/v1/measurements?source=scaphandre").json()["total"] == 2


def test_api_fetch_scaphandre_process_metric_is_estimated_and_redacted(client, stub):
    stub.set_json(scaphandre_process_power_payload())
    response = _scaph_api_fetch(client, stub, metric="scaph_process_power_consumption_microwatts")
    assert response.status_code == 200
    body = response.json()
    assert body["fetch"]["metric_type"] == "gauge"
    assert body["import"]["evidence_classes"] == ["estimated"]
    stored = client.get("/api/v1/measurements?source=scaphandre").json()
    assert stored["total"] == 2
    assert "secret-value" not in json.dumps(stored)


def test_api_fetch_scaphandre_validation_errors(client, stub):
    assert _scaph_api_fetch(client, stub, step="bogus").status_code == 422
    assert _scaph_api_fetch(client, stub, url="ftp://example.test").status_code == 422
    assert _scaph_api_fetch(client, stub, url="http://user:pass@example.test").status_code == 422
    assert _scaph_api_fetch(client, stub, end="2026-03-01T11:00:00Z").status_code == 422
    assert _scaph_api_fetch(client, stub, start="not-a-date").status_code == 422
    assert _scaph_api_fetch(client, stub, timeout_seconds=0).status_code == 422
    assert _scaph_api_fetch(client, stub, timeout_seconds=61).status_code == 422
    assert _scaph_api_fetch(client, stub, metric="scaph_unknown").status_code == 422
    assert _scaph_api_fetch(client, stub, metric="kepler_container_cpu_joules_total").status_code == 422
    assert stub.requests == []
    assert client.get("/api/v1/measurements").json()["total"] == 0


def test_api_fetch_scaphandre_upstream_timeout_size_and_parser_errors(client, stub, monkeypatch):
    stub.status = 500
    stub.body = b"boom"
    upstream = _scaph_api_fetch(client, stub)
    assert upstream.status_code == 502
    assert "HTTP 500" in upstream.json()["detail"]

    stub.set_json({"status": "error", "errorType": "bad_data", "error": "nope"})
    query_error = _scaph_api_fetch(client, stub)
    assert query_error.status_code == 502
    assert "bad_data" in query_error.json()["detail"]

    stub.body = b"not json"
    invalid = _scaph_api_fetch(client, stub)
    assert invalid.status_code == 502
    assert "not valid JSON" in invalid.json()["detail"]

    # A host series without any identity option is fetched but the adapter refuses it.
    stub.set_json(scaphandre_host_power_payload())
    no_identity = _scaph_api_fetch(client, stub)
    assert no_identity.status_code == 422
    assert "pass --host" in no_identity.json()["detail"]

    # A valid response with a single sample per series produces no windows.
    stub.set_json(
        {
            "status": "success",
            "data": {
                "resultType": "matrix",
                "result": [
                    {
                        "metric": {"__name__": "scaph_host_power_microwatts", "hostname": "demo-host"},
                        "values": [[1772366400, "50000000"]],
                    }
                ],
            },
        }
    )
    no_windows = _scaph_api_fetch(client, stub, host="demo-host")
    assert no_windows.status_code == 422
    assert "no Scaphandre observations" in no_windows.json()["detail"]
    assert client.get("/api/v1/measurements").json()["total"] == 0

    stub.set_json(scaphandre_host_power_payload())
    stub.delay = 0.4
    timed_out = _scaph_api_fetch(client, stub, host="demo-host", timeout_seconds=0.15)
    assert timed_out.status_code == 502
    assert "timed out" in timed_out.json()["detail"]

    from tracecarbon.api import app as app_module

    stub.delay = 0.0
    monkeypatch.setattr(app_module, "MAX_IMPORT_BYTES", 64)
    too_big = _scaph_api_fetch(client, stub, host="demo-host")
    assert too_big.status_code == 502
    assert "exceeds 64 bytes" in too_big.json()["detail"]


# ---------------------------------------------------------------------------
# optional fetch target policy (SSRF controls)
# ---------------------------------------------------------------------------


def test_fetch_policy_from_env_normalises_hosts_and_flag(monkeypatch):
    from tracecarbon.fetch import (
        FETCH_ALLOWED_HOSTS_ENV_VAR,
        FETCH_BLOCK_PRIVATE_ENV_VAR,
        FetchPolicy,
    )

    monkeypatch.setenv(
        FETCH_ALLOWED_HOSTS_ENV_VAR,
        " Prometheus.Internal , 127.0.0.1,,prometheus.internal. ",
    )
    monkeypatch.setenv(FETCH_BLOCK_PRIVATE_ENV_VAR, " YES ")
    policy = FetchPolicy.from_env()
    assert policy.allowed_hosts == ("127.0.0.1", "prometheus.internal")
    assert policy.block_private is True

    monkeypatch.setenv(FETCH_BLOCK_PRIVATE_ENV_VAR, "0")
    monkeypatch.delenv(FETCH_ALLOWED_HOSTS_ENV_VAR)
    default = FetchPolicy.from_env()
    assert default.allowed_hosts == ()
    assert default.block_private is False


def test_fetch_allowed_hosts_blocks_before_network(stub):
    from tracecarbon.fetch import FetchPolicy

    stub.set_json(matrix_payload())
    with pytest.raises(FetchRequestError, match="TRACECARBON_FETCH_ALLOWED_HOSTS"):
        _fetch(stub, policy=FetchPolicy(allowed_hosts=("prometheus.internal",)))
    assert stub.requests == []

    fetched = _fetch(stub, policy=FetchPolicy(allowed_hosts=("127.0.0.1",)))
    assert fetched.samples == 5
    assert len(stub.requests) == 1

    # The clock-label host is normalised (case and trailing dot), and Scaphandre shares
    # the same policy check before any network I/O.
    allowed = FetchPolicy(allowed_hosts=("prometheus.internal",))
    allowed.check_host("PROMETHEUS.INTERNAL.")
    with pytest.raises(FetchRequestError, match="TRACECARBON_FETCH_ALLOWED_HOSTS"):
        fetch_scaphandre_snapshot(
            url=stub.url,
            start=START,
            end=END,
            step="15s",
            policy=FetchPolicy(allowed_hosts=("other.internal",)),
        )
    assert len(stub.requests) == 1


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:9090",
        "http://10.0.0.1:9090",
        "http://172.16.0.1:9090",
        "http://192.168.1.1:9090",
        "http://169.254.169.254",
        "http://100.64.0.1:9090",
        "http://0.0.0.0:9090",
        "http://[::1]:9090",
        "http://[fe80::1]:9090",
    ],
)
def test_block_private_rejects_non_public_literals_without_network(stub, url):
    from tracecarbon.fetch import FetchPolicy

    with pytest.raises(FetchRequestError, match="TRACECARBON_FETCH_BLOCK_PRIVATE"):
        _fetch(stub, url=url, policy=FetchPolicy(block_private=True))
    assert stub.requests == []


def test_block_private_rejects_hostname_with_any_non_public_address(stub, monkeypatch):
    import tracecarbon.fetch as fetch_module
    from tracecarbon.fetch import FetchPolicy

    monkeypatch.setattr(
        fetch_module,
        "_resolve_addresses",
        lambda host, port: ["8.8.8.8", "10.0.0.5"],
    )
    with pytest.raises(FetchRequestError, match="non-public address 10.0.0.5"):
        _fetch(
            stub,
            url="http://prom.example.test:9090",
            policy=FetchPolicy(block_private=True),
        )
    assert stub.requests == []


def test_block_private_reports_dns_resolution_failure(stub, monkeypatch):
    import socket

    import tracecarbon.fetch as fetch_module
    from tracecarbon.fetch import FetchPolicy

    def fail(*args: Any, **kwargs: Any) -> Any:
        raise socket.gaierror("name not known")

    monkeypatch.setattr(fetch_module.socket, "getaddrinfo", fail)
    with pytest.raises(FetchRequestError, match="could not resolve url host"):
        _fetch(
            stub,
            url="http://prom.example.test:9090",
            policy=FetchPolicy(block_private=True),
        )
    assert stub.requests == []


def test_block_private_pins_the_validated_address_for_the_request(stub, monkeypatch):
    import socket
    from urllib.parse import urlsplit

    import tracecarbon.fetch as fetch_module
    from tracecarbon.fetch import FetchPolicy

    stub.set_json(matrix_payload())
    port = urlsplit(stub.url).port
    real_getaddrinfo = socket.getaddrinfo

    def fake_getaddrinfo(host: Any, port_arg: Any, *args: Any, **kwargs: Any) -> Any:
        if host == "prom.example.test":
            return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", port_arg))]
        return real_getaddrinfo(host, port_arg, *args, **kwargs)

    monkeypatch.setattr(fetch_module.socket, "getaddrinfo", fake_getaddrinfo)
    # Allow the loopback stub to act as a public target so the concrete connection path
    # (including DNS pinning) is exercised without any external network access.
    monkeypatch.setattr(fetch_module, "_is_public_address", lambda address: True)
    fetched = _fetch(
        stub,
        url=f"http://prom.example.test:{port}",
        policy=FetchPolicy(block_private=True),
    )
    assert fetched.samples == 5
    assert len(stub.requests) == 1


def test_pinned_https_handler_passes_tls_context(monkeypatch):
    import tracecarbon.fetch as fetch_module

    handler = fetch_module._PinnedHTTPSHandler("203.0.113.10")
    seen: dict[str, Any] = {}

    def fake_do_open(http_class: Any, req: Any, **kwargs: Any) -> Any:
        seen["class"] = http_class
        seen["kwargs"] = kwargs
        return "response"

    monkeypatch.setattr(handler, "do_open", fake_do_open)
    request = fetch_module.Request("https://prom.example.test/api/v1/query_range")
    assert handler.https_open(request) == "response"
    assert seen["kwargs"]["context"] is handler._context
    assert "check_hostname" in seen["kwargs"]


def test_api_fetch_uses_fetch_policy_from_environment(tmp_path, stub, monkeypatch):
    from fastapi.testclient import TestClient

    from tracecarbon.api import create_app

    payload = {
        "url": stub.url,
        "start": "2026-03-01T12:00:00Z",
        "end": "2026-03-01T12:00:30Z",
        "step": "15s",
    }
    monkeypatch.setenv("TRACECARBON_FETCH_BLOCK_PRIVATE", "true")
    monkeypatch.delenv("TRACECARBON_FETCH_ALLOWED_HOSTS", raising=False)
    app = create_app(str(tmp_path / "policy-block.db"))
    with TestClient(app) as client:
        kepler = client.post("/api/v1/fetch/kepler", json=payload)
        assert kepler.status_code == 422
        assert "TRACECARBON_FETCH_BLOCK_PRIVATE" in kepler.json()["detail"]
        scaph = client.post("/api/v1/fetch/scaphandre", json={**payload, "host": "demo-host"})
        assert scaph.status_code == 422
        assert "TRACECARBON_FETCH_BLOCK_PRIVATE" in scaph.json()["detail"]
    assert stub.requests == []

    monkeypatch.delenv("TRACECARBON_FETCH_BLOCK_PRIVATE")
    monkeypatch.setenv("TRACECARBON_FETCH_ALLOWED_HOSTS", "prometheus.internal")
    app = create_app(str(tmp_path / "policy-allow.db"))
    with TestClient(app) as client:
        response = client.post("/api/v1/fetch/kepler", json=payload)
        assert response.status_code == 422
        assert "TRACECARBON_FETCH_ALLOWED_HOSTS" in response.json()["detail"]
    assert stub.requests == []


def test_cli_fetch_respects_fetch_policy_environment(tmp_path, capsys, stub, monkeypatch):
    from tracecarbon.fetch import FETCH_BLOCK_PRIVATE_ENV_VAR

    monkeypatch.setenv(FETCH_BLOCK_PRIVATE_ENV_VAR, "true")
    code = main(_cli_args(stub, tmp_path / "policy.db"))
    captured = capsys.readouterr()
    assert code == 2
    assert FETCH_BLOCK_PRIVATE_ENV_VAR in captured.err
    assert stub.requests == []
    assert not (tmp_path / "policy.db").exists()
