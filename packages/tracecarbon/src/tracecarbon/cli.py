"""TraceCarbon command line interface."""

from __future__ import annotations

import argparse
import csv
import io
import json
import sys
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import __version__
from .adapters import AdapterError, ImportOptions, adapter_info
from .allocation import DEFAULT_POLICY_ID, AllocationPolicyError, allocate, allocation_policies
from .fetch import (
    DEFAULT_KEPLER_METRIC,
    DEFAULT_KEPLER_ZONE,
    DEFAULT_SCAPHANDRE_METRIC,
    DEFAULT_TIMEOUT_SECONDS,
    MAX_TIMEOUT_SECONDS,
    FetchError,
    fetch_kepler_snapshot,
    fetch_scaphandre_snapshot,
)
from .retention import DURATION_HELP, RetentionError, cutoff_from_now
from .schemas import SCICalculationRequest, utcnow
from .service import (
    AllocationRunNotFound,
    allocation_by_service,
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
    run_allocation,
    storage_status,
)
from .storage import BackupError, Database, backup_database


def _json(data: Any) -> str:
    return json.dumps(data, indent=2, default=str, ensure_ascii=False)


def _dt(value: str | None, name: str) -> datetime | None:
    if value is None:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise SystemExit(f"error: {name} must be an ISO-8601 datetime, got {value!r}") from exc
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt.astimezone(UTC)


def _open_db(path: str) -> Database:
    db = Database(path)
    db.migrate()
    return db


def _default_web_dir() -> Path | None:
    """Prefer a local UI build, then the UI bundled in the wheel/sdist."""
    candidates = (
        Path.cwd() / "apps" / "web" / "dist",
        Path(__file__).resolve().parent / "webui",
    )
    for candidate in candidates:
        if (candidate / "index.html").is_file():
            return candidate
    return None


# ---------------------------------------------------------------------------
# commands
# ---------------------------------------------------------------------------


def cmd_serve(args: argparse.Namespace) -> int:
    try:
        import uvicorn
    except ImportError:  # pragma: no cover
        print("error: serving needs the [api] extra: pip install tracecarbon-otel[api]", file=sys.stderr)
        return 1
    from .api import create_app

    web_dir = args.web_dir
    if web_dir is None:
        default_web_dir = _default_web_dir()
        web_dir = str(default_web_dir) if default_web_dir is not None else None
    try:
        app = create_app(db_path=args.db, web_dir=web_dir)
    except ValueError as exc:
        # e.g. a malformed or too-short TRACECARBON_API_TOKEN; never start half-configured.
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(f"TraceCarbon {__version__} -> http://{args.host}:{args.port}  (db: {args.db})")
    if app.state.api_token is not None:
        print("API bearer-token authentication is enabled (TRACECARBON_API_TOKEN is set).")
    access_log_mode = app.state.access_log_mode
    if access_log_mode != "off":
        from .api.access_log import configure_access_logging

        configure_access_logging()
        print(f"Access logging enabled ({access_log_mode}); query strings are not logged.")
    if web_dir:
        print(f"UI served from {web_dir}")
    else:
        print("UI build not found (apps/web/dist or bundled webui); API and /docs only.")
    uvicorn.run(
        app,
        host=args.host,
        port=args.port,
        log_level=args.log_level,
        access_log=access_log_mode == "off",
    )
    return 0


def _max_import_bytes() -> int:
    import os

    try:
        value = int(os.environ.get("TRACECARBON_MAX_IMPORT_BYTES", str(25 * 1024 * 1024)))
    except ValueError:
        return 25 * 1024 * 1024
    return value if value > 0 else 25 * 1024 * 1024


