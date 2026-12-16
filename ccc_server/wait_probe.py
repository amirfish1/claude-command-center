# Copyright (c) 2026 Amir Fish. All rights reserved.
# SPDX-License-Identifier: FSL-1.1-MIT
"""Say what a slow, mostly off-CPU stretch of one thread was waiting on.

Linux only. Every reading is optional: a missing file drops its field.
"""


def _read(path):
    try:
        with open(path, encoding="ascii") as handle:
            return handle.read()
    except (OSError, ValueError):
        return ""


def snapshot():
    """Cumulative counters for the calling thread and the host."""
    counters = {}
    for line in _read("/proc/thread-self/io").splitlines():
        name, _, value = line.partition(":")
        if name in ("read_bytes", "write_bytes"):
            counters["disk_" + name.split("_")[0] + "_mb"] = int(value) / 1e6
    fields = _read("/proc/thread-self/schedstat").split()
    if len(fields) == 3:
        counters["run_queue_ms"] = int(fields[1]) / 1e6
    for resource in ("io", "memory"):
        # "some avg10=.. avg60=.. avg300=.. total=<microseconds>"
        first = _read("/proc/pressure/" + resource).partition("\n")[0]
        if first.startswith("some ") and "total=" in first:
            counters["host_" + resource + "_stall_ms"] = int(first.rpartition("total=")[2]) / 1e3
    return counters


def since(start):
    """What changed since ``start = snapshot()``, rounded for telemetry."""
    return {name: round(value - start[name], 1)
            for name, value in snapshot().items() if name in start}
