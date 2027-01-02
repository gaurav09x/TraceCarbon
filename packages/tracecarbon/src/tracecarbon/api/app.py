"""FastAPI application for TraceCarbon.

Routes are versioned under ``/api/v1`` except the OTLP receiver ``/v1/traces`` which follows
the OpenTelemetry protocol path convention.
"""

from __future__ import annotations

import logging
import os
import re
import time
from collections.abc import Iterator
from datetime import datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.openapi.utils import get_openapi
from fastapi.responses import JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceResponse
from pydantic import BaseModel, Field, field_validator, model_validator

from .. import SCHEMA_VERSION, __version__
from ..adapters import AdapterError
from ..fetch import (
    DEFAULT_KEPLER_METRIC,
    DEFAULT_KEPLER_ZONE,
    DEFAULT_SCAPHANDRE_METRIC,
    DEFAULT_TIMEOUT_SECONDS,
    MAX_TIMEOUT_SECONDS,
    FetchPolicy,
    FetchRequestError,
    FetchUpstreamError,
    fetch_kepler_snapshot,
    fetch_scaphandre_snapshot,
)
from ..otlp import DEFAULT_SPAN_ATTRIBUTE_ALLOWLIST, OtlpParseError, RedactionPolicy, parse_otlp_request
from ..schemas import (
    ALLOCATION_POLICY_ID,
    MeasurementObservation,
    SCICalculationRequest,
    ensure_utc,
)
from ..sci import report_to_markdown
from ..service import (
    AllocationRunNotFound,
    adapters_payload,
    allocation_by_service,
    allocation_policies_payload,
    allocation_run_detail,
    allocation_summary,
    correlation_summary,
    create_sci_report,
    export_allocation_runs_csv,
    export_allocations_csv,
    export_observations_csv,
    export_traces_csv,
    export_unattributed_csv,
    import_kepler_fetch,
    import_scaphandre_fetch,
    import_text,
    list_services,
    list_traces,
    make_identity_options,
    observation_correlation,
    observation_coverage,
    overview,
    run_allocation,
    storage_status,
    trace_detail,
)
from ..storage import Database
from .access_log import (
    ACCESS_LOGGER_NAME,
    REQUEST_ID_HEADER,
    AccessLogConfigurationError,
    format_access_line,
    resolve_access_log_mode,
    resolve_request_id,
)
from .auth import AuthConfigurationError, bearer_credential, resolve_api_token, token_matches


def _int_env(name: str, default: int) -> int:
    try:
        value = int(os.environ.get(name, str(default)))
    except ValueError:
        return default
    return value if value > 0 else default


def _list_env(name: str) -> list[str]:
    raw = os.environ.get(name, "")
    return [part.strip() for part in raw.split(",") if part.strip()]


# Imported snapshots are text (CSV/JSON/Prometheus). 25 MB holds very large Prometheus
# snapshots without allowing unbounded memory use.
MAX_IMPORT_BYTES = _int_env("TRACECARBON_MAX_IMPORT_BYTES", 25 * 1024 * 1024)
# Decoded OTLP request bodies (after gzip, if used) share the same 25 MB bound.
MAX_OTLP_BODY_BYTES = _int_env("TRACECARBON_MAX_OTLP_BYTES", 25 * 1024 * 1024)


async def _read_body_limited(request: Request, limit: int) -> bytes:
    """Read a request body without buffering more than ``limit`` bytes."""
    chunks: list[bytes] = []
    total = 0
    async for chunk in request.stream():
        total += len(chunk)
        if total > limit:
            raise HTTPException(status_code=413, detail=f"request body exceeds {limit} bytes")
        chunks.append(chunk)
    return b"".join(chunks)


API_DESCRIPTION = f"""
TraceCarbon API (schema {SCHEMA_VERSION}).

Five categories of data are kept distinct throughout:

* **observations** - raw measurements or estimates as reported by a source (with evidence class)
* **spans** - OpenTelemetry traces received over OTLP/HTTP (protobuf or JSON, optional gzip)
* **allocations** - shares of observation energy attributed by a documented policy
* **SCI reports** - derived calculations over explicitly declared inputs
* **correlation** - derived on demand, never stored as evidence

Synthetic demo data is always labelled ``evidence_class = "synthetic"``.

When the server is started with ``TRACECARBON_API_TOKEN`` set, every request under
``/api/`` and ``/v1/`` must send ``Authorization: Bearer <token>``. ``/docs``,
``/redoc``, ``/openapi.json`` and the bundled static UI files stay public. The bundled
UI asks for the token in its sidebar (kept for that browser tab only) and sends it as
``Authorization: Bearer`` on its own API calls; other clients must send the same header.
""".strip()


