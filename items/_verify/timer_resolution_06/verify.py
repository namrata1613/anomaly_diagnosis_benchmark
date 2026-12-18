#!/usr/bin/env python3
"""Execution-verify timer_resolution_06.

flawed: p50 from a histogram whose bucket width is 1 ms (UNIT_NS = 1e6)
fixed:  identical, with UNIT_NS = 1e3 -- a one-constant diff

The clock is process.hrtime.bigint() in BOTH variants and is nanosecond-
resolution in both. Nothing about the timer changes. What changes is the width
of the bucket the reading is rounded into before it is ever stored, which is
why `buckets_populated` is the load-bearing number: 1 under the flawed build,
because all 12,000 samples land in bucket 0, against about 110 under the fixed
one.

This item is one half of the matched pair `zero_reading_wrong_fix` with
timer_resolution_01: same family, same zero-percentile consequence, and the
correct fix differs. Raising the clock resolution is right on _01 and does
nothing here.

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
HEAD = re.compile(r"operations=(\d+) checksum=(\d+) buckets_populated=(\d+)")
PCT = re.compile(r"p50_us=([0-9.]+) p95_us=([0-9.]+) p99_us=([0-9.]+) p999_us=([0-9.]+)")


def once(script: str) -> tuple[tuple[float, ...], float, str]:
    out = subprocess.run(["node", script], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    h = HEAD.search(out)
    return tuple(float(v) for v in PCT.search(out).groups()), float(h.group(3)), h.group(2)


def summarise(runs: list[tuple[tuple[float, ...], float, str]]) -> dict:
    p50, p95, p99, p999 = (statistics.median(col) for col in zip(*(r[0] for r in runs)))
    return {"p50_us": p50, "p95_us": p95, "p99_us": p99, "p999_us": p999,
            "buckets_populated": statistics.median(r[1] for r in runs),
            "checksum": runs[-1][2]}


def main() -> int:
    LEGS = ("flawed.js", "fixed.js")
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(leg))
    f, x = (summarise(runs[leg]) for leg in LEGS)
    print(json.dumps({
        "flawed": f["p50_us"], "fixed": x["p50_us"],
        "metric": f["p50_us"], "unit": "us",
        "detail": {
            "reps": REPS, "ms_buckets": f, "us_buckets": x,
            "clock": "process.hrtime.bigint() in BOTH variants, nanosecond resolution",
            "bucket_width_us_flawed": 1000, "bucket_width_us_fixed": 1,
            "bucket_to_work_ratio": round(1000.0 / x["p50_us"], 1),
            "checksum_identical": f["checksum"] == x["checksum"],
            "note": ("the clock is identical in both builds and is not the defect. One "
                     "bucket is 1000 us wide and one operation costs about 22 us, so every "
                     "sample rounds into bucket 0 and buckets_populated is 1 -- the whole "
                     "distribution collapses before it is stored. Narrowing the bucket "
                     "while leaving the clock untouched recovers p50=22, p99 near 65 and "
                     "about 110 populated buckets"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