def cmd_import(args: argparse.Namespace) -> int:
    db = _open_db(args.db)
    try:
        if args.file == "-":
            text = sys.stdin.read()
            filename = "<stdin>"
        else:
            path = Path(args.file)
            if not path.is_file():
                print(f"error: file not found: {path}", file=sys.stderr)
                return 2
            size = path.stat().st_size
            limit = _max_import_bytes()
            if size > limit:
                print(
                    f"error: file is {size} bytes, above TRACECARBON_MAX_IMPORT_BYTES={limit}",
                    file=sys.stderr,
                )
                return 2
            text = path.read_text(encoding="utf-8-sig")
            filename = path.name
        options = ImportOptions(
            host_name=args.host,
            host_id=args.host_id,
            container_id=args.container_id,
            container_name=args.container_name,
            k8s_pod_name=args.pod,
            k8s_namespace=args.namespace,
            service_name=args.service,
            process_pid=args.pid,
            source_version=args.source_version,
            source_file=filename,
            metric=args.metric,
            zone=args.zone if args.zone is not None else "package",
            utc_offset=args.utc_offset,
        )
        result = import_text(db, args.adapter, text, options=options)
    except AdapterError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        db.close()
    if not args.preview:
        result.pop("preview", None)
        result.pop("preview_truncated", None)
    print(_json(result))
    return 0


def _identity_import_options(args: argparse.Namespace, *, include_zone: bool) -> ImportOptions:
    return ImportOptions(
        host_name=args.host,
        host_id=args.host_id,
        container_id=args.container_id,
        container_name=args.container_name,
        k8s_pod_name=args.pod,
        k8s_namespace=args.namespace,
        service_name=args.service,
        process_pid=args.pid,
        source_version=args.source_version,
        source_file=args.source_file,
        metric=args.metric,
        zone=args.zone if include_zone else None,
    )


def _finish_fetch(
    args: argparse.Namespace,
    fetched: Any,
    *,
    options: ImportOptions,
    importer: Callable[..., dict[str, Any]],
) -> int:
    """Shared output/import tail for the explicit fetch commands."""
    out_path: Path | None = None
    if args.out:
        out_path = Path(args.out)
        try:
            out_path.write_text(fetched.snapshot, encoding="utf-8")
        except OSError as exc:
            print(f"error: could not write snapshot to {out_path}: {exc}", file=sys.stderr)
            return 2

    if args.no_import:
        if out_path is not None:
            print(
                _json(
                    {
                        "fetch": fetched.summary(),
                        "snapshot_path": str(out_path),
                        "imported": False,
                    }
                )
            )
        else:
            sys.stdout.write(fetched.snapshot)
        return 0

    db = _open_db(args.db)
    try:
        result = importer(
            db,
            fetched,
            options=options,
            saved_path=out_path.name if out_path is not None else None,
        )
    except AdapterError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        db.close()
    if not args.preview:
        result.pop("preview", None)
        result.pop("preview_truncated", None)
    payload: dict[str, Any] = {"fetch": fetched.summary(), "import": result}
    if out_path is not None:
        payload["snapshot_path"] = str(out_path)
    print(_json(payload))
    return 0


def _required_fetch_times(args: argparse.Namespace) -> tuple[datetime, datetime] | None:
    start = _dt(args.start, "--start")
    end = _dt(args.end, "--end")
    if start is None or end is None:  # pragma: no cover - argparse requires both
        print("error: --start and --end are required", file=sys.stderr)
        return None
    return start, end


def cmd_fetch_kepler(args: argparse.Namespace) -> int:
    times = _required_fetch_times(args)
    if times is None:  # pragma: no cover - argparse requires both
        return 2
    start, end = times
    try:
        fetched = fetch_kepler_snapshot(
            url=args.url,
            start=start,
            end=end,
            step=args.step,
            metric=args.metric,
            zone=args.zone,
            timeout_seconds=args.timeout,
            max_bytes=_max_import_bytes(),
        )
    except FetchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    options = _identity_import_options(args, include_zone=True)
    return _finish_fetch(args, fetched, options=options, importer=import_kepler_fetch)


def cmd_fetch_scaphandre(args: argparse.Namespace) -> int:
    times = _required_fetch_times(args)
    if times is None:  # pragma: no cover - argparse requires both
        return 2
    start, end = times
    try:
        fetched = fetch_scaphandre_snapshot(
            url=args.url,
            start=start,
            end=end,
            step=args.step,
            metric=args.metric,
            timeout_seconds=args.timeout,
            max_bytes=_max_import_bytes(),
        )
    except FetchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    options = _identity_import_options(args, include_zone=False)
    return _finish_fetch(args, fetched, options=options, importer=import_scaphandre_fetch)


