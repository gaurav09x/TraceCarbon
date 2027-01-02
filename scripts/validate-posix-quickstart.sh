#!/usr/bin/env bash
# Repeatable clean-container check of the README POSIX quick-start (PyPI install).
#
# Usage from the repository root with a Docker daemon available:
#   docker run --rm -i python:3.12-slim bash -s < scripts/validate-posix-quickstart.sh
#
# Optional overrides: TRACECARBON_VERSION (default 0.3.0), TRACECARBON_PORT (default 8420).
# The script installs the published wheel, seeds the synthetic demo, serves the API and
# built web UI, then reads the read-only allocation-run endpoints with urllib. It makes
# no live hardware, energy or network validation claim beyond the PyPI download.
set -euo pipefail

VERSION="${TRACECARBON_VERSION:-0.3.0}"
PORT="${TRACECARBON_PORT:-8420}"
WORK="$(mktemp -d)"
SERVER_PID=""
cleanup() {
  if [ -n "$SERVER_PID" ]; then
    kill "$SERVER_PID" 2>/dev/null || true
    wait "$SERVER_PID" 2>/dev/null || true
  fi
  rm -rf "$WORK"
}
trap cleanup EXIT

cd "$WORK"
python3 -m venv .venv
.venv/bin/python -m pip install --quiet --disable-pip-version-check "tracecarbon-otel[api,demo]==${VERSION}"
.venv/bin/python -c 'import sys; print("python", sys.version.split()[0])'
.venv/bin/tracecarbon --version
.venv/bin/tracecarbon demo seed --db data/tracecarbon.db --reset
.venv/bin/tracecarbon serve --db data/tracecarbon.db --host 127.0.0.1 --port "$PORT" > server.log 2>&1 &
SERVER_PID=$!

.venv/bin/python - "$PORT" <<'PY'
import json
import sys
import time
import urllib.request

port = sys.argv[1]
base = f"http://127.0.0.1:{port}"
deadline = time.time() + 30
while True:
    try:
        with urllib.request.urlopen(f"{base}/api/v1/health", timeout=2) as response:
            health = json.load(response)
        break
    except Exception:
        if time.time() > deadline:
            raise SystemExit("server did not become healthy in 30 s")
        time.sleep(0.5)

with urllib.request.urlopen(f"{base}/", timeout=5) as response:
    root_status = response.status
    root_body = response.read().decode("utf-8", "replace")
assert root_status == 200, root_status
assert "TraceCarbon" in root_body, "root page does not contain TraceCarbon"
print(
    "HEALTH",
    health["status"],
    health["version"],
    "ROOT",
    root_status,
    "title",
    "<title>" in root_body,
)

with urllib.request.urlopen(f"{base}/api/v1/allocations/runs", timeout=5) as response:
    runs = json.load(response)
assert runs["runs"], "expected at least one seeded allocation run"
print("RUNS", len(runs["runs"]))

run_id = runs["runs"][0]["run_id"]
with urllib.request.urlopen(f"{base}/api/v1/allocations/runs/{run_id}?limit=5", timeout=5) as response:
    detail = json.load(response)
assert detail["run"]["run_id"] == run_id, detail
assert len(detail["allocations"]) <= 5, detail
print("DETAIL", detail["run"]["policy"], detail["total"], len(detail["allocations"]))
PY
echo "POSIX_QUICKSTART_OK"
