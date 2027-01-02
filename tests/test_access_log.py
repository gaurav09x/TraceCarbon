from __future__ import annotations

import json
import logging
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tracecarbon.api import create_app
from tracecarbon.api.access_log import (
    ACCESS_LOG_ENV_VAR,
    REQUEST_ID_HEADER,
    AccessLogConfigurationError,
    format_access_line,
    resolve_access_log_mode,
    resolve_request_id,
)

TOKEN = "test-token-0123456789-abcdefghijklmnopqrstuvwxyz"


def _access_records(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [r.getMessage() for r in caplog.records if r.name == "tracecarbon.access"]


def test_resolve_access_log_mode_defaults_and_rejects_unknown(monkeypatch):
    monkeypatch.delenv(ACCESS_LOG_ENV_VAR, raising=False)
    assert resolve_access_log_mode() == "off"
    assert resolve_access_log_mode("") == "off"
    assert resolve_access_log_mode(" JSON ") == "json"
    assert resolve_access_log_mode("text") == "text"
    monkeypatch.setenv(ACCESS_LOG_ENV_VAR, "xml")
    with pytest.raises(AccessLogConfigurationError, match=ACCESS_LOG_ENV_VAR):
        resolve_access_log_mode()
    monkeypatch.delenv(ACCESS_LOG_ENV_VAR)


def test_resolve_request_id_accepts_safe_values_and_generates_otherwise():
    assert resolve_request_id("req-abc_1.2") == "req-abc_1.2"
    assert resolve_request_id("  spaced-id  ") == "spaced-id"
    assert re.fullmatch(r"[0-9a-f]{32}", resolve_request_id(None))
    assert re.fullmatch(r"[0-9a-f]{32}", resolve_request_id(""))
    assert re.fullmatch(r"[0-9a-f]{32}", resolve_request_id("has space"))
    assert re.fullmatch(r"[0-9a-f]{32}", resolve_request_id("line\nbreak"))
    assert re.fullmatch(r"[0-9a-f]{32}", resolve_request_id("x" * 65))


def test_format_access_line_escapes_control_characters_and_supports_json():
    text = format_access_line(
        "text",
        request_id="req-1",
        method="GET",
        path="/api/\nbad",
        status_code=200,
        duration_ms=1.2345,
        client=None,
    )
    assert "\n" not in text
    assert "path=/api/\\x0abad" in text
    assert "client=-" in text
    assert "duration_ms=1.23" in text

    payload = json.loads(
        format_access_line(
            "json",
            request_id="req-2",
            method="POST",
            path="/api/v1/import",
            status_code=422,
            duration_ms=9.876,
            client="127.0.0.1",
        )
    )
    assert payload == {
        "event": "http_request",
        "request_id": "req-2",
        "method": "POST",
        "path": "/api/v1/import",
        "status": 422,
        "duration_ms": 9.88,
        "client": "127.0.0.1",
    }


def test_app_emits_json_access_log_with_request_id_and_no_query_string(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.INFO, logger="tracecarbon.access")
    app = create_app(str(tmp_path / "access.db"), access_log_mode="json")
    with TestClient(app) as client:
        response = client.get(
            "/api/v1/health?token=secret-value",
            headers={REQUEST_ID_HEADER: "trace-abc_1.2"},
        )
        assert response.status_code == 200
        assert response.headers[REQUEST_ID_HEADER] == "trace-abc_1.2"
        assert response.headers["X-Content-Type-Options"] == "nosniff"

        generated = client.get("/api/v1/health", headers={REQUEST_ID_HEADER: "bad\r\nvalue"})
        assert generated.status_code == 200
        generated_id = generated.headers[REQUEST_ID_HEADER]
        assert re.fullmatch(r"[0-9a-f]{32}", generated_id)

    lines = _access_records(caplog)
    assert len(lines) == 2
    assert all("secret-value" not in line for line in lines)
    first = json.loads(lines[0])
    assert first["event"] == "http_request"
    assert first["request_id"] == "trace-abc_1.2"
    assert first["method"] == "GET"
    assert first["path"] == "/api/v1/health"
    assert first["status"] == 200
    assert first["duration_ms"] >= 0
    assert first["client"]
    assert json.loads(lines[1])["request_id"] == generated_id


def test_app_text_access_log_records_auth_failure_without_token(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.INFO, logger="tracecarbon.access")
    app = create_app(
        str(tmp_path / "access-auth.db"),
        api_token=TOKEN,
        access_log_mode="text",
    )
    with TestClient(app) as client:
        response = client.get("/api/v1/health")
        assert response.status_code == 401
        assert re.fullmatch(r"[0-9a-f]{32}", response.headers[REQUEST_ID_HEADER])

    lines = _access_records(caplog)
    assert len(lines) == 1
    assert "status=401" in lines[0]
    assert "path=/api/v1/health" in lines[0]
    assert TOKEN not in lines[0]


def test_access_log_off_by_default_and_reads_environment_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
):
    caplog.set_level(logging.INFO, logger="tracecarbon.access")
    monkeypatch.delenv(ACCESS_LOG_ENV_VAR, raising=False)
    app = create_app(str(tmp_path / "access-off.db"))
    assert app.state.access_log_mode == "off"
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200
    assert _access_records(caplog) == []

    monkeypatch.setenv(ACCESS_LOG_ENV_VAR, "JSON")
    app = create_app(str(tmp_path / "access-env.db"))
    assert app.state.access_log_mode == "json"
    with TestClient(app) as client:
        assert client.get("/api/v1/health").status_code == 200
    lines = _access_records(caplog)
    assert len(lines) == 1
    assert json.loads(lines[0])["path"] == "/api/v1/health"


def test_invalid_access_log_mode_fails_at_startup(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    db_path = tmp_path / "never.db"
    with pytest.raises(ValueError, match=ACCESS_LOG_ENV_VAR):
        create_app(str(db_path), access_log_mode="xml")
    assert not db_path.exists()

    monkeypatch.setenv(ACCESS_LOG_ENV_VAR, "bogus")
    with pytest.raises(ValueError, match=ACCESS_LOG_ENV_VAR):
        create_app(str(db_path))
    assert not db_path.exists()


def test_access_log_records_unhandled_errors_as_500(tmp_path: Path, caplog: pytest.LogCaptureFixture):
    caplog.set_level(logging.INFO, logger="tracecarbon.access")
    app = create_app(str(tmp_path / "access-error.db"), access_log_mode="json")

    @app.get("/api/v1/boom")
    def boom() -> dict[str, str]:
        raise RuntimeError("boom")

    with TestClient(app, raise_server_exceptions=False) as client:
        response = client.get("/api/v1/boom")
        assert response.status_code == 500

    lines = _access_records(caplog)
    assert len(lines) == 1
    payload = json.loads(lines[0])
    assert payload["status"] == 500
    assert payload["path"] == "/api/v1/boom"
