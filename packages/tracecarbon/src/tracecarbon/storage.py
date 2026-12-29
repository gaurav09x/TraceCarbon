"""SQLite persistence with numbered migrations.

SQLite keeps the local-first promise: one file, no server, no cloud dependency. JSON
columns hold versioned pydantic payloads while the hot query fields are real columns
with indexes.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .schemas import (
    AllocationRecord,
    AllocationRun,
    MeasurementObservation,
    SCIReport,
    SpanRecord,
)

MIGRATIONS: list[tuple[int, str, str]] = [
    (
        1,
        "initial schema: spans, observations, allocations, allocation_runs, sci_reports",
        """
        CREATE TABLE IF NOT EXISTS spans (
            span_id TEXT PRIMARY KEY,
            trace_id TEXT NOT NULL,
            parent_span_id TEXT,
            name TEXT NOT NULL,
            kind TEXT NOT NULL,
            service_name TEXT NOT NULL,
            start_time TEXT NOT NULL,
            end_time TEXT NOT NULL,
            duration_ms REAL NOT NULL,
            status_code TEXT NOT NULL,
            attributes TEXT NOT NULL,
            resource_attributes TEXT NOT NULL,
            resource TEXT NOT NULL,
            scope_name TEXT,
            scope_version TEXT,
            ingested_at TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_spans_trace ON spans(trace_id);
        CREATE INDEX IF NOT EXISTS idx_spans_service_start ON spans(service_name, start_time);
        CREATE INDEX IF NOT EXISTS idx_spans_start ON spans(start_time);

        CREATE TABLE IF NOT EXISTS observations (
            observation_id TEXT PRIMARY KEY,
            source TEXT NOT NULL,
            source_version TEXT,
            adapter TEXT NOT NULL,
            measurement_type TEXT NOT NULL,
            value REAL NOT NULL,
            unit TEXT NOT NULL,
            normalized_value REAL NOT NULL,
            normalized_unit TEXT NOT NULL,
            period_start TEXT NOT NULL,
            period_end TEXT NOT NULL,
            sampled_at TEXT,
            direct_measurement INTEGER NOT NULL,
            method TEXT NOT NULL,
            evidence_class TEXT NOT NULL,
            collection_method TEXT NOT NULL,
            target TEXT NOT NULL,
            hardware TEXT NOT NULL,
            quality TEXT NOT NULL,
            raw_reference TEXT NOT NULL,
            created_at TEXT NOT NULL,
            imported_at TEXT NOT NULL,
            payload TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_obs_period ON observations(period_start, period_end);
        CREATE INDEX IF NOT EXISTS idx_obs_source ON observations(source);
        CREATE INDEX IF NOT EXISTS idx_obs_class ON observations(evidence_class);

        CREATE TABLE IF NOT EXISTS allocation_runs (
            run_id TEXT PRIMARY KEY,
            policy TEXT NOT NULL,
            window_start TEXT NOT NULL,
            window_end TEXT NOT NULL,
            created_at TEXT NOT NULL,
            payload TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS allocations (
            allocation_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            policy TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            observation_id TEXT NOT NULL,
            trace_id TEXT NOT NULL,
            span_id TEXT NOT NULL,
            service_name TEXT NOT NULL,
            target_basis TEXT NOT NULL,
            allocated_joules REAL NOT NULL,
            allocated_unit TEXT NOT NULL,
            evidence_class TEXT NOT NULL,
            basis TEXT NOT NULL,
            inputs TEXT NOT NULL,
            quality TEXT NOT NULL,
            assumptions TEXT NOT NULL,
            limitations TEXT NOT NULL,
            engine_version TEXT NOT NULL,
            computed_at TEXT NOT NULL,
            payload TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_alloc_trace ON allocations(trace_id);
        CREATE INDEX IF NOT EXISTS idx_alloc_span ON allocations(span_id);
        CREATE INDEX IF NOT EXISTS idx_alloc_service ON allocations(service_name);
        CREATE INDEX IF NOT EXISTS idx_alloc_run ON allocations(run_id);
        CREATE INDEX IF NOT EXISTS idx_alloc_obs ON allocations(observation_id);

        CREATE TABLE IF NOT EXISTS sci_reports (
            report_id TEXT PRIMARY KEY,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            result_value REAL,
            payload TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_sci_created ON sci_reports(created_at);
        """,
    ),
]


def _iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC).isoformat()


def _iso_now() -> str:
    return datetime.now(UTC).isoformat()


class Database:
    def __init__(self, path: str | Path = "data/tracecarbon.db") -> None:
        self.path = str(path)
        if self.path != ":memory:":
            Path(self.path).parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(self.path, check_same_thread=False)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute("PRAGMA foreign_keys = ON")
        if self.path != ":memory:":
            self.conn.execute("PRAGMA journal_mode = WAL")
            self.conn.execute("PRAGMA synchronous = NORMAL")

    # ------------------------------------------------------------------ lifecycle
    def close(self) -> None:
        self.conn.close()

    def schema_version(self) -> int:
        row = self.conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='schema_migrations'"
        ).fetchone()
        if row is None:
            return 0
        current = self.conn.execute("SELECT COALESCE(MAX(version), 0) AS v FROM schema_migrations").fetchone()
        return int(current["v"])

    def migrate(self) -> list[int]:
        applied_now: list[int] = []
        self.conn.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations (version INTEGER PRIMARY KEY, name TEXT NOT NULL, applied_at TEXT NOT NULL)"
        )
        current = self.schema_version()
        for version, name, sql in MIGRATIONS:
            if version <= current:
                continue
            with self.conn:
                self.conn.executescript(sql)
                self.conn.execute(
                    "INSERT INTO schema_migrations(version, name, applied_at) VALUES (?, ?, ?)",
                    (version, name, _iso_now()),
                )
            applied_now.append(version)
        return applied_now

    # ------------------------------------------------------------------ spans
    def insert_spans(self, spans: Iterable[SpanRecord]) -> int:
        inserted = 0
        before = self.conn.total_changes
        with self.conn:
            for s in spans:
                self.conn.execute(
                    """
                    INSERT OR IGNORE INTO spans(
                        span_id, trace_id, parent_span_id, name, kind, service_name, start_time, end_time,
                        duration_ms, status_code, attributes, resource_attributes, resource, scope_name,
                        scope_version, ingested_at
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        s.span_id,
                        s.trace_id,
                        s.parent_span_id,
                        s.name,
                        s.kind,
                        s.service_name,
                        _iso(s.start_time),
                        _iso(s.end_time),
                        s.duration_ms,
                        s.status_code,
                        json.dumps(s.attributes, default=str),
                        json.dumps(s.resource_attributes, default=str),
                        s.resource.model_dump_json(exclude_none=True),
                        s.scope_name,
                        s.scope_version,
                        _iso(s.ingested_at),
                    ),
                )
        inserted = self.conn.total_changes - before
        return inserted

    @staticmethod
    def _row_to_span(row: sqlite3.Row) -> SpanRecord:
        return SpanRecord(
            span_id=row["span_id"],
            trace_id=row["trace_id"],
            parent_span_id=row["parent_span_id"],
            name=row["name"],
            kind=row["kind"],
            service_name=row["service_name"],
            start_time=datetime.fromisoformat(row["start_time"]),
            end_time=datetime.fromisoformat(row["end_time"]),
            duration_ms=row["duration_ms"],
            status_code=row["status_code"],
            attributes=json.loads(row["attributes"]),
            resource_attributes=json.loads(row["resource_attributes"]),
            resource=json.loads(row["resource"]),
            scope_name=row["scope_name"],
            scope_version=row["scope_version"],
            ingested_at=datetime.fromisoformat(row["ingested_at"]),
        )

    def all_spans(
        self, *, service_name: str | None = None, start: datetime | None = None, end: datetime | None = None
    ) -> list[SpanRecord]:
        clauses: list[str] = []
        params: list[Any] = []
        if service_name:
            clauses.append("service_name = ?")
            params.append(service_name)
        if start:
            clauses.append("end_time > ?")
            params.append(_iso(start))
        if end:
            clauses.append("start_time < ?")
            params.append(_iso(end))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"SELECT * FROM spans {where} ORDER BY start_time, span_id", params
        ).fetchall()
        return [self._row_to_span(r) for r in rows]

    def trace_spans(self, trace_id: str) -> list[SpanRecord]:
        rows = self.conn.execute(
            "SELECT * FROM spans WHERE trace_id = ? ORDER BY start_time, span_id", (trace_id,)
        ).fetchall()
        return [self._row_to_span(r) for r in rows]

    def count_spans(self) -> int:
        return int(self.conn.execute("SELECT COUNT(*) AS c FROM spans").fetchone()["c"])

    # ------------------------------------------------------------------ observations
    def insert_observations(self, observations: Iterable[MeasurementObservation]) -> tuple[int, int]:
        before = self.conn.total_changes
        items = list(observations)
        with self.conn:
            for o in items:
                self.conn.execute(
                    """
                    INSERT OR IGNORE INTO observations(
                        observation_id, source, source_version, adapter, measurement_type, value, unit,
                        normalized_value, normalized_unit, period_start, period_end, sampled_at,
                        direct_measurement, method, evidence_class, collection_method, target, hardware,
                        quality, raw_reference, created_at, imported_at, payload
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        o.observation_id,
                        o.source,
                        o.source_version,
                        o.adapter,
                        o.measurement_type.value,
                        o.value,
                        o.unit,
                        o.normalized_value,
                        o.normalized_unit,
                        _iso(o.period_start),
                        _iso(o.period_end),
                        _iso(o.sampled_at),
                        1 if o.direct_measurement else 0,
                        o.method.value,
                        (o.evidence_class.value if o.evidence_class else ""),
                        o.collection_method,
                        o.target.model_dump_json(exclude_none=True),
                        json.dumps(o.hardware, default=str),
                        o.quality.model_dump_json(),
                        o.raw_reference.model_dump_json(exclude_none=True),
                        _iso(o.created_at),
                        _iso_now(),
                        o.model_dump_json(),
                    ),
                )
        inserted = self.conn.total_changes - before
        return inserted, len(items) - inserted

    @staticmethod
    def _row_to_obs(row: sqlite3.Row) -> MeasurementObservation:
        return MeasurementObservation.model_validate_json(row["payload"])

    def all_observations(
        self, *, start: datetime | None = None, end: datetime | None = None
    ) -> list[MeasurementObservation]:
        clauses: list[str] = []
        params: list[Any] = []
        if start:
            clauses.append("period_end > ?")
            params.append(_iso(start))
        if end:
            clauses.append("period_start < ?")
            params.append(_iso(end))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"SELECT payload FROM observations {where} ORDER BY period_start, observation_id", params
        )
        return [self._row_to_obs(r) for r in rows.fetchall()]

    def query_observations(
        self,
        *,
        source: str | None = None,
        measurement_type: str | None = None,
        evidence_class: str | None = None,
        host: str | None = None,
        container_id: str | None = None,
        service: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[MeasurementObservation], int]:
        clauses: list[str] = []
        params: list[Any] = []
        if source:
            clauses.append("source = ?")
            params.append(source)
        if measurement_type:
            clauses.append("measurement_type = ?")
            params.append(measurement_type)
        if evidence_class:
            clauses.append("evidence_class = ?")
            params.append(evidence_class)
        if host:
            clauses.append(
                "(json_extract(target, '$.host_name') = ? OR json_extract(target, '$.host_id') = ?)"
            )
            params.extend([host, host])
        if container_id:
            clauses.append("json_extract(target, '$.container_id') = ?")
            params.append(container_id)
        if service:
            clauses.append("json_extract(target, '$.service_name') = ?")
            params.append(service)
        if start:
            clauses.append("period_end > ?")
            params.append(_iso(start))
        if end:
            clauses.append("period_start < ?")
            params.append(_iso(end))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total = int(
            self.conn.execute(f"SELECT COUNT(*) AS c FROM observations {where}", params).fetchone()["c"]
        )
        rows = self.conn.execute(
            f"SELECT payload FROM observations {where} ORDER BY period_start DESC, observation_id LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
        return [self._row_to_obs(r) for r in rows], total

    def get_observation(self, observation_id: str) -> MeasurementObservation | None:
        row = self.conn.execute(
            "SELECT payload FROM observations WHERE observation_id = ?", (observation_id,)
        ).fetchone()
        return self._row_to_obs(row) if row else None

    # ------------------------------------------------------------------ allocations
    def replace_allocations(
        self, observation_ids: list[str], records: list[AllocationRecord], run: AllocationRun
    ) -> None:
        with self.conn:
            if observation_ids:
                placeholders = ",".join("?" * len(observation_ids))
                self.conn.execute(
                    f"DELETE FROM allocations WHERE policy = ? AND observation_id IN ({placeholders})",
                    [run.policy, *observation_ids],
                )
            for r in records:
                self.conn.execute(
                    """
                    INSERT INTO allocations(
                        allocation_id, run_id, policy, policy_version, observation_id, trace_id, span_id,
                        service_name, target_basis, allocated_joules, allocated_unit, evidence_class, basis,
                        inputs, quality, assumptions, limitations, engine_version, computed_at, payload
                    ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        r.allocation_id,
                        r.run_id,
                        r.policy,
                        r.policy_version,
                        r.observation_ids[0],
                        r.trace_id,
                        r.span_id,
                        r.service_name,
                        r.target_basis.value,
                        r.allocated_joules,
                        r.allocated_unit,
                        r.evidence_class.value,
                        r.basis,
                        json.dumps(r.inputs, default=str),
                        r.quality.model_dump_json(),
                        json.dumps(r.assumptions),
                        json.dumps(r.limitations),
                        r.engine_version,
                        _iso(r.computed_at),
                        r.model_dump_json(),
                    ),
                )
            self.conn.execute(
                "INSERT OR REPLACE INTO allocation_runs(run_id, policy, window_start, window_end, created_at, payload) VALUES (?,?,?,?,?,?)",
                (
                    run.run_id,
                    run.policy,
                    _iso(run.window_start),
                    _iso(run.window_end),
                    _iso(run.created_at),
                    run.model_dump_json(),
                ),
            )

    @staticmethod
    def _row_to_allocation(row: sqlite3.Row) -> AllocationRecord:
        return AllocationRecord.model_validate_json(row["payload"])

    def query_allocations(
        self,
        *,
        trace_id: str | None = None,
        span_id: str | None = None,
        service: str | None = None,
        run_id: str | None = None,
        policy: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AllocationRecord], int]:
        clauses: list[str] = []
        params: list[Any] = []
        for col, val in (
            ("trace_id", trace_id),
            ("span_id", span_id),
            ("service_name", service),
            ("run_id", run_id),
            ("policy", policy),
        ):
            if val:
                clauses.append(f"{col} = ?")
                params.append(val)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        total = int(
            self.conn.execute(f"SELECT COUNT(*) AS c FROM allocations {where}", params).fetchone()["c"]
        )
        rows = self.conn.execute(
            f"SELECT payload FROM allocations {where} ORDER BY computed_at DESC, allocation_id LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
        return [self._row_to_allocation(r) for r in rows], total

    def get_allocation(self, allocation_id: str) -> AllocationRecord | None:
        row = self.conn.execute(
            "SELECT payload FROM allocations WHERE allocation_id = ?", (allocation_id,)
        ).fetchone()
        return self._row_to_allocation(row) if row else None

    def allocation_runs(self, limit: int = 20) -> list[AllocationRun]:
        # rowid breaks ties when two runs share a timestamp (clock resolution / fast tests),
        # so the most recently inserted run is always first.
        rows = self.conn.execute(
            "SELECT payload FROM allocation_runs ORDER BY created_at DESC, rowid DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [AllocationRun.model_validate_json(r["payload"]) for r in rows]

    def allocation_totals_by_service(self) -> dict[str, dict[str, float]]:
        rows = self.conn.execute(
            "SELECT service_name, COUNT(*) AS c, COUNT(DISTINCT span_id) AS spans, SUM(allocated_joules) AS j "
            "FROM allocations GROUP BY service_name"
        ).fetchall()
        return {
            r["service_name"]: {
                "allocations": float(r["c"]),
                "spans": float(r["spans"]),
                "joules": float(r["j"] or 0.0),
            }
            for r in rows
        }

    # ------------------------------------------------------------------ SCI reports
    def save_sci_report(self, report: SCIReport) -> None:
        with self.conn:
            self.conn.execute(
                "INSERT OR REPLACE INTO sci_reports(report_id, status, created_at, result_value, payload) VALUES (?,?,?,?,?)",
                (
                    report.report_id,
                    report.status,
                    _iso(report.created_at),
                    report.result.sci_value if report.result else None,
                    report.model_dump_json(),
                ),
            )

    def query_sci_reports(self, limit: int = 50, offset: int = 0) -> tuple[list[SCIReport], int]:
        total = int(self.conn.execute("SELECT COUNT(*) AS c FROM sci_reports").fetchone()["c"])
        rows = self.conn.execute(
            "SELECT payload FROM sci_reports ORDER BY created_at DESC, report_id LIMIT ? OFFSET ?",
            (limit, offset),
        ).fetchall()
        return [SCIReport.model_validate_json(r["payload"]) for r in rows], total

    def get_sci_report(self, report_id: str) -> SCIReport | None:
        row = self.conn.execute(
            "SELECT payload FROM sci_reports WHERE report_id = ?", (report_id,)
        ).fetchone()
        return SCIReport.model_validate_json(row["payload"]) if row else None
