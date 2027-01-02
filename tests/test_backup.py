"""Tests for ``tracecarbon backup`` and ``storage.backup_database``."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from pathlib import Path

import pytest

from tracecarbon.cli import main
from tracecarbon.demo import seed_demo
from tracecarbon.service import storage_status
from tracecarbon.storage import BackupError, Database, backup_database


def _run_cli(capsys: pytest.CaptureFixture[str], *args: str) -> tuple[int, str, str]:
    code = main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def _seed(db_path: Path) -> dict[str, object]:
    db = Database(db_path)
    try:
        db.migrate()
        return seed_demo(db, windows=2, window_minutes=2, seed=7, reset=True)
    finally:
        db.close()


def test_backup_seeded_db_and_readable_by_fresh_db_and_api(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "source.db"
    seeded = _seed(src)
    # Keep a live WAL connection open (simulating `tracecarbon serve`) and commit a row.
    live_db = Database(src)
    try:
        before_status = storage_status(live_db)
        src_bytes_before = hashlib.sha256(src.read_bytes()).hexdigest()

        secret_token = "super-secret-api-token-value-123456"
        monkeypatch.setenv("TRACECARBON_API_TOKEN", secret_token)

        dest = tmp_path / "nested" / "snapshots" / "backup.db"
        code, out, err = _run_cli(capsys, "backup", str(dest), "--db", str(src))
        assert code == 0, err
        assert secret_token not in out
        assert secret_token not in err

        summary = json.loads(out)
        assert summary["source"] == str(src)
        assert summary["destination"] == str(dest)
        assert summary["bytes"] == dest.stat().st_size
        assert summary["bytes"] > 0
        assert summary["integrity_check"] == "ok"
        assert summary["table_counts"]["spans"] == seeded["spans"]
        assert summary["table_counts"]["observations"] == seeded["observations"]
        assert summary["table_counts"]["sci_reports"] == 2

        # Source database remained unmodified.
        assert hashlib.sha256(src.read_bytes()).hexdigest() == src_bytes_before
        assert storage_status(live_db) == before_status
    finally:
        live_db.close()

    # Restored backup opens cleanly with a fresh Database instance and matches status.
    restored = Database(dest)
    try:
        restored_status = storage_status(restored)
        assert restored_status["spans"] == before_status["spans"]
        assert restored_status["observations"] == before_status["observations"]
        assert restored_status["allocations"] == before_status["allocations"]
        assert restored_status["allocation_runs"] == before_status["allocation_runs"]
        assert restored_status["sci_reports"] == before_status["sci_reports"]
    finally:
        restored.close()

    # Also verify a fresh API app can serve directly from the backup snapshot.
    fastapi_testclient = pytest.importorskip("fastapi.testclient")
    from tracecarbon.api import create_app

    app = create_app(db_path=str(dest), api_token="")
    with fastapi_testclient.TestClient(app) as client:
        resp = client.get("/api/v1/health")
        assert resp.status_code == 200
        body = resp.json()
        assert body["storage"]["spans"] == before_status["spans"]
        assert body["storage"]["observations"] == before_status["observations"]


def test_backup_refuses_existing_destination_unless_forced(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    src = tmp_path / "source.db"
    _seed(src)
    dest = tmp_path / "existing.db"
    dest.write_bytes(b"keep-me")

    code, out, err = _run_cli(capsys, "backup", str(dest), "--db", str(src))
    assert code == 2
    assert out == ""
    assert "already exists" in err
    assert dest.read_bytes() == b"keep-me"

    code, out, err = _run_cli(capsys, "backup", str(dest), "--db", str(src), "--force")
    assert code == 0, err
    summary = json.loads(out)
    assert summary["integrity_check"] == "ok"
    assert dest.read_bytes() != b"keep-me"


def test_backup_rejects_missing_source_directory_same_path_and_memory(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "missing.db"
    dest = tmp_path / "out.db"
    code, out, err = _run_cli(capsys, "backup", str(dest), "--db", str(missing))
    assert code == 2
    assert out == ""
    assert "not found" in err
    assert not missing.exists()
    assert not dest.exists()

    src = tmp_path / "source.db"
    _seed(src)
    dest_dir = tmp_path / "adir"
    dest_dir.mkdir()
    with pytest.raises(BackupError, match="directory"):
        backup_database(src, dest_dir, force=True)

    with pytest.raises(BackupError, match="different"):
        backup_database(src, src, force=True)

    with pytest.raises(BackupError, match=":memory:"):
        backup_database(":memory:", dest)


def test_backup_fails_cleanly_on_non_sqlite_source(tmp_path: Path) -> None:
    bad = tmp_path / "corrupt.db"
    bad.write_bytes(b"not a sqlite file")
    dest = tmp_path / "snapshot.db"
    with pytest.raises(BackupError, match="SQLite backup failed"):
        backup_database(bad, dest)
    assert not dest.exists()
    assert list(tmp_path.glob(".snapshot.db.*.tmp")) == []


def test_backup_fails_when_integrity_check_reports_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "source.db"
    _seed(src)
    dest = tmp_path / "snapshot.db"

    real_connect = sqlite3.connect
    calls = 0

    class _BadIntegrityConn:
        def __init__(self, inner: sqlite3.Connection) -> None:
            self._inner = inner

        def execute(self, sql: str, *args: object, **kwargs: object) -> object:
            if sql.strip().upper() == "PRAGMA INTEGRITY_CHECK":

                class _Cursor:
                    @staticmethod
                    def fetchall() -> list[tuple[str]]:
                        return [("row 1 missing from index",)]

                return _Cursor()
            return self._inner.execute(sql, *args, **kwargs)

        def close(self) -> None:
            self._inner.close()

    def fake_connect(*args: object, **kwargs: object) -> object:
        nonlocal calls
        calls += 1
        conn = real_connect(*args, **kwargs)
        if calls == 3:
            return _BadIntegrityConn(conn)
        return conn

    monkeypatch.setattr("tracecarbon.storage.sqlite3.connect", fake_connect)
    with pytest.raises(BackupError, match="integrity check"):
        backup_database(src, dest)
    assert not dest.exists()
    assert list(tmp_path.glob(".snapshot.db.*.tmp")) == []
