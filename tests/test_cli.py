import json
import sys
from pathlib import Path

import pytest

import tracecarbon.cli as cli
from tracecarbon import __version__
from tracecarbon.cli import _default_web_dir, main

CODECARBON = (
    "timestamp,project_name,run_id,duration,emissions,energy_consumed,cpu_energy,gpu_energy,ram_energy,tracking_mode\n"
    "2026-03-01T12:00:00+00:00,checkout,run-1,120,0.5,0.004,0.002,0.0,0.002,machine\n"
)


def run_cli(capsys, *args):
    code = main(list(args))
    captured = capsys.readouterr()
    return code, captured.out, captured.err


def test_version_flag():
    with pytest.raises(SystemExit) as exc:
        main(["--version"])
    assert exc.value.code == 0
    assert __version__


def test_demo_seed_status_allocate_correlate_flow(tmp_path, capsys):
    db = str(tmp_path / "cli.db")
    code, out, _ = run_cli(capsys, "status", "--db", db)
    assert code == 0
    assert json.loads(out)["allocation_runs"] == 0

    code, out, err = run_cli(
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
    assert code == 0
    seeded = json.loads(out)
    assert seeded["seeded"] is True
    assert "SYNTHETIC" in err

    code, out, _ = run_cli(capsys, "status", "--db", db)
    status = json.loads(out)
    assert status["version"] == __version__
    assert status["schema_version"] == 3
    assert status["spans"] == seeded["spans"]
    assert status["observations"] == seeded["observations"]
    assert status["allocation_runs"] > 0
    assert status["sci_reports"] == 2

    code, out, _ = run_cli(capsys, "correlate", "--db", db)
    summary = json.loads(out)
    assert summary["spans_considered"] == seeded["spans"]
    assert summary["status_counts"]["correlated"] > 0

    code, out, _ = run_cli(
        capsys,
        "allocate",
        "--db",
        db,
        "--window-start",
        "2026-03-01T11:56:00Z",
        "--window-end",
        "2026-03-01T12:00:00Z",
    )
    run = json.loads(out)
    assert run["records_stored"] > 0
    assert run["run"]["policy"] == "concurrent-equal-share/v1"


def test_allocate_policy_selection_and_unknown_policy(tmp_path, capsys):
    db = str(tmp_path / "policies.db")
    code, out, _ = run_cli(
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
    assert code == 0

    code, out, _ = run_cli(capsys, "allocate", "--db", db)
    assert code == 0
    first = json.loads(out)
    assert first["run"]["policy"] == "concurrent-equal-share/v1"
    assert first["run"]["policy_parameters"] == {}

    code, out, _ = run_cli(capsys, "allocate", "--db", db, "--policy", "cpu-time-weighted/v1")
    assert code == 0
    weighted = json.loads(out)
    assert weighted["run"]["policy"] == "cpu-time-weighted/v1"
    assert weighted["run"]["policy_parameters"]["weight_unit"] == "ms"
    assert weighted["records_stored"] > 0
    # Switching policy replaces the shares for the touched observations instead of adding to them.
    assert weighted["run"]["allocated_joules_total"] == pytest.approx(first["run"]["allocated_joules_total"])
    code, out, _ = run_cli(capsys, "status", "--db", db)
    assert json.loads(out)["allocations"] == weighted["records_stored"]

    code, out, err = run_cli(capsys, "allocate", "--db", db, "--policy", "magic-ai-v2")
    assert code == 2
    assert out == ""
    assert "unknown allocation policy" in err and "cpu-time-weighted/v1" in err

    with pytest.raises(SystemExit) as exc:
        main(["allocate", "--help"])
    assert exc.value.code == 0
    help_text = capsys.readouterr().out
    # argparse wraps long policy ids at the hyphen, so check the two halves separately.
    assert "cpu-" in help_text and "time-weighted/v1" in help_text
    assert "concurrent-equal-share/v1" in help_text


def test_allocate_dry_run_leaves_status_and_allocations_unchanged(tmp_path, capsys):
    db = str(tmp_path / "dry-run.db")
    code, _, _ = run_cli(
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
    assert code == 0

    code, out, _ = run_cli(capsys, "allocate", "--db", db)
    assert code == 0
    initial = json.loads(out)
    assert initial["records_stored"] > 0

    code, status_before_out, _ = run_cli(capsys, "status", "--db", db)
    assert code == 0
    status_before = json.loads(status_before_out)

    code, allocs_before_out, _ = run_cli(capsys, "allocations", "--db", db)
    assert code == 0
    allocs_before = json.loads(allocs_before_out)

    code, dry_out, dry_err = run_cli(
        capsys,
        "allocate",
        "--db",
        db,
        "--policy",
        "cpu-time-weighted/v1",
        "--dry-run",
    )
    assert code == 0 and dry_err == ""
    dry = json.loads(dry_out)
    assert dry["dry_run"] is True
    assert dry["records_planned"] == initial["records_stored"]
    assert dry["run"]["policy"] == "cpu-time-weighted/v1"
    assert dry["run"]["allocated_joules_total"] == pytest.approx(initial["run"]["allocated_joules_total"])

    code, status_after_out, _ = run_cli(capsys, "status", "--db", db)
    assert code == 0
    assert json.loads(status_after_out) == status_before

    code, allocs_after_out, _ = run_cli(capsys, "allocations", "--db", db)
    assert code == 0
    assert json.loads(allocs_after_out) == allocs_before

    code, err_out, err = run_cli(capsys, "allocate", "--db", db, "--policy", "magic-ai-v2", "--dry-run")
    assert code == 2
    assert err_out == ""
    assert "unknown allocation policy" in err


def test_allocations_command_breakdown_and_filters(tmp_path, capsys):
    db = str(tmp_path / "breakdown.db")
    code, _, _ = run_cli(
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
    assert code == 0

    code, out, err = run_cli(capsys, "allocations", "--db", db)
    assert code == 0 and err == ""
    body = json.loads(out)
    assert body["evidence_class"] == "allocated"
    assert body["services"] and body["totals_by_policy"]
    assert body["policies"][0]["policy"] == "concurrent-equal-share/v1"

    code, out, _ = run_cli(capsys, "allocations", "--db", db, "--service", "storefront")
    assert code == 0
    filtered = json.loads(out)
    assert {s["service_name"] for s in filtered["services"]} == {"storefront"}

    code, out, _ = run_cli(capsys, "allocations", "--db", db, "--policy", "concurrent-equal-share/v1")
    assert code == 0
    assert json.loads(out)["mixed_policies"] is False
    code, out, _ = run_cli(capsys, "allocations", "--db", db, "--policy", "cpu-time-weighted/v1")
    assert code == 0
    assert json.loads(out)["services"] == []

    code, out, err = run_cli(capsys, "allocations", "--db", db, "--policy", "magic-ai-v2")
    assert code == 2 and out == ""
    assert "unknown allocation policy" in err

    code, out, err = run_cli(
        capsys,
        "allocations",
        "--db",
        db,
        "--start",
        "2026-03-01T13:00:00Z",
        "--end",
        "2026-03-01T12:00:00Z",
    )
    assert code == 2 and out == ""
    assert "--end must be later than --start" in err


def test_adapters_command_lists_registry(capsys):
    code, out, _ = run_cli(capsys, "adapters")
    rows = json.loads(out)
    assert code == 0
    ids = {r["id"]: r for r in rows}
    assert ids["codecarbon-csv"]["status"] == "available"
    assert ids["scaphandre-prometheus"]["status"] == "available"
    assert ids["green-metrics-tool-export"]["status"] == "available"
    assert ids["powerjoular-csv"]["license"].startswith("GPL-3.0")


def test_import_command_from_file_and_stdin(tmp_path, capsys):
    db = str(tmp_path / "imp.db")
    csv_path = tmp_path / "emissions.csv"
    csv_path.write_text(CODECARBON, encoding="utf-8")
    code, out, _ = run_cli(
        capsys,
        "import",
        "codecarbon-csv",
        str(csv_path),
        "--db",
        db,
        "--host",
        "node-1",
        "--container-id",
        "ctr-1",
        "--service",
        "checkout",
    )
    assert code == 0
    first = json.loads(out)
    assert first["inserted"] == 1
    assert first["evidence_classes"] == ["estimated"]
    assert "preview" not in first

    # Identical import again: idempotent.
    code, out, _ = run_cli(
        capsys,
        "import",
        "codecarbon-csv",
        str(csv_path),
        "--db",
        db,
        "--host",
        "node-1",
        "--container-id",
        "ctr-1",
        "--service",
        "checkout",
        "--preview",
    )
    second = json.loads(out)
    assert second["inserted"] == 0 and second["duplicates_skipped"] == 1
    assert second["preview"][0]["evidence_class"] == "estimated"


def test_import_command_errors(tmp_path, capsys):
    db = str(tmp_path / "imp.db")
    code, _, err = run_cli(capsys, "import", "codecarbon-csv", str(tmp_path / "missing.csv"), "--db", db)
    assert code == 2 and "file not found" in err

    no_identity = tmp_path / "emissions.csv"
    no_identity.write_text(CODECARBON, encoding="utf-8")
    code, _, err = run_cli(capsys, "import", "codecarbon-csv", str(no_identity), "--db", db)
    assert code == 2 and "identity" in err

    code, _, err = run_cli(capsys, "import", "no-such-adapter", str(no_identity), "--db", db, "--host", "h")
    assert code == 2 and "unknown or non-import adapter" in err


def test_import_utc_offset_option(tmp_path, capsys):
    path = tmp_path / "emissions.csv"
    path.write_text(
        "timestamp,duration,energy_consumed\n2026-12-29T16:12:02,3.4366338,1.0375678055822125e-05\n",
        encoding="utf-8",
    )
    db = str(tmp_path / "offset.db")
    code, out, _ = run_cli(
        capsys,
        "import",
        "codecarbon-csv",
        str(path),
        "--db",
        db,
        "--host",
        "h",
        "--utc-offset",
        "+05:30",
        "--preview",
    )
    assert code == 0
    assert json.loads(out)["preview"][0]["period_end"] == "2026-12-29T10:42:02+00:00"
    code, _, err = run_cli(
        capsys, "import", "codecarbon-csv", str(path), "--db", db, "--host", "h", "--utc-offset", "IST"
    )
    assert code == 2 and "invalid utc_offset" in err


def test_import_gmt_selected_metric(tmp_path, capsys):
    fixture = Path(__file__).resolve().parents[1] / "examples/green-metrics-tool/runtime.json"
    code, out, _ = run_cli(
        capsys,
        "import",
        "green-metrics-tool-export",
        str(fixture),
        "--db",
        str(tmp_path / "gmt.db"),
        "--host",
        "demo",
        "--metric",
        "psu_energy_cgroup_container",
    )
    assert code == 0
    assert json.loads(out)["inserted"] == 1
    assert json.loads(out)["synthetic"] is True


def test_import_from_stdin(tmp_path, capsys, monkeypatch):
    db = str(tmp_path / "stdin.db")
    monkeypatch.setattr(sys, "stdin", __import__("io").StringIO(CODECARBON))
    code, out, _ = run_cli(
        capsys, "import", "codecarbon-csv", "-", "--db", db, "--host", "node-1", "--container-id", "ctr-1"
    )
    assert code == 0
    assert json.loads(out)["inserted"] == 1


def test_import_command_enforces_max_import_bytes(tmp_path, capsys, monkeypatch):
    db = str(tmp_path / "cap.db")
    csv_path = tmp_path / "emissions.csv"
    csv_path.write_text(CODECARBON, encoding="utf-8")
    monkeypatch.setenv("TRACECARBON_MAX_IMPORT_BYTES", "32")
    code, out, err = run_cli(
        capsys,
        "import",
        "codecarbon-csv",
        str(csv_path),
        "--db",
        db,
        "--host",
        "node-1",
        "--container-id",
        "ctr-1",
    )
    assert code == 2
    assert out == ""
    assert "above TRACECARBON_MAX_IMPORT_BYTES=32" in err
    # The rejected file was not imported.
    code, out, _ = run_cli(capsys, "status", "--db", db)
    assert json.loads(out)["observations"] == 0


def test_sci_calculate_from_flags_and_request_file(tmp_path, capsys):
    db = str(tmp_path / "sci.db")
    base = [
        "sci",
        "calculate",
        "--db",
        db,
        "--boundary",
        "checkout service",
        "--functional-unit",
        "request",
        "--r",
        "100",
        "--period-start",
        "2026-03-01T12:00:00Z",
        "--period-end",
        "2026-03-01T13:00:00Z",
    ]
    code, out, _ = run_cli(
        capsys,
        *base,
        "--energy-kwh",
        "2",
        "--energy-source",
        "fixture meter",
        "--energy-class",
        "measured",
        "--intensity",
        "250",
        "--intensity-source",
        "fixture grid",
        "--intensity-class",
        "measured",
        "--embodied-g",
        "500",
        "--embodied-source",
        "fixture LCA",
        "--embodied-class",
        "estimated",
    )
    assert code == 0
    report = json.loads(out)
    # O = 2 kWh * 250 g/kWh = 500 g; C = 500 + 500 = 1000 g; SCI = 1000 / 100 = 10
    assert report["status"] == "complete"
    assert report["result"]["sci_value"] == pytest.approx(10.0)

    code, out, _ = run_cli(
        capsys,
        "sci",
        "calculate",
        "--db",
        db,
        "--boundary",
        "checkout service",
        "--functional-unit",
        "request",
        "--r",
        "100",
        "--period-start",
        "2026-03-01T12:00:00Z",
        "--period-end",
        "2026-03-01T13:00:00Z",
        "--format",
        "markdown",
        "--energy-kwh",
        "2",
        "--energy-source",
        "fixture meter",
    )
    # Missing --functional-unit etc. are present in base[:10]; embodied omitted -> incomplete report in markdown.
    assert code == 0
    assert "Incomplete — no SCI value was produced." in out
    assert "embodied emissions (M)" in out

    request_file = tmp_path / "request.json"
    request_file.write_text(
        json.dumps(
            {
                "boundary": "from file",
                "functional_unit": "request",
                "r_value": 50,
                "period_start": "2026-03-01T12:00:00Z",
                "period_end": "2026-03-01T13:00:00Z",
                "energy": {"value": 1, "unit": "kWh", "source": "file fixture", "evidence_class": "measured"},
                "carbon_intensity": {
                    "value": 100,
                    "unit": "gCO2e/kWh",
                    "source": "file",
                    "evidence_class": "measured",
                },
                "embodied": {"value": 0, "unit": "gCO2e", "source": "file", "evidence_class": "measured"},
            }
        ),
        encoding="utf-8",
    )
    code, out, _ = run_cli(capsys, "sci", "calculate", "--db", db, "--request", str(request_file))
    assert code == 0
    assert json.loads(out)["result"]["sci_value"] == pytest.approx(2.0)

    code, _, err = run_cli(capsys, "sci", "calculate", "--db", db)
    assert code == 2 and "pass --request FILE" in err


def test_invalid_datetime_is_reported(tmp_path, capsys):
    with pytest.raises(SystemExit) as exc:
        run_cli(capsys, "correlate", "--db", str(tmp_path / "x.db"), "--start", "yesterday")
    assert "ISO-8601" in str(exc.value)


def test_default_web_dir_prefers_a_local_build(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    local = tmp_path / "apps" / "web" / "dist"
    local.mkdir(parents=True)
    (local / "index.html").write_text("<!doctype html>", encoding="utf-8")
    fake_package = tmp_path / "package"
    (fake_package / "webui").mkdir(parents=True)
    (fake_package / "webui" / "index.html").write_text("<!doctype html>", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "__file__", str(fake_package / "cli.py"))
    assert _default_web_dir() == local


def test_default_web_dir_falls_back_to_bundled_ui(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    package = tmp_path / "package"
    bundled = package / "webui"
    bundled.mkdir(parents=True)
    (bundled / "index.html").write_text("<!doctype html>", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "__file__", str(package / "cli.py"))
    assert _default_web_dir() == bundled


def test_default_web_dir_none_when_no_index_exists(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    package = tmp_path / "package"
    package.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(cli, "__file__", str(package / "cli.py"))
    assert _default_web_dir() is None


def test_sci_export_markdown_json_and_unknown_id(tmp_path: Path, capsys):
    from tracecarbon.sci import report_to_markdown
    from tracecarbon.storage import Database

    db_path = tmp_path / "sci.db"
    db = str(db_path)
    code, _, _ = run_cli(capsys, "demo", "seed", "--db", db, "--reset")
    assert code == 0

    store = Database(db_path)
    try:
        reports, _ = store.query_sci_reports()
        assert reports
        stored = reports[0]
    finally:
        store.close()

    code, out_md, err_md = run_cli(
        capsys, "sci", "export", stored.report_id, "--db", db, "--format", "markdown"
    )
    assert code == 0
    assert err_md == ""
    assert out_md.rstrip("\n") == report_to_markdown(stored).rstrip("\n")

    code, out_json, err_json = run_cli(
        capsys, "sci", "export", stored.report_id, "--db", db, "--format", "json"
    )
    assert code == 0
    assert err_json == ""
    assert json.loads(out_json) == stored.model_dump(mode="json")

    code, out_miss, err_miss = run_cli(capsys, "sci", "export", "missing-report-id", "--db", db)
    assert code == 2
    assert out_miss == ""
    assert "error:" in err_miss


def test_cli_export_traces_stdout_file_filters_and_errors(tmp_path, capsys):
    import csv as _csv
    import io as _io

    db = str(tmp_path / "traces-cli.db")
    code, out, err = run_cli(capsys, "export", "traces", "--db", db)
    assert code == 0 and err == ""
    assert list(_csv.DictReader(_io.StringIO(out))) == []

    code, _, err = run_cli(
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

    dest = tmp_path / "traces.csv"
    code, summary_out, err = run_cli(
        capsys,
        "export",
        "traces",
        "--db",
        db,
        "--service",
        "storefront",
        "--status",
        "ok",
        "--order",
        "asc",
        "--out",
        str(dest),
    )
    assert code == 0 and err == ""
    summary = json.loads(summary_out)
    assert summary["export"] == "traces" and summary["rows"] > 0
    parsed = list(_csv.DictReader(_io.StringIO(dest.read_text(encoding="utf-8"))))
    assert len(parsed) == summary["rows"]
    assert all(r["status"] == "ok" and "storefront" in json.loads(r["services"]) for r in parsed)
    starts = [(r["start_time"], r["trace_id"]) for r in parsed]
    assert starts == sorted(starts)

    code, out, err = run_cli(
        capsys,
        "export",
        "traces",
        "--db",
        db,
        "--start",
        "2026-03-01T12:00:00Z",
        "--end",
        "2026-03-01T11:00:00Z",
    )
    assert code == 2 and out == ""
    assert "later than" in err
