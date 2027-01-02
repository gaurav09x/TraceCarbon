"""SQLite persistence with numbered migrations.

SQLite keeps the local-first promise: one file, no server, no cloud dependency. JSON
columns hold versioned pydantic payloads while the hot query fields are real columns
with indexes.
"""

from __future__ import annotations

import json
import os
import sqlite3
import tempfile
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
    UnattributedSlice,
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
    (
        2,
        "current allocation_unattributed state per observation (backfilled from run history)",
        """
        CREATE TABLE IF NOT EXISTS allocation_unattributed (
            observation_id TEXT PRIMARY KEY,
            run_id TEXT NOT NULL,
            policy TEXT NOT NULL,
            policy_version TEXT NOT NULL,
            service_name TEXT NOT NULL,
            window_start TEXT NOT NULL,
            window_end TEXT NOT NULL,
            joules REAL NOT NULL,
            payload TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS idx_alloc_unattr_run ON allocation_unattributed(run_id);
        CREATE INDEX IF NOT EXISTS idx_alloc_unattr_policy ON allocation_unattributed(policy);
        """,
    ),
    (
        3,
        "append-only per-run allocation share history (backfilled from current shares)",
        """
        CREATE TABLE IF NOT EXISTS allocation_history (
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
        CREATE INDEX IF NOT EXISTS idx_alloc_hist_run ON allocation_history(run_id);
        CREATE INDEX IF NOT EXISTS idx_alloc_hist_obs ON allocation_history(observation_id);
        CREATE INDEX IF NOT EXISTS idx_alloc_hist_trace ON allocation_history(trace_id);
        CREATE INDEX IF NOT EXISTS idx_alloc_hist_span ON allocation_history(span_id);
        CREATE INDEX IF NOT EXISTS idx_alloc_hist_service ON allocation_history(service_name);

        INSERT OR IGNORE INTO allocation_history(
            allocation_id, run_id, policy, policy_version, observation_id, trace_id, span_id,
            service_name, target_basis, allocated_joules, allocated_unit, evidence_class, basis,
            inputs, quality, assumptions, limitations, engine_version, computed_at, payload
        )
        SELECT
            allocation_id, run_id, policy, policy_version, observation_id, trace_id, span_id,
            service_name, target_basis, allocated_joules, allocated_unit, evidence_class, basis,
            inputs, quality, assumptions, limitations, engine_version, computed_at, payload
        FROM allocations;
        """,
    ),
]

ALLOCATION_INSERT_COLUMNS = (
    "allocation_id, run_id, policy, policy_version, observation_id, trace_id, span_id, "
    "service_name, target_basis, allocated_joules, allocated_unit, evidence_class, basis, "
    "inputs, quality, assumptions, limitations, engine_version, computed_at, payload"
)
ALLOCATION_PLACEHOLDERS = ",".join("?" * 20)