def cmd_correlate(args: argparse.Namespace) -> int:
    db = _open_db(args.db)
    try:
        summary = correlation_summary(
            db, start=_dt(args.start, "--start"), end=_dt(args.end, "--end"), service=args.service
        )
    finally:
        db.close()
    print(_json(summary))
    return 0


def cmd_allocate(args: argparse.Namespace) -> int:
    window_start = _dt(args.window_start, "--window-start")
    window_end = _dt(args.window_end, "--window-end")
    db = _open_db(args.db)
    try:
        if args.dry_run:
            observations = db.all_observations(start=window_start, end=window_end)
            spans = db.all_spans(start=window_start, end=window_end)
            records, run = allocate(
                observations,
                spans,
                policy=args.policy,
                window_start=window_start,
                window_end=window_end,
            )
        else:
            run, records = run_allocation(
                db,
                window_start=window_start,
                window_end=window_end,
                policy=args.policy,
            )
    except AllocationPolicyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        db.close()
    if args.dry_run:
        print(_json({"dry_run": True, "run": run.model_dump(mode="json"), "records_planned": len(records)}))
    else:
        print(_json({"run": run.model_dump(mode="json"), "records_stored": len(records)}))
    return 0


def cmd_allocations(args: argparse.Namespace) -> int:
    start = _dt(args.start, "--start")
    end = _dt(args.end, "--end")
    if start is not None and end is not None and end <= start:
        print("error: --end must be later than --start", file=sys.stderr)
        return 2
    db = _open_db(args.db)
    try:
        payload = allocation_by_service(
            db,
            start=start,
            end=end,
            service=args.service,
            policy=args.policy,
        )
    except AllocationPolicyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        db.close()
    print(_json(payload))
    return 0


