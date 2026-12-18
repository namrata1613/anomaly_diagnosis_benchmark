#!/usr/bin/env python3
"""Execution-verify timer_resolution_01.

Metric is p50 per-order encode latency in MICROSECONDS.

flawed: measured with Date.now(), which advances in whole milliseconds
fixed:  the identical loop measured with performance.now()

p50 is used rather than p99 or max because it is the statistic the coarse
clock collapses most reliably: max is dominated by real GC pauses (2-3 ms),
which this clock CAN see, and those are genuine, not artifacts.

Both scripts run inside every repetition, so neither leg absorbs a CPU
frequency ramp the other escapes (T6-Q13).
"""
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
REPS = 7
P50 = re.compile(r"p50_ms=([0-9.eE+-]+)")
MAXMS = re.compile(r"max_ms=([0-9.eE+-]+)")


def once(script: str) -> tuple[float, float]:
    out = subprocess.run(["node", script], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    return (float(P50.search(out).group(1)) * 1000.0,     # ms -> us
            float(MAXMS.search(out).group(1)) * 1000.0)


def main() -> int:
    LEGS = ("flawed.js", "fixed.js")
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(leg))
    (coarse_p50, coarse_max), (fine_p50, fine_max) = (
        tuple(statistics.median(col) for col in zip(*runs[leg])) for leg in LEGS)
    print(json.dumps({
        "flawed": coarse_p50,
        "fixed": fine_p50,
        "metric": coarse_p50,
        "unit": "us",
        "detail": {
            "reps": REPS,
            "date_now_p50_us": coarse_p50, "date_now_max_us": coarse_max,
            "performance_now_p50_us": fine_p50, "performance_now_max_us": fine_max,
            "tick_to_work_ratio": round(1000.0 / fine_p50, 1) if fine_p50 else None,
            "note": ("One Date.now() tick is 1000 us; one encode takes about "
                     f"{fine_p50:.1f} us. The percentiles are not small, they are "
                     "below the instrument's floor. The multi-millisecond max is a real "
                     "GC pause -- the only event this clock is coarse enough to resolve."),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