def _allocation_values(record: AllocationRecord) -> tuple[Any, ...]:
    return (
        record.allocation_id,
        record.run_id,
        record.policy,
        record.policy_version,
        record.observation_ids[0],
        record.trace_id,
        record.span_id,
        record.service_name,
        record.target_basis.value,
        record.allocated_joules,
        record.allocated_unit,
        record.evidence_class.value,
        record.basis,
        json.dumps(record.inputs, default=str),
        record.quality.model_dump_json(),
        json.dumps(record.assumptions),
        json.dumps(record.limitations),
        record.engine_version,
        _iso(record.computed_at),
        record.model_dump_json(),
    )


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
                if version == 2:
                    self._backfill_current_unattributed()
                self.conn.execute(
                    "INSERT INTO schema_migrations(version, name, applied_at) VALUES (?, ?, ?)",
                    (version, name, _iso_now()),
                )
            applied_now.append(version)
        return applied_now

    def _backfill_current_unattributed(self) -> None:
        """One-time v1 -> v2 backfill of current unattributed slices from stored run history.

        If an observation still has current allocation rows, only the run that produced
        those rows may contribute its unattributed slice. An observation with no current
        rows takes the slice from the most recent run that recorded one.
        """
        current_run: dict[str, str] = {}
        for row in self.conn.execute("SELECT DISTINCT observation_id, run_id FROM allocations").fetchall():
            current_run.setdefault(row["observation_id"], row["run_id"])
        current_unattr: dict[str, tuple[str, str, str, str]] = {}
        runs = self.conn.execute(
            "SELECT run_id, policy, payload FROM allocation_runs ORDER BY created_at ASC, rowid ASC"
        ).fetchall()
        for row in runs:
            run = AllocationRun.model_validate_json(row["payload"])
            for u in run.unattributed:
                if u.joules <= 0:
                    continue
                expected_run = current_run.get(u.observation_id)
                if expected_run is not None and expected_run != run.run_id:
                    continue
                current_unattr[u.observation_id] = (
                    row["run_id"],
                    row["policy"],
                    run.policy_version,
                    u.model_dump_json(),
                )
        for obs_id, (run_id, policy, policy_version, payload_json) in current_unattr.items():
            u = UnattributedSlice.model_validate_json(payload_json)
            self.conn.execute(
                """
                INSERT OR REPLACE INTO allocation_unattributed(
                    observation_id, run_id, policy, policy_version, service_name, window_start,
                    window_end, joules, payload
                ) VALUES (?,?,?,?,?,?,?,?,?)
                """,
                (
                    obs_id,
                    run_id,
                    policy,
                    policy_version,
                    u.service_name,
                    _iso(u.start),
                    _iso(u.end),
                    u.joules,
                    payload_json,
                ),
            )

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
        # Replace the current shares for every touched observation regardless of which policy
        # produced them, so one observation never carries shares from two policies that would
        # double count in totals. Allocation runs stay append-only history, and every share
        # produced by a run is also archived in allocation_history (also append-only).
        with self.conn:
            if observation_ids:
                placeholders = ",".join("?" * len(observation_ids))
                self.conn.execute(
                    f"DELETE FROM allocations WHERE observation_id IN ({placeholders})",
                    list(observation_ids),
                )
                self.conn.execute(
                    f"DELETE FROM allocation_unattributed WHERE observation_id IN ({placeholders})",
                    list(observation_ids),
                )
            for r in records:
                values = _allocation_values(r)
                self.conn.execute(
                    f"INSERT INTO allocations({ALLOCATION_INSERT_COLUMNS}) "
                    f"VALUES ({ALLOCATION_PLACEHOLDERS})",
                    values,
                )
                # INSERT OR IGNORE keeps the archive idempotent if the same record objects are
                # written twice; a run always uses fresh allocation ids.
                self.conn.execute(
                    f"INSERT OR IGNORE INTO allocation_history({ALLOCATION_INSERT_COLUMNS}) "
                    f"VALUES ({ALLOCATION_PLACEHOLDERS})",
                    values,
                )
            for u in run.unattributed:
                self.conn.execute(
                    """
                    INSERT OR REPLACE INTO allocation_unattributed(
                        observation_id, run_id, policy, policy_version, service_name, window_start,
                        window_end, joules, payload
                    ) VALUES (?,?,?,?,?,?,?,?,?)
                    """,
                    (
                        u.observation_id,
                        run.run_id,
                        run.policy,
                        run.policy_version,
                        u.service_name,
                        _iso(u.start),
                        _iso(u.end),
                        u.joules,
                        u.model_dump_json(),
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

    def get_allocation_run(self, run_id: str) -> AllocationRun | None:
        row = self.conn.execute("SELECT payload FROM allocation_runs WHERE run_id = ?", (run_id,)).fetchone()
        return AllocationRun.model_validate_json(row["payload"]) if row else None

    def query_allocation_history(
        self,
        *,
        run_id: str,
        service: str | None = None,
        policy: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> tuple[list[AllocationRecord], int]:
        clauses = ["run_id = ?"]
        params: list[Any] = [run_id]
        for col, val in (("service_name", service), ("policy", policy)):
            if val:
                clauses.append(f"{col} = ?")
                params.append(val)
        where = f"WHERE {' AND '.join(clauses)}"
        total = int(
            self.conn.execute(f"SELECT COUNT(*) AS c FROM allocation_history {where}", params).fetchone()["c"]
        )
        rows = self.conn.execute(
            f"SELECT payload FROM allocation_history {where} "
            "ORDER BY observation_id, service_name, span_id, allocation_id LIMIT ? OFFSET ?",
            [*params, limit, offset],
        ).fetchall()
        return [self._row_to_allocation(r) for r in rows], total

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

    # ------------------------------------------------------------------ exports
    def export_observations(
        self,
        *,
        source: str | None = None,
        host: str | None = None,
        container_id: str | None = None,
        service: str | None = None,
        measurement_type: str | None = None,
        evidence_class: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[MeasurementObservation]:
        clauses: list[str] = []
        params: list[Any] = []
        if source:
            clauses.append("source = ?")
            params.append(source)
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
        if measurement_type:
            clauses.append("measurement_type = ?")
            params.append(measurement_type)
        if evidence_class:
            clauses.append("evidence_class = ?")
            params.append(evidence_class)
        if start:
            clauses.append("period_end > ?")
            params.append(_iso(start))
        if end:
            clauses.append("period_start < ?")
            params.append(_iso(end))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            f"SELECT payload FROM observations {where} ORDER BY period_start, observation_id", params
        ).fetchall()
        return [self._row_to_obs(r) for r in rows]

    def _export_allocation_table(
        self,
        table: str,
        *,
        run_id: str | None = None,
        service: str | None = None,
        policy: str | None = None,
        source: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[tuple[AllocationRecord, MeasurementObservation | None]]:
        clauses: list[str] = []
        params: list[Any] = []
        if run_id:
            clauses.append("a.run_id = ?")
            params.append(run_id)
        if service:
            clauses.append("a.service_name = ?")
            params.append(service)
        if policy:
            clauses.append("a.policy = ?")
            params.append(policy)
        if source:
            clauses.append("o.source = ?")
            params.append(source)
        if start:
            clauses.append("o.period_end > ?")
            params.append(_iso(start))
        if end:
            clauses.append("o.period_start < ?")
            params.append(_iso(end))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            "SELECT a.payload AS allocation_payload, o.payload AS observation_payload "
            f"FROM {table} a LEFT JOIN observations o ON o.observation_id = a.observation_id "
            f"{where} "
            "ORDER BY COALESCE(o.period_start, a.computed_at), a.observation_id, a.service_name, "
            "a.span_id, a.allocation_id",
            params,
        ).fetchall()
        out: list[tuple[AllocationRecord, MeasurementObservation | None]] = []
        for row in rows:
            record = AllocationRecord.model_validate_json(row["allocation_payload"])
            obs = (
                MeasurementObservation.model_validate_json(row["observation_payload"])
                if row["observation_payload"] is not None
                else None
            )
            out.append((record, obs))
        return out

    def export_allocations(
        self,
        *,
        service: str | None = None,
        policy: str | None = None,
        source: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[tuple[AllocationRecord, MeasurementObservation | None]]:
        return self._export_allocation_table(
            "allocations",
            service=service,
            policy=policy,
            source=source,
            start=start,
            end=end,
        )

    def export_allocation_runs(
        self,
        *,
        start: datetime | None = None,
        end: datetime | None = None,
        policy: str | None = None,
        run_id: str | None = None,
    ) -> list[tuple[AllocationRun, int, list[str]]]:
        """Return retained runs with their surviving share count and observation evidence classes."""
        clauses: list[str] = []
        params: list[Any] = []
        if start:
            clauses.append("r.window_end > ?")
            params.append(_iso(start))
        if end:
            clauses.append("r.window_start < ?")
            params.append(_iso(end))
        if policy:
            clauses.append("r.policy = ?")
            params.append(policy)
        if run_id:
            clauses.append("r.run_id = ?")
            params.append(run_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        # Start with the run payload so missing or pruned shares never erase a summary.
        # Count only archive rows. Totals always come from the original run.
        rows = self.conn.execute(
            "SELECT r.payload, COUNT(h.allocation_id) AS share_count, "
            "GROUP_CONCAT(DISTINCT NULLIF(o.evidence_class, '')) AS classes "
            "FROM allocation_runs r "
            "LEFT JOIN allocation_history h ON h.run_id = r.run_id "
            "LEFT JOIN observations o ON o.observation_id = h.observation_id "
            f"{where} GROUP BY r.run_id ORDER BY r.created_at, r.run_id",
            params,
        )
        return [
            (
                AllocationRun.model_validate_json(row["payload"]),
                row["share_count"],
                sorted(row["classes"].split(",")) if row["classes"] else [],
            )
            for row in rows
        ]

    def export_allocation_history(
        self,
        *,
        run_id: str,
        service: str | None = None,
        policy: str | None = None,
        source: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[tuple[AllocationRecord, MeasurementObservation | None]]:
        return self._export_allocation_table(
            "allocation_history",
            run_id=run_id,
            service=service,
            policy=policy,
            source=source,
            start=start,
            end=end,
        )

    def export_unattributed(
        self,
        *,
        service: str | None = None,
        policy: str | None = None,
        source: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[dict[str, Any]]:
        clauses: list[str] = []
        params: list[Any] = []
        if service:
            clauses.append("u.service_name = ?")
            params.append(service)
        if policy:
            clauses.append("u.policy = ?")
            params.append(policy)
        if source:
            clauses.append("o.source = ?")
            params.append(source)
        if start:
            clauses.append("u.window_end > ?")
            params.append(_iso(start))
        if end:
            clauses.append("u.window_start < ?")
            params.append(_iso(end))
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = self.conn.execute(
            "SELECT u.observation_id, u.policy, u.policy_version, u.service_name, u.window_start, "
            "u.window_end, u.joules, u.run_id, o.source AS obs_source, "
            "o.measurement_type AS obs_measurement_type, o.evidence_class AS obs_evidence_class "
            "FROM allocation_unattributed u LEFT JOIN observations o ON o.observation_id = u.observation_id "
            f"{where} ORDER BY u.window_start, u.window_end, u.observation_id",
            params,
        ).fetchall()
        return [
            {
                "observation_id": row["observation_id"],
                "window_start": row["window_start"],
                "window_end": row["window_end"],
                "service_name": row["service_name"],
                "policy": row["policy"],
                "policy_version": row["policy_version"],
                "run_id": row["run_id"],
                "unattributed_joules": float(row["joules"]),
                "observation_source": row["obs_source"],
                "observation_measurement_type": row["obs_measurement_type"],
                "observation_evidence_class": row["obs_evidence_class"] or None,
            }
            for row in rows
        ]

    def export_run_unattributed(
        self,
        run: AllocationRun,
        *,
        service: str | None = None,
        policy: str | None = None,
        source: str | None = None,
        start: datetime | None = None,
        end: datetime | None = None,
    ) -> list[dict[str, Any]]:
        """Unattributed slices recorded in one run payload, joined to surviving observations."""
        if policy and run.policy != policy:
            return []
        start_iso = _iso(start) if start is not None else None
        end_iso = _iso(end) if end is not None else None
        rows: list[dict[str, Any]] = []
        for slice_ in run.unattributed:
            if service and slice_.service_name != service:
                continue
            window_start = _iso(slice_.start)
            window_end = _iso(slice_.end)
            assert window_start is not None and window_end is not None
            if start_iso is not None and not window_end > start_iso:
                continue
            if end_iso is not None and not window_start < end_iso:
                continue
            obs = self.get_observation(slice_.observation_id)
            if source and (obs is None or obs.source != source):
                continue
            rows.append(
                {
                    "observation_id": slice_.observation_id,
                    "window_start": window_start,
                    "window_end": window_end,
                    "service_name": slice_.service_name,
                    "policy": run.policy,
                    "policy_version": run.policy_version,
                    "run_id": run.run_id,
                    "unattributed_joules": float(slice_.joules),
                    "observation_source": obs.source if obs else None,
                    "observation_measurement_type": (obs.measurement_type.value if obs else None),
                    "observation_evidence_class": (
                        obs.evidence_class.value if obs and obs.evidence_class else None
                    ),
                }
            )
        rows.sort(key=lambda row: (row["window_start"], row["window_end"], row["observation_id"]))
        return rows

    # ------------------------------------------------------------------ retention
    @staticmethod
    def _prune_statements() -> list[tuple[str, str]]:
        """Return (table, WHERE clause) pairs in child-before-parent deletion order.

        Every predicate uses the same named ``:cutoff`` parameter. A row exactly at the
        cutoff is kept: only records strictly older than the cutoff are counted or deleted.
        """
        orphan_or_old_obs = (
            "WHERE observation_id IN (SELECT observation_id FROM observations WHERE period_end < :cutoff) "
            "OR observation_id NOT IN (SELECT observation_id FROM observations)"
        )
        orphan_or_old_history = (
            "WHERE observation_id IN (SELECT observation_id FROM observations WHERE period_end < :cutoff) "
            "OR observation_id NOT IN (SELECT observation_id FROM observations) "
            "OR run_id IN (SELECT run_id FROM allocation_runs WHERE window_end < :cutoff) "
            "OR run_id NOT IN (SELECT run_id FROM allocation_runs)"
        )
        return [
            ("allocations", orphan_or_old_obs),
            ("allocation_unattributed", orphan_or_old_obs),
            ("allocation_history", orphan_or_old_history),
            ("observations", "WHERE period_end < :cutoff"),
            ("spans", "WHERE end_time < :cutoff"),
            ("allocation_runs", "WHERE window_end < :cutoff"),
            ("sci_reports", "WHERE created_at < :cutoff"),
        ]

    def prune_counts(self, cutoff: datetime) -> dict[str, int]:
        """Count rows a prune at ``cutoff`` would delete, without changing anything."""
        cutoff_iso = _iso(cutoff)
        assert cutoff_iso is not None  # cutoff is never None
        counts: dict[str, int] = {}
        for table, where in self._prune_statements():
            row = self.conn.execute(
                f"SELECT COUNT(*) AS c FROM {table} {where}", {"cutoff": cutoff_iso}
            ).fetchone()
            counts[table] = int(row["c"])
        return counts

    def prune(self, cutoff: datetime, *, dry_run: bool = False, vacuum: bool = False) -> dict[str, Any]:
        """Delete stored records strictly older than ``cutoff`` in one transaction.

        Spans, observations, allocation runs and SCI reports are aged by their own end
        or creation timestamp. Current allocation shares and unattributed slices are
        removed when their observation is being removed (or when the observation row is
        already missing), so derived rows never outlive the raw evidence they describe.
        Archived per-run shares are also removed when their observation or their
        allocation run is being removed (or already missing). When ``vacuum`` is true the
        database file is also rebuilt after the commit.
        """
        cutoff_iso = _iso(cutoff)
        assert cutoff_iso is not None
        if dry_run:
            counts = self.prune_counts(cutoff)
            return {
                "cutoff": cutoff_iso,
                "dry_run": True,
                "vacuumed": False,
                "counts": counts,
                "total_rows": sum(counts.values()),
            }
        counts = {}
        with self.conn:
            for table, where in self._prune_statements():
                cursor = self.conn.execute(f"DELETE FROM {table} {where}", {"cutoff": cutoff_iso})
                counts[table] = max(0, int(cursor.rowcount))
        vacuumed = False
        if vacuum:
            self.conn.execute("VACUUM")
            vacuumed = True
        return {
            "cutoff": cutoff_iso,
            "dry_run": False,
            "vacuumed": vacuumed,
            "counts": counts,
            "total_rows": sum(counts.values()),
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


class BackupError(ValueError):
    """Raised when creating or verifying a SQLite backup snapshot fails."""


_BACKUP_COUNT_TABLES: tuple[str, ...] = (
    "spans",
    "observations",
    "allocation_runs",
    "allocations",
    "allocation_unattributed",
    "allocation_history",
    "sci_reports",
)


def backup_database(
    source: str | Path,
    destination: str | Path,
    *,
    force: bool = False,
) -> dict[str, Any]:
    """Create a verified SQLite snapshot using the SQLite online backup API.

    Reads ``source`` without modifying it (no migrations or WAL changes), creates
    missing parent directories for ``destination``, verifies the snapshot with
    ``PRAGMA integrity_check``, and moves it into place atomically.
    """
    src_str = str(source)
    dst_str = str(destination)
    if src_str == ":memory:" or dst_str == ":memory:":
        raise BackupError("backup requires filesystem database paths, not ':memory:'")

    src_path = Path(src_str)
    if not src_path.is_file():
        raise BackupError(f"source database not found: {src_path}")

    dst_path = Path(dst_str)
    if dst_path.exists():
        if dst_path.is_dir():
            raise BackupError(f"destination is a directory, not a file: {dst_path}")
        if not force:
            raise BackupError(f"destination already exists: {dst_path} (pass --force to overwrite)")

    if src_path.resolve() == dst_path.resolve():
        raise BackupError("destination must be different from the source database")

    dst_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        dir=dst_path.parent,
        prefix=f".{dst_path.name}.",
        suffix=".tmp",
        delete=False,
    ) as tmp_file:
        tmp_path = Path(tmp_file.name)

    try:
        src_conn: sqlite3.Connection | None = None
        dst_conn: sqlite3.Connection | None = None
        try:
            src_conn = sqlite3.connect(str(src_path))
            dst_conn = sqlite3.connect(str(tmp_path))
            src_conn.backup(dst_conn)
        finally:
            if dst_conn is not None:
                dst_conn.close()
            if src_conn is not None:
                src_conn.close()

        verify_conn = sqlite3.connect(str(tmp_path))
        try:
            checks = [str(row[0]) for row in verify_conn.execute("PRAGMA integrity_check").fetchall()]
            if checks != ["ok"]:
                raise BackupError(f"backup failed integrity check: {', '.join(checks)}")
            existing_tables = {
                str(row[0])
                for row in verify_conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
            }
            table_counts: dict[str, int] = {}
            for table in _BACKUP_COUNT_TABLES:
                if table in existing_tables:
                    count_row = verify_conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()
                    table_counts[table] = int(count_row[0]) if count_row is not None else 0
        finally:
            verify_conn.close()

        os.replace(tmp_path, dst_path)
    except BackupError:
        tmp_path.unlink(missing_ok=True)
        raise
    except (sqlite3.Error, OSError) as exc:
        tmp_path.unlink(missing_ok=True)
        raise BackupError(f"SQLite backup failed: {exc}") from exc

    return {
        "source": str(src_path),
        "destination": str(dst_path),
        "bytes": dst_path.stat().st_size,
        "integrity_check": "ok",
        "table_counts": table_counts,
    }