CSV_MEDIA_TYPE = "text/csv; charset=utf-8"
CSV_RESPONSE_DOC: dict[int | str, dict[str, Any]] = {
    200: {"content": {"text/csv": {"schema": {"type": "string"}}}}
}


def _csv_response(text: str, filename: str) -> Response:
    return Response(
        content=text,
        media_type=CSV_MEDIA_TYPE,
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


# ---------------------------------------------------------------------------
# request / response models used by the API
# ---------------------------------------------------------------------------


class AllocationRunRequest(BaseModel):
    window_start: datetime | None = None
    window_end: datetime | None = None
    policy: str = ALLOCATION_POLICY_ID

    @field_validator("window_start", "window_end")
    @classmethod
    def _utc(cls, v: datetime | None) -> datetime | None:
        return ensure_utc(v) if v is not None else None


class KeplerFetchRequest(BaseModel):
    """Request body for fetching a Kepler counter from a Prometheus-compatible endpoint."""

    url: str = Field(min_length=1, max_length=2048)
    start: datetime
    end: datetime
    step: str = Field(min_length=1, max_length=32)
    metric: str = Field(default=DEFAULT_KEPLER_METRIC, min_length=1, max_length=256)
    zone: str = Field(default=DEFAULT_KEPLER_ZONE, min_length=1, max_length=256)
    timeout_seconds: float = Field(default=DEFAULT_TIMEOUT_SECONDS, gt=0, le=MAX_TIMEOUT_SECONDS)
    host: str | None = None
    host_id: str | None = None
    container_id: str | None = None
    container_name: str | None = None
    pod: str | None = None
    namespace: str | None = None
    service: str | None = None
    process_pid: int | None = None
    source_version: str | None = None

    @field_validator("start", "end")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        return ensure_utc(v)

    @model_validator(mode="after")
    def _check_window(self) -> KeplerFetchRequest:
        if self.end <= self.start:
            raise ValueError("end must be later than start")
        return self


class ScaphandreFetchRequest(BaseModel):
    """Request body for fetching one Scaphandre metric from a Prometheus-compatible endpoint."""

    url: str = Field(min_length=1, max_length=2048)
    start: datetime
    end: datetime
    step: str = Field(min_length=1, max_length=32)
    metric: str = Field(default=DEFAULT_SCAPHANDRE_METRIC, min_length=1, max_length=256)
    timeout_seconds: float = Field(default=DEFAULT_TIMEOUT_SECONDS, gt=0, le=MAX_TIMEOUT_SECONDS)
    host: str | None = None
    host_id: str | None = None
    container_id: str | None = None
    container_name: str | None = None
    pod: str | None = None
    namespace: str | None = None
    service: str | None = None
    process_pid: int | None = None
    source_version: str | None = None

    @field_validator("start", "end")
    @classmethod
    def _utc(cls, v: datetime) -> datetime:
        return ensure_utc(v)

    @model_validator(mode="after")
    def _check_window(self) -> ScaphandreFetchRequest:
        if self.end <= self.start:
            raise ValueError("end must be later than start")
        return self


class Message(BaseModel):
    detail: str


# ---------------------------------------------------------------------------
# dependencies
# ---------------------------------------------------------------------------


def _db_path(request: Request) -> str:
    return request.app.state.db_path


def get_db(request: Request) -> Iterator[Database]:
    db = Database(_db_path(request))
    try:
        db.migrate()
        yield db
    finally:
        db.close()


DbDep = Annotated[Database, Depends(get_db)]


def _parse_dt(value: str | None, name: str) -> datetime | None:
    if value is None or value == "":
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=f"{name} must be an ISO-8601 datetime") from exc
    return ensure_utc(dt)


def parse_window(
    start: Annotated[str | None, Query(description="ISO-8601 lower bound (inclusive)")] = None,
    end: Annotated[str | None, Query(description="ISO-8601 upper bound (inclusive)")] = None,
) -> tuple[datetime | None, datetime | None]:
    return _parse_dt(start, "start"), _parse_dt(end, "end")


WindowDep = Annotated[tuple[datetime | None, datetime | None], Depends(parse_window)]


# ---------------------------------------------------------------------------
# app factory
# ---------------------------------------------------------------------------


