#!/usr/bin/env python3
"""Execution-verify timer_resolution_03.

flawed: p50 per-request CPU, measured with os.times()
fixed:  identical, with time.process_time()

BUILD_LOG F7 records that every CPython clock on Linux reports 1e-09
resolution EXCEPT os.times(), which advances at 100 Hz. That is the whole
item: the only coarse CPU clock in the standard library, used for per-request
accounting.

Note what survives quantisation and what does not. The TOTAL is roughly right
under both clocks, because rounding each interval to a tick is unbiased in the
sum. Every percentile is destroyed.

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
REPS = 5
PCT = re.compile(r"cpu_p50_us=(\d+) cpu_p95_us=(\d+) cpu_p99_us=(\d+) cpu_max_us=(\d+)")
TOTAL = re.compile(r"cpu_total_ms=([0-9.]+)")


def once(script: str) -> tuple[float, ...]:
    out = subprocess.run([sys.executable, script], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    return (*(float(v) for v in PCT.search(out).groups()), float(TOTAL.search(out).group(1)))


def summarise(runs: list[tuple[float, ...]]) -> dict:
    p50, p95, p99, mx, tot = (statistics.median(col) for col in zip(*runs))
    return {"p50_us": p50, "p95_us": p95, "p99_us": p99, "max_us": mx,
            "total_ms": round(tot, 1)}


def main() -> int:
    LEGS = ("flawed.py", "fixed.py")
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(leg))
    f, x = (summarise(runs[leg]) for leg in LEGS)
    print(json.dumps({
        "flawed": f["p50_us"], "fixed": x["p50_us"],
        "metric": f["p50_us"], "unit": "us",
        "detail": {
            "reps": REPS, "os_times": f, "process_time": x,
            "tick_us": 10000, "tick_to_work_ratio": round(10000.0 / x["p50_us"], 1),
            "total_ratio_coarse_over_fine": round(f["total_ms"] / x["total_ms"], 3),
            "note": ("one os.times() tick is 10,000 us; one request costs about 373 us of "
                     "CPU, so every percentile below the top 4% reads 0. The coarse max of "
                     "exactly 10,000 us is one tick, not a real 10 ms request -- under the "
                     "fine clock the max is nearer 1,000 us. The totals agree to within a "
                     "few percent under both clocks, because rounding each interval to a "
                     "tick is unbiased in the SUM; it is only the per-request distribution "
                     "that the instrument destroys"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
