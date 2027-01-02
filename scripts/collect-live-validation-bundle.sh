#!/usr/bin/env bash
# Collect non-secret host facts for a Kepler/Scaphandre live-validation report (issue #16).
#
# Usage:
#   bash scripts/collect-live-validation-bundle.sh <output-dir> [tracecarbon-db]
#
# This helper does not run an exporter, read energy counters, or sanitize measurement
# snapshots. It only writes host prerequisites, tool versions, the optional TraceCarbon
# database counts, and a checklist/record template into <output-dir>. Review every file
# for hostnames, paths, user names and other sensitive values before attaching it to an
# issue. See docs/LIVE_VALIDATION.md.
set -euo pipefail

if [ "$#" -lt 1 ] || [ "$#" -gt 2 ]; then
  echo "usage: $0 <output-dir> [tracecarbon-db]" >&2
  exit 2
fi

out_dir=$1
db_path=${2:-}
script_dir=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)
mkdir -p "$out_dir"

{
  echo "collected_at_utc: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "kernel: $(uname -sr 2>/dev/null || echo unknown)"
  echo "architecture: $(uname -m 2>/dev/null || echo unknown)"
  if [ -r /etc/os-release ]; then
    grep -E '^(PRETTY_NAME|ID|VERSION_ID)=' /etc/os-release || true
  fi
  if [ -d /sys/class/powercap ]; then
    echo "powercap: present"
    ls -1 /sys/class/powercap 2>/dev/null | sed 's/^/  /' || true
  else
    echo "powercap: missing"
  fi
  if [ -r /sys/kernel/btf/vmlinux ] || [ -r /proc/sys/kernel/btf/vmlinux ]; then
    echo "btf: present"
  else
    echo "btf: missing"
  fi
} > "$out_dir/environment.txt"

bash "$script_dir/check-live-validation-host.sh" > "$out_dir/host-check.txt" 2>&1 || true

{
  echo "tracecarbon: $(tracecarbon --version 2>&1 || echo 'not on PATH')"
  echo "kepler: $(kepler --version 2>&1 | head -n 1 || echo 'not on PATH')"
  echo "scaphandre: $(scaphandre --version 2>&1 | head -n 1 || echo 'not on PATH')"
  echo "prometheus: $(prometheus --version 2>&1 | head -n 1 || echo 'not on PATH')"
  echo "promtool: $(promtool --version 2>&1 | head -n 1 || echo 'not on PATH')"
  echo "docker: $(docker version --format '{{.Server.Version}}' 2>&1 || echo 'not available')"
} > "$out_dir/tool-versions.txt"

if [ -n "$db_path" ]; then
  {
    echo "# Review before sharing: this output includes the database path."
    tracecarbon status --db "$db_path" 2>&1 || true
  } > "$out_dir/tracecarbon-status.txt"
fi

cat > "$out_dir/REVIEW_BEFORE_SHARING.txt" <<'EOF'
Review every file in this directory before attaching it to issue #16.

This bundle contains host facts and tool versions only. It does NOT include
measurement snapshots and does NOT sanitize them. Snapshots, scrape configs,
status output and observation exports can contain hostnames, node/pod/container
names, namespaces, process command lines, usernames or absolute paths.

Replace those with stable placeholders (host-a, pod-a, container-a) while keeping
metric names, label keys, timestamps and values intact. Remove tokens, API keys,
URL credentials and email addresses. Re-import a sanitized snapshot once to
confirm it still parses. Use the record template in docs/LIVE_VALIDATION.md and
state clearly that fixture or synthetic data is not live validation.
EOF

cat > "$out_dir/record-template.md" <<'EOF'
### Live validation record

- Date (UTC):
- Host / OS / kernel / arch / bare metal or VM:
- RAPL/powercap path and readable: yes/no
- BTF/eBPF available: yes/no
- Kepler version / flags:
- Scaphandre version / flags:
- Prometheus version / scrape interval / config notes:
- Workload (container/process, sanitized name, run window):
- Commands run: (exact `tracecarbon fetch ...` lines)
- `tracecarbon status` output:
- Stored rows (source, adapter, measurement_type, evidence_class, quality):
- Fetcher summaries (series/samples/inserted/duplicates):
- Sanitized captures attached:
- Mismatches / limitations observed:
- Fixture tests added (if any):
EOF

echo "bundle written to $out_dir"
echo "Files: environment.txt host-check.txt tool-versions.txt REVIEW_BEFORE_SHARING.txt record-template.md"
if [ -n "$db_path" ]; then
  echo "Also: tracecarbon-status.txt (review before sharing)"
fi
echo "This is a helper bundle, not live validation. Sanitize before attaching to issue #16."