def _is_protected_path(path: str) -> bool:
    """API and OTLP paths require the bearer token when authentication is enabled."""

    return path == "/api" or path.startswith("/api/") or path == "/v1" or path.startswith("/v1/")


def _security_headers_for(response: Response, path: str) -> None:
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("X-Frame-Options", "DENY")
    if path == "/api" or path.startswith("/api/") or path == "/v1" or path.startswith("/v1/"):
        response.headers.setdefault("Cache-Control", "no-store")
    # Swagger/ReDoc load their assets from a CDN, so they are exempt. The bundled UI and
    # API responses are strictly same-origin. Inline styles are required by React's
    # style attributes; scripts are never inline.
    if not path.startswith(("/docs", "/redoc", "/openapi.json")):
        response.headers.setdefault(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
            "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
            "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
        )


def create_app(
    db_path: str | None = None,
    *,
    web_dir: str | Path | None = None,
    store_all_attributes: bool | None = None,
    extra_sensitive_patterns: list[str] | None = None,
    extra_span_attributes: list[str] | None = None,
    api_token: str | None = None,
    access_log_mode: str | None = None,
    fetch_policy: FetchPolicy | None = None,
) -> FastAPI:
    # Validate before creating any database or serving anything: a malformed token is a
    # startup error rather than a silently unusable or weak deployment.
    try:
        resolved_token = resolve_api_token(api_token)
    except AuthConfigurationError as exc:
        raise ValueError(str(exc)) from exc
    try:
        resolved_access_log_mode = resolve_access_log_mode(access_log_mode)
    except AccessLogConfigurationError as exc:
        raise ValueError(str(exc)) from exc
    resolved_fetch_policy = fetch_policy if fetch_policy is not None else FetchPolicy.from_env()
    app = FastAPI(
        title="TraceCarbon API",
        version=__version__,
        description=API_DESCRIPTION,
        license_info={"name": "Apache-2.0"},
    )
    app.state.db_path = db_path or os.environ.get("TRACECARBON_DB", "data/tracecarbon.db")
    # None means authentication is disabled (the local-first default). Never log or expose
    # the token itself.
    app.state.api_token = resolved_token
    app.state.access_log_mode = resolved_access_log_mode
    app.state.fetch_policy = resolved_fetch_policy
    if store_all_attributes is None:
        store_all_attributes = os.environ.get("TRACECARBON_STORE_ALL_ATTRIBUTES", "").lower() in (
            "1",
            "true",
            "yes",
        )
    if extra_sensitive_patterns is None:
        extra_sensitive_patterns = _list_env("TRACECARBON_REDACT_PATTERNS")
    if extra_span_attributes is None:
        extra_span_attributes = _list_env("TRACECARBON_EXTRA_SPAN_ATTRIBUTES")
    # Extra redaction terms are matched as literal, case-insensitive key substrings (escaped),
    # so an operator-supplied value can never become a pathological regular expression.
    span_allowlist = DEFAULT_SPAN_ATTRIBUTE_ALLOWLIST | frozenset(k.lower() for k in extra_span_attributes)
    app.state.redaction = RedactionPolicy(
        allowlist=span_allowlist,
        store_all_attributes=store_all_attributes,
        extra_sensitive_patterns=[re.escape(p) for p in extra_sensitive_patterns],
    )
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    # Ensure the schema exists at startup so /health is meaningful immediately.
    boot = Database(app.state.db_path)
    boot.migrate()
    boot.close()

    access_logger = logging.getLogger(ACCESS_LOGGER_NAME)

    def _emit_access_log(request: Request, status_code: int, started: float, request_id: str) -> None:
        if resolved_access_log_mode == "off":
            return
        client = request.client.host if request.client else None
        line = format_access_line(
            resolved_access_log_mode,
            request_id=request_id,
            method=request.method,
            path=request.url.path,
            status_code=status_code,
            duration_ms=(time.perf_counter() - started) * 1000.0,
            client=client,
        )
        access_logger.log(logging.INFO, line)

    @app.middleware("http")
    async def security_headers(request: Request, call_next: Any) -> Response:
        started = time.perf_counter()
        request_id = resolve_request_id(request.headers.get(REQUEST_ID_HEADER))
        request.state.request_id = request_id
        response: Response
        if (
            resolved_token is not None
            and _is_protected_path(request.url.path)
            and not token_matches(bearer_credential(request.headers.get("authorization")), resolved_token)
        ):
            # Reject before routing or reading any request body. The same response is used
            # for a missing, malformed or wrong credential so nothing about the token leaks.
            response = JSONResponse(
                status_code=401,
                content={"detail": "authentication required"},
                headers={"WWW-Authenticate": 'Bearer realm="TraceCarbon"'},
            )
        else:
            try:
                response = await call_next(request)
            except Exception:
                _emit_access_log(request, 500, started, request_id)
                raise
        response.headers.setdefault(REQUEST_ID_HEADER, request_id)
        _security_headers_for(response, request.url.path)
        _emit_access_log(request, response.status_code, started, request_id)
        return response

    if resolved_token is not None:

        def custom_openapi() -> dict[str, Any]:
            if app.openapi_schema is not None:
                return app.openapi_schema
            schema = get_openapi(
                title=app.title,
                version=app.version,
                description=app.description,
                routes=app.routes,
                license_info=app.license_info,
            )
            schema.setdefault("components", {})["securitySchemes"] = {
                "BearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                    "description": "Shared API token from TRACECARBON_API_TOKEN.",
                }
            }
            # Top-level security applies to every operation in the generated document.
            schema["security"] = [{"BearerAuth": []}]
            app.openapi_schema = schema
            return schema

        app.openapi = custom_openapi  # type: ignore[method-assign]

    # ------------------------------------------------------------------ health / meta
    @app.get("/api/v1/health", tags=["meta"], summary="Liveness and storage status")
    def health(db: DbDep) -> dict[str, Any]:
        return {
            "status": "ok",
            "version": __version__,
            "schema_version": SCHEMA_VERSION,
            "api_version": "v1",
            "storage": storage_status(db),
        }

    @app.get("/api/v1/adapters", tags=["meta"], summary="Measurement source integrations and their status")
    def adapters() -> dict[str, Any]:
        items = adapters_payload()
        return {
            "adapters": items,
            "available": [a["id"] for a in items if a["status"] == "available"],
            "planned": [a["id"] for a in items if a["status"] == "planned"],
        }

    @app.get("/api/v1/overview", tags=["overview"], summary="Aggregated evidence overview")
    def get_overview(db: DbDep) -> dict[str, Any]:
        return overview(db)

    # ------------------------------------------------------------------ services / traces
    @app.get("/api/v1/services", tags=["traces"], summary="Services seen in stored spans")
    def get_services(db: DbDep, window: WindowDep) -> dict[str, Any]:
        start, end = window
        items = list_services(db, start=start, end=end)
        return {"services": items, "total": len(items)}

    @app.get("/api/v1/traces", tags=["traces"], summary="Trace summaries (paginated)")
    def get_traces(
        db: DbDep,
        window: WindowDep,
        service: str | None = None,
        status: Annotated[str | None, Query(pattern="^(ok|error)$")] = None,
        search: Annotated[str | None, Query(max_length=120)] = None,
        order: Annotated[str, Query(pattern="^(asc|desc)$")] = "desc",
        limit: Annotated[int, Query(ge=1, le=200)] = 25,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, Any]:
        start, end = window
        items, total = list_traces(
            db,
            service=service or None,
            status=status,
            search=search or None,
            start=start,
            end=end,
            order=order,
            limit=limit,
            offset=offset,
        )
        return {"traces": items, "total": total, "limit": limit, "offset": offset}

    @app.get(
        "/api/v1/traces/{trace_id}", tags=["traces"], summary="Trace detail with correlation and allocations"
    )
    def get_trace(db: DbDep, trace_id: str) -> dict[str, Any]:
        detail = trace_detail(db, trace_id)
        if detail is None:
            raise HTTPException(status_code=404, detail=f"trace {trace_id!r} not found")
        return detail

    # ------------------------------------------------------------------ observations
    @app.get("/api/v1/measurements", tags=["measurements"], summary="Stored observations (paginated)")
    def get_measurements(
        db: DbDep,
        source: str | None = None,
        measurement_type: Annotated[
            str | None, Query(pattern="^(energy|power|carbon_emissions|carbon_intensity)$")
        ] = None,
        evidence_class: Annotated[
            str | None, Query(pattern="^(measured|estimated|allocated|synthetic)$")
        ] = None,
        host: str | None = None,
        container_id: str | None = None,
        service: str | None = None,
        window: WindowDep = (None, None),
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, Any]:
        start, end = window
        items, total = db.query_observations(
            source=source or None,
            measurement_type=measurement_type,
            evidence_class=evidence_class,
            host=host or None,
            container_id=container_id or None,
            service=service or None,
            start=start,
            end=end,
            limit=limit,
            offset=offset,
        )
        return {
            "measurements": [o.model_dump(mode="json") for o in items],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    @app.get("/api/v1/measurements/{observation_id}", tags=["measurements"], summary="One observation")
    def get_measurement(db: DbDep, observation_id: str) -> dict[str, Any]:
        obs = db.get_observation(observation_id)
        if obs is None:
            raise HTTPException(status_code=404, detail=f"observation {observation_id!r} not found")
        return _observation_detail(obs, db)

    # ------------------------------------------------------------------ correlation
    @app.get(
        "/api/v1/correlation/summary",
        tags=["correlation"],
        summary="Derived trace-to-measurement correlation summary",
    )
    def get_correlation_summary(db: DbDep, window: WindowDep, service: str | None = None) -> dict[str, Any]:
        start, end = window
        return correlation_summary(db, start=start, end=end, service=service or None)

    # ------------------------------------------------------------------ allocations
    @app.get(
        "/api/v1/allocation-policies",
        tags=["allocations"],
        summary="Registered allocation policies with their parameters and limitations",
    )
    def get_allocation_policies() -> dict[str, Any]:
        return allocation_policies_payload()

    @app.post(
        "/api/v1/allocations/run", tags=["allocations"], summary="Run the allocation policy and store results"
    )
    def post_allocation_run(db: DbDep, body: AllocationRunRequest | None = None) -> dict[str, Any]:
        payload = body or AllocationRunRequest()
        if payload.window_start and payload.window_end and payload.window_end <= payload.window_start:
            raise HTTPException(status_code=422, detail="window_end must be later than window_start")
        try:
            run, records = run_allocation(
                db,
                window_start=payload.window_start,
                window_end=payload.window_end,
                policy=payload.policy,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {
            "run": run.model_dump(mode="json"),
            "records_stored": len(records),
        }

    @app.get("/api/v1/allocations", tags=["allocations"], summary="Stored allocation records (paginated)")
    def get_allocations(
        db: DbDep,
        trace_id: str | None = None,
        service: str | None = None,
        span_id: str | None = None,
        run_id: str | None = None,
        policy: str | None = None,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, Any]:
        items, total = db.query_allocations(
            trace_id=trace_id or None,
            service=service or None,
            span_id=span_id or None,
            run_id=run_id or None,
            policy=policy or None,
            limit=limit,
            offset=offset,
        )
        return {
            "allocations": [a.model_dump(mode="json") for a in items],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    @app.get("/api/v1/allocations/runs", tags=["allocations"], summary="Recent allocation runs")
    def get_allocation_runs(db: DbDep, limit: Annotated[int, Query(ge=1, le=100)] = 20) -> dict[str, Any]:
        runs = db.allocation_runs(limit=limit)
        return {"runs": [r.model_dump(mode="json") for r in runs], "total": len(runs)}

    @app.get(
        "/api/v1/allocations/runs/{run_id}",
        tags=["allocations"],
        summary="One allocation run with its archived per-run shares (read-only)",
    )
    def get_allocation_run(
        db: DbDep,
        run_id: str,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, Any]:
        try:
            return allocation_run_detail(db, run_id, limit=limit, offset=offset)
        except AllocationRunNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

    @app.get(
        "/api/v1/allocations/summary", tags=["allocations"], summary="Allocated energy totals for a scope"
    )
    def get_allocation_summary(
        db: DbDep, trace_id: str | None = None, service: str | None = None, span_id: str | None = None
    ) -> dict[str, Any]:
        return allocation_summary(
            db, trace_id=trace_id or None, service=service or None, span_id=span_id or None
        )

    @app.get(
        "/api/v1/allocations/by-service",
        tags=["allocations"],
        summary="Per-service allocation breakdown across observation windows (read-only)",
    )
    def get_allocations_by_service(
        db: DbDep,
        window: WindowDep,
        service: str | None = None,
        policy: str | None = None,
    ) -> dict[str, Any]:
        start, end = window
        try:
            return allocation_by_service(
                db, start=start, end=end, service=service or None, policy=policy or None
            )
        except ValueError as exc:  # unknown policy or inverted window
            raise HTTPException(status_code=422, detail=str(exc)) from exc

    @app.get("/api/v1/allocations/{allocation_id}", tags=["allocations"], summary="One allocation record")
    def get_allocation(db: DbDep, allocation_id: str) -> dict[str, Any]:
        # Declared after the literal /run, /runs and /summary routes so those are matched first.
        record = db.get_allocation(allocation_id)
        if record is None:
            raise HTTPException(status_code=404, detail=f"allocation {allocation_id!r} not found")
        return record.model_dump(mode="json")

    # ------------------------------------------------------------------ CSV exports (read-only)
    @app.get(
        "/api/v1/export/observations",
        tags=["exports"],
        summary="Export stored observations as deterministic CSV (read-only)",
        responses=CSV_RESPONSE_DOC,
    )
    def export_observations_route(
        db: DbDep,
        window: WindowDep,
        source: str | None = None,
        host: str | None = None,
        container_id: str | None = None,
        service: str | None = None,
        measurement_type: Annotated[
            str | None, Query(pattern="^(energy|power|carbon_emissions|carbon_intensity)$")
        ] = None,
        evidence_class: Annotated[
            str | None, Query(pattern="^(measured|estimated|allocated|synthetic)$")
        ] = None,
    ) -> Response:
        start, end = window
        try:
            text = export_observations_csv(
                db,
                start=start,
                end=end,
                source=source or None,
                host=host or None,
                container_id=container_id or None,
                service=service or None,
                measurement_type=measurement_type or None,
                evidence_class=evidence_class or None,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _csv_response(text, "tracecarbon-observations.csv")

    @app.get(
        "/api/v1/export/allocation-runs",
        tags=["exports"],
        summary="Export allocation run summaries in creation order as CSV (read-only)",
        responses=CSV_RESPONSE_DOC,
    )
    def export_allocation_runs_route(
        db: DbDep,
        window: WindowDep,
        policy: str | None = None,
        run_id: str | None = None,
    ) -> Response:
        """One row per retained run, ordered by created_at then run_id. Window filters
        select overlapping runs and preserve their full totals. Share counts and observation
        evidence classes describe surviving history only. Runs may cover the same inputs.
        """
        start, end = window
        try:
            text = export_allocation_runs_csv(
                db, start=start, end=end, policy=policy or None, run_id=run_id or None
            )
        except AllocationRunNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _csv_response(text, "tracecarbon-allocation-runs.csv")

    @app.get(
        "/api/v1/export/allocations",
        tags=["exports"],
        summary="Export current allocation shares as deterministic CSV (read-only)",
        responses=CSV_RESPONSE_DOC,
    )
    def export_allocations_route(
        db: DbDep,
        window: WindowDep,
        service: str | None = None,
        policy: str | None = None,
        source: str | None = None,
        run_id: str | None = None,
    ) -> Response:
        start, end = window
        try:
            text = export_allocations_csv(
                db,
                start=start,
                end=end,
                service=service or None,
                policy=policy or None,
                source=source or None,
                run_id=run_id or None,
            )
        except AllocationRunNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:  # includes unknown policy and inverted window
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _csv_response(text, "tracecarbon-allocations.csv")

    @app.get(
        "/api/v1/export/unattributed",
        tags=["exports"],
        summary="Export current unattributed energy slices as deterministic CSV (read-only)",
        responses=CSV_RESPONSE_DOC,
    )
    def export_unattributed_route(
        db: DbDep,
        window: WindowDep,
        service: str | None = None,
        policy: str | None = None,
        source: str | None = None,
        run_id: str | None = None,
    ) -> Response:
        start, end = window
        try:
            text = export_unattributed_csv(
                db,
                start=start,
                end=end,
                service=service or None,
                policy=policy or None,
                source=source or None,
                run_id=run_id or None,
            )
        except AllocationRunNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _csv_response(text, "tracecarbon-unattributed.csv")

    @app.get(
        "/api/v1/export/traces",
        tags=["exports"],
        summary="Export stored trace summaries as deterministic CSV (read-only)",
        responses=CSV_RESPONSE_DOC,
    )
    def export_traces_route(
        db: DbDep,
        window: WindowDep,
        service: str | None = None,
        status: Annotated[str | None, Query(pattern="^(ok|error)$")] = None,
        search: Annotated[str | None, Query(max_length=120)] = None,
        order: Annotated[str, Query(pattern="^(asc|desc)$")] = "desc",
    ) -> Response:
        start, end = window
        try:
            text = export_traces_csv(
                db,
                service=service or None,
                status=status or None,
                search=search or None,
                start=start,
                end=end,
                order=order,
            )
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return _csv_response(text, "tracecarbon-traces.csv")

    # ------------------------------------------------------------------ scientific reports
    @app.post(
        "/api/v1/sci/calculate", tags=["sci"], summary="Calculate and store an SCI report", status_code=201
    )
    def post_sci_calculate(db: DbDep, request: SCICalculationRequest) -> dict[str, Any]:
        report = create_sci_report(db, request)
        return report.model_dump(mode="json")

    @app.get("/api/v1/sci/reports", tags=["sci"], summary="Stored SCI reports (paginated)")
    def get_sci_reports(
        db: DbDep,
        limit: Annotated[int, Query(ge=1, le=200)] = 50,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, Any]:
        items, total = db.query_sci_reports(limit=limit, offset=offset)
        return {
            "reports": [r.model_dump(mode="json") for r in items],
            "total": total,
            "limit": limit,
            "offset": offset,
        }

    @app.get("/api/v1/sci/reports/{report_id}", tags=["sci"], summary="One SCI report")
    def get_sci_report(db: DbDep, report_id: str) -> dict[str, Any]:
        report = db.get_sci_report(report_id)
        if report is None:
            raise HTTPException(status_code=404, detail=f"SCI report {report_id!r} not found")
        return report.model_dump(mode="json")

    @app.get("/api/v1/sci/reports/{report_id}/export", tags=["sci"], summary="Export an SCI report")
    def export_sci_report(
        db: DbDep, report_id: str, format: Annotated[str, Query(pattern="^(markdown|json)$")] = "markdown"
    ) -> Response:
        report = db.get_sci_report(report_id)
        if report is None:
            raise HTTPException(status_code=404, detail=f"SCI report {report_id!r} not found")
        if format == "json":
            return JSONResponse(
                content=report.model_dump(mode="json"),
                headers={"Content-Disposition": f'attachment; filename="{report.report_id}.json"'},
            )
        return PlainTextResponse(
            content=report_to_markdown(report),
            media_type="text/markdown; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="{report.report_id}.md"'},
        )

    # ------------------------------------------------------------------ import
    @app.post("/api/v1/import", tags=["measurements"], summary="Import a measurement source snapshot")
    async def post_import(
        db: DbDep,
        adapter: Annotated[str, Form(description="Adapter id, see /api/v1/adapters")],
        file: Annotated[UploadFile, File(description="Snapshot file content")],
        host: Annotated[str | None, Form()] = None,
        host_id: Annotated[str | None, Form()] = None,
        container_id: Annotated[str | None, Form()] = None,
        container_name: Annotated[str | None, Form()] = None,
        pod: Annotated[str | None, Form()] = None,
        namespace: Annotated[str | None, Form()] = None,
        service: Annotated[str | None, Form()] = None,
        process_pid: Annotated[int | None, Form()] = None,
        metric: Annotated[
            str | None, Form(description="Metric name, including a GMT runtime energy metric")
        ] = None,
        zone: Annotated[str | None, Form()] = None,
        source_version: Annotated[str | None, Form()] = None,
        utc_offset: Annotated[
            str | None,
            Form(description="UTC offset for timezone-less source timestamps, e.g. +05:30; default UTC"),
        ] = None,
    ) -> dict[str, Any]:
        raw = await file.read(MAX_IMPORT_BYTES + 1)
        if len(raw) > MAX_IMPORT_BYTES:
            raise HTTPException(status_code=413, detail=f"file exceeds {MAX_IMPORT_BYTES} bytes")
        try:
            text = raw.decode("utf-8-sig")
        except UnicodeDecodeError as exc:
            raise HTTPException(status_code=422, detail="file must be UTF-8 text") from exc
        try:
            options = make_identity_options(
                {
                    "host_name": host,
                    "host_id": host_id,
                    "container_id": container_id,
                    "container_name": container_name,
                    "k8s_pod_name": pod,
                    "k8s_namespace": namespace,
                    "service_name": service,
                    "process_pid": process_pid,
                    "metric": metric,
                    "zone": zone if zone is not None else "package",
                    "source_version": source_version,
                    "source_file": file.filename,
                    "utc_offset": utc_offset,
                }
            )
            result = import_text(db, adapter, text, options=options)
        except AdapterError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return result

    @app.post(
        "/api/v1/fetch/kepler",
        tags=["measurements"],
        summary="Fetch a Kepler counter from a Prometheus-compatible endpoint and import the snapshot",
    )
    def post_fetch_kepler(db: DbDep, payload: KeplerFetchRequest) -> dict[str, Any]:
        options = make_identity_options(
            {
                "host_name": payload.host,
                "host_id": payload.host_id,
                "container_id": payload.container_id,
                "container_name": payload.container_name,
                "k8s_pod_name": payload.pod,
                "k8s_namespace": payload.namespace,
                "service_name": payload.service,
                "process_pid": payload.process_pid,
                "source_version": payload.source_version,
                "metric": payload.metric,
                "zone": payload.zone,
            }
        )
        try:
            fetched = fetch_kepler_snapshot(
                url=payload.url,
                start=payload.start,
                end=payload.end,
                step=payload.step,
                metric=payload.metric,
                zone=payload.zone,
                timeout_seconds=payload.timeout_seconds,
                max_bytes=MAX_IMPORT_BYTES,
                policy=resolved_fetch_policy,
            )
            result = import_kepler_fetch(db, fetched, options=options)
        except FetchRequestError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except FetchUpstreamError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except AdapterError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"fetch": fetched.summary(), "import": result}

    @app.post(
        "/api/v1/fetch/scaphandre",
        tags=["measurements"],
        summary="Fetch one Scaphandre metric from a Prometheus-compatible endpoint and import the snapshot",
    )
    def post_fetch_scaphandre(db: DbDep, payload: ScaphandreFetchRequest) -> dict[str, Any]:
        options = make_identity_options(
            {
                "host_name": payload.host,
                "host_id": payload.host_id,
                "container_id": payload.container_id,
                "container_name": payload.container_name,
                "k8s_pod_name": payload.pod,
                "k8s_namespace": payload.namespace,
                "service_name": payload.service,
                "process_pid": payload.process_pid,
                "source_version": payload.source_version,
                "metric": payload.metric,
            }
        )
        try:
            fetched = fetch_scaphandre_snapshot(
                url=payload.url,
                start=payload.start,
                end=payload.end,
                step=payload.step,
                metric=payload.metric,
                timeout_seconds=payload.timeout_seconds,
                max_bytes=MAX_IMPORT_BYTES,
                policy=resolved_fetch_policy,
            )
            result = import_scaphandre_fetch(db, fetched, options=options)
        except FetchRequestError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        except FetchUpstreamError as exc:
            raise HTTPException(status_code=502, detail=str(exc)) from exc
        except AdapterError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return {"fetch": fetched.summary(), "import": result}

    # ------------------------------------------------------------------ OTLP receiver
    @app.post(
        "/v1/traces", tags=["otlp"], summary="OTLP/HTTP trace receiver (protobuf or JSON, optional gzip)"
    )
    async def otlp_traces(request: Request) -> Response:
        raw = await _read_body_limited(request, MAX_OTLP_BODY_BYTES)
        content_type = request.headers.get("content-type", "")
        content_encoding = request.headers.get("content-encoding", "")
        policy: RedactionPolicy = request.app.state.redaction
        try:
            spans = parse_otlp_request(
                raw,
                content_type,
                policy,
                content_encoding=content_encoding,
                max_bytes=MAX_OTLP_BODY_BYTES,
            )
        except OtlpParseError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        db = Database(app.state.db_path)
        try:
            db.migrate()
            db.insert_spans(spans)
        finally:
            db.close()
        is_json = "json" in content_type.lower() or (not content_type and raw.lstrip()[:1] == b"{")
        if is_json:
            return JSONResponse({"partialSuccess": {}})
        return Response(
            content=ExportTraceServiceResponse().SerializeToString(),
            media_type="application/x-protobuf",
        )

    # ------------------------------------------------------------------ optional static UI
    if web_dir is not None:
        web_path = Path(web_dir)
        if (web_path / "index.html").is_file():
            app.mount("/", StaticFiles(directory=str(web_path), html=True), name="ui")

    return app


def _observation_detail(obs: MeasurementObservation, db: Database) -> dict[str, Any]:
    payload = obs.model_dump(mode="json")
    payload["derived_scalar"] = _derive_scalar(obs)
    payload["coverage"] = observation_coverage(obs, db.all_observations())
    payload["correlation"] = observation_correlation(db, obs)
    return payload


def _derive_scalar(obs: MeasurementObservation) -> dict[str, Any] | None:
    """Show the single derived scalar relevant to allocation, clearly labelled as derived."""
    from ..schemas import MeasurementType

    if obs.measurement_type == MeasurementType.energy:
        return {
            "label": "Window energy",
            "value": obs.normalized_value,
            "unit": "J",
            "derivation": "normalized from reported value/unit (base unit joule)",
        }
    if obs.measurement_type == MeasurementType.power:
        joules = obs.normalized_value * obs.duration_seconds()
        return {
            "label": "Window energy (constant-average-power assumption)",
            "value": joules,
            "unit": "J",
            "derivation": "normalized power (W) × window duration (s)",
        }
    return None