def cmd_export(args: argparse.Namespace) -> int:
    try:
        start = _dt(args.start, "--start")
        end = _dt(args.end, "--end")
    except SystemExit as exc:
        print(exc.code, file=sys.stderr)
        return 2
    if start is not None and end is not None and end <= start:
        print("error: --end must be later than --start", file=sys.stderr)
        return 2
    db = _open_db(args.db)
    try:
        if args.export_kind == "observations":
            text = export_observations_csv(
                db,
                start=start,
                end=end,
                source=args.source,
                host=args.host,
                container_id=args.container_id,
                service=args.service,
                measurement_type=args.measurement_type,
                evidence_class=args.evidence_class,
            )
        elif args.export_kind == "allocation-runs":
            text = export_allocation_runs_csv(
                db, start=start, end=end, policy=args.policy, run_id=args.run_id
            )
        elif args.export_kind == "allocations":
            text = export_allocations_csv(
                db,
                start=start,
                end=end,
                service=args.service,
                policy=args.policy,
                source=args.source,
                run_id=args.run_id,
            )
        elif args.export_kind == "traces":
            text = export_traces_csv(
                db,
                service=args.service,
                status=args.status,
                search=args.search,
                start=start,
                end=end,
                order=args.order,
            )
        else:
            text = export_unattributed_csv(
                db,
                start=start,
                end=end,
                service=args.service,
                policy=args.policy,
                source=args.source,
                run_id=args.run_id,
            )
    except (AllocationRunNotFound, AllocationPolicyError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    finally:
        db.close()

    rows = max(0, sum(1 for _ in csv.reader(io.StringIO(text))) - 1)
    if args.out and args.out != "-":
        try:
            with open(args.out, "w", encoding="utf-8", newline="") as handle:
                handle.write(text)
        except OSError as exc:
            print(f"error: could not write CSV to {args.out}: {exc}", file=sys.stderr)
            return 2
        print(_json({"export": args.export_kind, "rows": rows, "out": args.out}))
    elif args.export_kind in ("allocation-runs", "traces") and hasattr(sys.stdout, "buffer"):
        # Keep piped output byte-identical to the file and HTTP response on Windows.
        sys.stdout.buffer.write(text.encode("utf-8"))
    else:
        sys.stdout.write(text)
    return 0


def cmd_prune(args: argparse.Namespace) -> int:
    try:
        now = _dt(args.now, "--now") or utcnow()
    except SystemExit as exc:
        print(exc.code, file=sys.stderr)
        return 2
    try:
        cutoff = cutoff_from_now(now, args.older_than)
    except RetentionError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    db = _open_db(args.db)
    try:
        result = db.prune(cutoff, dry_run=args.dry_run, vacuum=args.vacuum)
    finally:
        db.close()
    result["older_than"] = args.older_than
    result["now"] = now.isoformat()
    print(_json(result))
    if not args.dry_run:
        print(
            "NOTE: pruning removes stored rows from SQLite. It does not shrink the file unless --vacuum is "
            "passed, and SQLite secure-delete/backups/volume copies are outside this command's control.",
            file=sys.stderr,
        )
    return 0


def cmd_sci_calculate(args: argparse.Namespace) -> int:
    if args.request:
        raw = sys.stdin.read() if args.request == "-" else Path(args.request).read_text(encoding="utf-8")
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError as exc:
            print(f"error: invalid JSON request: {exc}", file=sys.stderr)
            return 2
        request = SCICalculationRequest.model_validate(payload)
    else:
        missing = [
            name
            for name, value in (
                ("--boundary", args.boundary),
                ("--functional-unit", args.functional_unit),
                ("--r", args.r),
                ("--period-start", args.period_start),
                ("--period-end", args.period_end),
            )
            if value is None
        ]
        if missing:
            print(
                "error: pass --request FILE or all of " + ", ".join(missing),
                file=sys.stderr,
            )
            return 2
        from .schemas import EvidenceClass, SCIInputValue

        def input_value(
            value: float | None, unit: str, source: str | None, evidence: str
        ) -> SCIInputValue | None:
            if value is None:
                return None
            if not source:
                raise SystemExit(f"error: --{unit.split('/')[0]}-source is required when a value is given")
            return SCIInputValue(
                value=value, unit=unit, source=source, evidence_class=EvidenceClass(evidence)
            )

        period_start = _dt(args.period_start, "--period-start")
        period_end = _dt(args.period_end, "--period-end")
        if period_start is None or period_end is None:  # pragma: no cover - guarded by `missing` above
            raise SystemExit("error: --period-start and --period-end are required")
        request = SCICalculationRequest(
            boundary=args.boundary,
            functional_unit=args.functional_unit,
            r_value=args.r,
            period_start=period_start,
            period_end=period_end,
            energy=input_value(args.energy_kwh, "kWh", args.energy_source, args.energy_class),
            carbon_intensity=input_value(
                args.intensity, "gCO2e/kWh", args.intensity_source, args.intensity_class
            ),
            embodied=input_value(args.embodied_g, "gCO2e", args.embodied_source, args.embodied_class),
            assumptions=args.assumption or [],
        )
    db = _open_db(args.db)
    try:
        report = create_sci_report(db, request)
    finally:
        db.close()
    if args.format == "markdown":
        from .sci import report_to_markdown

        print(report_to_markdown(report))
    else:
        print(_json(report.model_dump(mode="json")))
    return 0


def cmd_sci_export(args: argparse.Namespace) -> int:
    db = _open_db(args.db)
    try:
        report = db.get_sci_report(args.report_id)
    finally:
        db.close()
    if report is None:
        print(f"error: SCI report {args.report_id!r} not found", file=sys.stderr)
        return 2
    if args.format == "markdown":
        from .sci import report_to_markdown

        print(report_to_markdown(report))
    else:
        print(_json(report.model_dump(mode="json")))
    return 0


def cmd_adapters(_args: argparse.Namespace) -> int:
    rows = [
        {
            "id": a["id"],
            "status": a["status"],
            "source": a["source"],
            "version_checked": a["source_version_checked"],
            "license": a["license"],
        }
        for a in adapter_info()
    ]
    print(_json(rows))
    return 0


def cmd_demo_seed(args: argparse.Namespace) -> int:
    from .demo import seed_demo

    db = _open_db(args.db)
    try:
        result = seed_demo(
            db,
            now=_dt(args.now, "--now"),
            windows=args.windows,
            window_minutes=args.window_minutes,
            seed=args.seed,
            reset=args.reset,
        )
    finally:
        db.close()
    print(_json(result))
    if result.get("seeded") and result.get("synthetic"):
        print("\nNOTE: the demo database contains SYNTHETIC data for demonstration only.", file=sys.stderr)
    return 0


def cmd_status(args: argparse.Namespace) -> int:
    db = _open_db(args.db)
    try:
        status = storage_status(db)
    finally:
        db.close()
    status["version"] = __version__
    print(_json(status))
    return 0


def cmd_backup(args: argparse.Namespace) -> int:
    try:
        summary = backup_database(args.db, args.destination, force=args.force)
    except BackupError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(_json(summary))
    return 0


# ---------------------------------------------------------------------------
# parser
# ---------------------------------------------------------------------------


def _common_db(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--db", default="data/tracecarbon.db", help="SQLite database path (default: data/tracecarbon.db)"
    )


def _identity_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--host", help="host.name to attach (needed by CSV sources)")
    parser.add_argument("--host-id", help="host.id to attach")
    parser.add_argument("--container-id", help="container.id to attach")
    parser.add_argument("--container-name", help="container.name to attach")
    parser.add_argument("--pod", help="k8s.pod.name to attach")
    parser.add_argument("--namespace", help="k8s.namespace.name to attach")
    parser.add_argument("--service", help="service.name to attach")
    parser.add_argument("--pid", type=int, help="process.pid to attach")
    parser.add_argument("--source-version", help="version of the source tool")
    parser.add_argument("--source-file", help=argparse.SUPPRESS)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tracecarbon",
        description="Connect OpenTelemetry traces with transparent energy and carbon evidence.",
    )
    parser.add_argument("--version", action="version", version=f"tracecarbon {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="Run the API, OTLP receiver and built UI")
    _common_db(p_serve)
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8420)
    p_serve.add_argument("--web-dir", help="directory containing the built web UI (default: apps/web/dist)")
    p_serve.add_argument("--log-level", default="info")
    p_serve.set_defaults(func=cmd_serve)

    p_import = sub.add_parser("import", help="Import a measurement source snapshot")
    _common_db(p_import)
    p_import.add_argument("adapter", help="adapter id, see `tracecarbon adapters`")
    p_import.add_argument("file", help="snapshot file path, or - for stdin")
    _identity_args(p_import)
    p_import.add_argument(
        "--metric",
        help=(
            "Metric name to import: for Kepler defaults to kepler_container_cpu_joules_total; "
            "for Scaphandre and Green Metrics Tool optional (default: all supported metrics present)"
        ),
    )
    p_import.add_argument("--zone", help="Kepler zone label to import (default package)")
    p_import.add_argument(
        "--utc-offset",
        help=(
            "UTC offset assumed for timezone-less timestamps in the source, e.g. +05:30 or Z "
            "(default: treat naive timestamps as UTC). Applies to CodeCarbon, PowerJoular ISO "
            "and generic JSON timestamps; does not change timestamps that carry an offset"
        ),
    )
    p_import.add_argument("--preview", action="store_true", help="include the first imported observations")
    p_import.set_defaults(func=cmd_import)

    p_fetch = sub.add_parser("fetch", help="Fetch a measurement snapshot from a source endpoint")
    fetch_sub = p_fetch.add_subparsers(dest="fetch_command", required=True)
    p_fk = fetch_sub.add_parser(
        "kepler", help="Query Prometheus for a Kepler container counter and import the snapshot"
    )
    _common_db(p_fk)
    p_fk.add_argument(
        "--url",
        required=True,
        help="Prometheus-compatible base URL (e.g. http://127.0.0.1:9090) or full /api/v1/query_range URL",
    )
    p_fk.add_argument("--start", required=True, help="range start, inclusive (ISO-8601)")
    p_fk.add_argument("--end", required=True, help="range end, inclusive (ISO-8601)")
    p_fk.add_argument("--step", required=True, help="explicit query resolution step (e.g. 15s, 1m)")
    p_fk.add_argument("--metric", default=DEFAULT_KEPLER_METRIC, help="Kepler cumulative counter metric")
    p_fk.add_argument("--zone", default=DEFAULT_KEPLER_ZONE, help="Kepler zone label to query")
    p_fk.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"HTTP timeout in seconds (max {MAX_TIMEOUT_SECONDS:g})",
    )
    p_fk.add_argument("--out", help="write the fetched Prometheus text snapshot to this file")
    p_fk.add_argument(
        "--no-import",
        action="store_true",
        help="only fetch (and optionally save with --out); do not write to the database",
    )
    p_fk.add_argument("--preview", action="store_true", help="include the first imported observations")
    _identity_args(p_fk)
    p_fk.set_defaults(func=cmd_fetch_kepler)

    p_fs = fetch_sub.add_parser(
        "scaphandre",
        help="Query Prometheus for one Scaphandre metric and import the snapshot",
    )
    _common_db(p_fs)
    p_fs.add_argument(
        "--url",
        required=True,
        help="Prometheus-compatible base URL (e.g. http://127.0.0.1:9090) or full /api/v1/query_range URL",
    )
    p_fs.add_argument("--start", required=True, help="range start, inclusive (ISO-8601)")
    p_fs.add_argument("--end", required=True, help="range end, inclusive (ISO-8601)")
    p_fs.add_argument("--step", required=True, help="explicit query resolution step (e.g. 15s, 1m)")
    p_fs.add_argument(
        "--metric",
        default=DEFAULT_SCAPHANDRE_METRIC,
        help=(
            "one supported Scaphandre metric: scaph_host_power_microwatts (default), "
            "scaph_host_energy_microjoules, or scaph_process_power_consumption_microwatts"
        ),
    )
    p_fs.add_argument(
        "--timeout",
        type=float,
        default=DEFAULT_TIMEOUT_SECONDS,
        help=f"HTTP timeout in seconds (max {MAX_TIMEOUT_SECONDS:g})",
    )
    p_fs.add_argument("--out", help="write the fetched Prometheus text snapshot to this file")
    p_fs.add_argument(
        "--no-import",
        action="store_true",
        help="only fetch (and optionally save with --out); do not write to the database",
    )
    p_fs.add_argument("--preview", action="store_true", help="include the first imported observations")
    _identity_args(p_fs)
    p_fs.set_defaults(func=cmd_fetch_scaphandre)

    p_corr = sub.add_parser("correlate", help="Summarise derived trace-to-measurement correlation")
    _common_db(p_corr)
    p_corr.add_argument("--start")
    p_corr.add_argument("--end")
    p_corr.add_argument("--service")
    p_corr.set_defaults(func=cmd_correlate)

    p_alloc = sub.add_parser("allocate", help="Run the allocation policy and store allocation records")
    _common_db(p_alloc)
    p_alloc.add_argument("--window-start")
    p_alloc.add_argument("--window-end")
    policy_ids = ", ".join(p.id for p in allocation_policies())
    p_alloc.add_argument(
        "--policy",
        default=DEFAULT_POLICY_ID,
        help=f"allocation policy id (default: {DEFAULT_POLICY_ID}; supported: {policy_ids})",
    )
    p_alloc.add_argument(
        "--dry-run",
        action="store_true",
        help="compute the run summary and planned record count without changing the database",
    )
    p_alloc.set_defaults(func=cmd_allocate)

    p_allocs = sub.add_parser(
        "allocations",
        help="Show current allocation shares per service and observation window (read-only)",
    )
    _common_db(p_allocs)
    p_allocs.add_argument("--start", help="ISO-8601 lower bound; selects overlapping observation windows")
    p_allocs.add_argument("--end", help="ISO-8601 upper bound; selects overlapping observation windows")
    p_allocs.add_argument("--service", help="Only show shares for this service name")
    p_allocs.add_argument(
        "--policy",
        help=f"Only show shares from this policy id (supported: {policy_ids})",
    )
    p_allocs.set_defaults(func=cmd_allocations)

    p_export = sub.add_parser(
        "export",
        help="Export observations, allocation details or run summaries as deterministic CSV",
    )
    export_sub = p_export.add_subparsers(dest="export_kind", required=True)
    p_exp_obs = export_sub.add_parser(
        "observations",
        help="Export stored observations with reported/normalized values, method, evidence class and identity",
    )
    _common_db(p_exp_obs)
    p_exp_obs.add_argument("--start", help="ISO-8601 lower bound; selects overlapping observation windows")
    p_exp_obs.add_argument("--end", help="ISO-8601 upper bound; selects overlapping observation windows")
    p_exp_obs.add_argument("--source", help="Only observations from this source")
    p_exp_obs.add_argument("--host", help="Only observations whose target host_name or host_id matches")
    p_exp_obs.add_argument("--container-id", help="Only observations whose target container_id matches")
    p_exp_obs.add_argument("--service", help="Only observations whose target service_name matches")
    p_exp_obs.add_argument(
        "--measurement-type",
        choices=["energy", "power", "carbon_emissions", "carbon_intensity"],
    )
    p_exp_obs.add_argument(
        "--evidence-class",
        choices=["measured", "estimated", "allocated", "synthetic"],
    )
    p_exp_obs.add_argument(
        "--out", help="write the CSV to this file instead of stdout (prints a JSON summary); - means stdout"
    )
    p_exp_obs.set_defaults(func=cmd_export)

    p_exp_runs = export_sub.add_parser(
        "allocation-runs", help="Export one summary per retained allocation run in creation order"
    )
    _common_db(p_exp_runs)
    p_exp_runs.add_argument("--start", help="ISO-8601 lower bound for overlapping run windows")
    p_exp_runs.add_argument("--end", help="ISO-8601 upper bound for overlapping run windows")
    p_exp_runs.add_argument("--policy", help=f"Only runs with this policy id (supported: {policy_ids})")
    p_exp_runs.add_argument("--run-id", help="Export the summary of one retained allocation run")
    p_exp_runs.add_argument(
        "--out", help="write the CSV to this file instead of stdout (prints a JSON summary); - means stdout"
    )
    p_exp_runs.set_defaults(func=cmd_export)

    p_exp_alloc = export_sub.add_parser(
        "allocations",
        help="Export current allocation shares (one policy per observation; never summed across policies)",
    )
    _common_db(p_exp_alloc)
    p_exp_alloc.add_argument("--start", help="ISO-8601 lower bound; selects overlapping observation windows")
    p_exp_alloc.add_argument("--end", help="ISO-8601 upper bound; selects overlapping observation windows")
    p_exp_alloc.add_argument("--service", help="Only shares allocated to this service")
    p_exp_alloc.add_argument(
        "--policy",
        help=f"Only shares from this policy id (supported: {policy_ids})",
    )
    p_exp_alloc.add_argument("--source", help="Only shares derived from observations of this source")
    p_exp_alloc.add_argument(
        "--run-id",
        help="Export only the archived shares of this allocation run instead of current shares",
    )
    p_exp_alloc.add_argument(
        "--out", help="write the CSV to this file instead of stdout (prints a JSON summary); - means stdout"
    )
    p_exp_alloc.set_defaults(func=cmd_export)

    p_exp_unattr = export_sub.add_parser(
        "unattributed",
        help="Export current unattributed energy slices per observation window and policy",
    )
    _common_db(p_exp_unattr)
    p_exp_unattr.add_argument("--start", help="ISO-8601 lower bound; selects overlapping observation windows")
    p_exp_unattr.add_argument("--end", help="ISO-8601 upper bound; selects overlapping observation windows")
    p_exp_unattr.add_argument("--service", help="Only slices whose observation target service label matches")
    p_exp_unattr.add_argument(
        "--policy",
        help=f"Only slices from this policy id (supported: {policy_ids})",
    )
    p_exp_unattr.add_argument("--source", help="Only slices derived from observations of this source")
    p_exp_unattr.add_argument(
        "--run-id",
        help="Export only the unattributed slices recorded in this allocation run's payload",
    )
    p_exp_unattr.add_argument(
        "--out", help="write the CSV to this file instead of stdout (prints a JSON summary); - means stdout"
    )
    p_exp_unattr.set_defaults(func=cmd_export)

    p_exp_traces = export_sub.add_parser(
        "traces",
        help="Export stored trace summaries with correlation counts and current allocated joules",
    )
    _common_db(p_exp_traces)
    p_exp_traces.add_argument("--start", help="ISO-8601 lower bound (inclusive) for span start_time")
    p_exp_traces.add_argument("--end", help="ISO-8601 upper bound (inclusive) for span end_time")
    p_exp_traces.add_argument("--service", help="Only traces containing at least one span from this service")
    p_exp_traces.add_argument("--status", choices=["ok", "error"], help="Filter traces by status")
    p_exp_traces.add_argument(
        "--search", help="Case-insensitive substring match against span names (max 120 chars)"
    )
    p_exp_traces.add_argument(
        "--order",
        choices=["asc", "desc"],
        default="desc",
        help="Sort by trace start_time ('desc' newest first or 'asc' oldest first; ties broken by trace_id)",
    )
    p_exp_traces.add_argument(
        "--out", help="write the CSV to this file instead of stdout (prints a JSON summary); - means stdout"
    )
    p_exp_traces.set_defaults(func=cmd_export)

    p_prune = sub.add_parser(
        "prune",
        help="Delete stored rows strictly older than --older-than (operator retention tool)",
    )
    _common_db(p_prune)
    p_prune.add_argument(
        "--older-than",
        required=True,
        help=f"delete rows older than this duration before --now ({DURATION_HELP})",
    )
    p_prune.add_argument(
        "--now",
        help="anchor time (ISO-8601) used with --older-than; defaults to the current UTC time",
    )
    p_prune.add_argument(
        "--dry-run",
        action="store_true",
        help="count rows that would be deleted without changing the database",
    )
    p_prune.add_argument(
        "--vacuum",
        action="store_true",
        help="rebuild the SQLite file after deleting rows (may need free disk space; never run on a backup)",
    )
    p_prune.set_defaults(func=cmd_prune)

    p_sci = sub.add_parser("sci", help="SCI calculation")
    sci_sub = p_sci.add_subparsers(dest="sci_command", required=True)
    p_calc = sci_sub.add_parser("calculate", help="Calculate an SCI report from explicit inputs")
    _common_db(p_calc)
    p_calc.add_argument("--request", help="JSON file (or - for stdin) matching SCICalculationRequest")
    p_calc.add_argument("--boundary")
    p_calc.add_argument("--functional-unit")
    p_calc.add_argument("--r", type=float, help="functional unit count R")
    p_calc.add_argument("--period-start")
    p_calc.add_argument("--period-end")
    p_calc.add_argument("--energy-kwh", type=float)
    p_calc.add_argument("--energy-source")
    p_calc.add_argument("--energy-class", default="measured")
    p_calc.add_argument("--intensity", type=float, help="grid carbon intensity")
    p_calc.add_argument("--intensity-source")
    p_calc.add_argument("--intensity-class", default="estimated")
    p_calc.add_argument("--embodied-g", type=float)
    p_calc.add_argument("--embodied-source")
    p_calc.add_argument("--embodied-class", default="estimated")
    p_calc.add_argument("--assumption", action="append")
    p_calc.add_argument("--format", choices=["json", "markdown"], default="json")
    p_calc.set_defaults(func=cmd_sci_calculate)
    p_sci_export = sci_sub.add_parser("export", help="Export a stored SCI report")
    p_sci_export.add_argument("report_id", help="Stored SCI report ID")
    _common_db(p_sci_export)
    p_sci_export.add_argument("--format", choices=["markdown", "json"], default="markdown")
    p_sci_export.set_defaults(func=cmd_sci_export)

    p_adapters = sub.add_parser("adapters", help="List measurement source integrations")
    p_adapters.set_defaults(func=cmd_adapters)

    p_demo = sub.add_parser("demo", help="Demo helpers")
    demo_sub = p_demo.add_subparsers(dest="demo_command", required=True)
    p_seed = demo_sub.add_parser("seed", help="Seed the SYNTHETIC demonstration dataset")
    _common_db(p_seed)
    p_seed.add_argument(
        "--reset", action="store_true", help="delete existing spans/observations/allocations/reports first"
    )
    p_seed.add_argument("--windows", type=int, default=8)
    p_seed.add_argument("--window-minutes", type=int, default=5)
    p_seed.add_argument("--seed", type=int, default=20261227)
    p_seed.add_argument("--now", help="anchor time (ISO-8601); defaults to now")
    p_seed.set_defaults(func=cmd_demo_seed)

    p_status = sub.add_parser("status", help="Show storage status")
    _common_db(p_status)
    p_status.set_defaults(func=cmd_status)

    p_backup = sub.add_parser(
        "backup",
        help="Write a verified SQLite snapshot using the online backup API (creates parent directories)",
    )
    p_backup.add_argument("destination", help="Destination path for the SQLite snapshot file")
    _common_db(p_backup)
    p_backup.add_argument(
        "--force",
        action="store_true",
        help="Overwrite the destination file if it already exists",
    )
    p_backup.set_defaults(func=cmd_backup)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
