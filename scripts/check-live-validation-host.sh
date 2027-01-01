#!/usr/bin/env bash
# Read-only Linux host prerequisite check for live Kepler/Scaphandre validation.
#
# Usage: bash scripts/check-live-validation-host.sh
#
# This is a check only, not validation: it does not start an exporter, read
# energy counters, or claim live hardware support. It prints the host facts
# that usually block validation (missing RAPL/powercap or BTF) and a short
# pass/fail summary. Exit status is 0 when both RAPL and BTF look present,
# 1 otherwise, so it can gate a later validation run.
set -uo pipefail

pass=0
fail=0

report() {
  # report <PASS|FAIL> <label> <detail>
  printf '%s %s: %s\n' "$1" "$2" "$3"
  if [ "$1" = "PASS" ]; then
    pass=$((pass + 1))
  else
    fail=$((fail + 1))
  fi
}

echo "kernel: $(uname -sr 2>/dev/null || echo unknown)"
echo "architecture: $(uname -m 2>/dev/null || echo unknown)"

# RAPL / powercap
echo "powercap paths:"
if [ -d /sys/class/powercap ]; then
  found=0
  for path in /sys/class/powercap/*; do
    [ -e "$path" ] || continue
    echo "  $path"
    found=1
  done
  if [ "$found" -eq 1 ]; then
    report PASS RAPL "/sys/class/powercap is present"
  else
    report FAIL RAPL "/sys/class/powercap exists but is empty"
  fi
else
  report FAIL RAPL "/sys/class/powercap is missing (common on WSL2/VMs)"
fi

# BTF
if [ -r /sys/kernel/btf/vmlinux ]; then
  echo "btf: /sys/kernel/btf/vmlinux"
  report PASS BTF "/sys/kernel/btf/vmlinux is readable"
elif [ -r /proc/sys/kernel/btf/vmlinux ]; then
  echo "btf: /proc/sys/kernel/btf/vmlinux"
  report PASS BTF "/proc/sys/kernel/btf/vmlinux is readable"
else
  report FAIL BTF "no readable vmlinux BTF (checked /sys/kernel/btf and /proc/sys/kernel/btf)"
fi

# cgroup v2 (informational)
if [ -f /sys/fs/cgroup/cgroup.controllers ]; then
  echo "cgroup: v2 (/sys/fs/cgroup/cgroup.controllers present)"
else
  echo "cgroup: v2 not detected (/sys/fs/cgroup/cgroup.controllers missing)"
fi

# Unprivileged eBPF setting (informational)
if [ -r /proc/sys/kernel/unprivileged_bpf_disabled ]; then
  echo "unprivileged_bpf_disabled: $(cat /proc/sys/kernel/unprivileged_bpf_disabled)"
else
  echo "unprivileged_bpf_disabled: unknown (/proc/sys/kernel/unprivileged_bpf_disabled unreadable)"
fi

echo "summary: $pass passed, $fail failed (check only, not live validation)"
[ "$fail" -eq 0 ]
