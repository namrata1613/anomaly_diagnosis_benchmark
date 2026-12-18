#!/usr/bin/env python3
"""Execution-verify timer_resolution_04.

flawed: p50 admission latency read from CLOCK_MONOTONIC_COARSE
fixed:  identical, with CLOCK_MONOTONIC -- a one-token diff

clock_getres reports CLOCK_MONOTONIC at 1 ns and CLOCK_MONOTONIC_COARSE at
1,000,000 ns on this kernel, so the coarse clock cannot resolve anything under
a millisecond. Admission costs about 3.5 us.

The interesting consequence is not that the percentiles read 0. It is that the
coarse clock MANUFACTURES a tail: about 70 of 20,000 samples straddle a tick
and read a full 1000 us, so the data looks bimodal. Under the fine clock no
sample exceeds 1 ms at all.

Both binaries run inside every repetition, so neither leg absorbs a CPU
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
LINE = re.compile(r"p50_us=(\d+) p95_us=(\d+) p99_us=(\d+) max_us=(\d+) samples_over_1ms=(\d+)")


def build(src: str, exe: str) -> str:
    subprocess.run(["g++", "-O2", "-std=c++17", "-o", exe, src], cwd=HERE, check=True,
                   capture_output=True, text=True)
    return exe


def once(exe: str) -> tuple[float, ...]:
    out = subprocess.run([f"./{exe}"], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    return tuple(float(v) for v in LINE.search(out).groups())


def summarise(runs: list[tuple[float, ...]]) -> dict:
    p50, p95, p99, mx, over = (statistics.median(col) for col in zip(*runs))
    return {"p50_us": p50, "p95_us": p95, "p99_us": p99, "max_us": mx,
            "samples_over_1ms": over}


def main() -> int:
    LEGS = (build("flawed.cpp", "bench_coarse"), build("fixed.cpp", "bench_fine"))
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(leg))
    f, x = (summarise(runs[leg]) for leg in LEGS)
    print(json.dumps({
        "flawed": f["p50_us"], "fixed": x["p50_us"],
        "metric": f["p50_us"], "unit": "us",
        "detail": {
            "reps": REPS, "coarse": f, "monotonic": x,
            "tick_us": 1000, "tick_to_work_ratio": round(1000.0 / x["p50_us"], 1),
            "manufactured_tail_samples": f["samples_over_1ms"],
            "real_tail_samples": x["samples_over_1ms"],
            "note": ("the coarse clock reports a full 1000 us for every sample that "
                     "straddles a tick, about 70 of 20,000, so the latency distribution "
                     "looks bimodal with a 1 ms tail. Under CLOCK_MONOTONIC no sample "
                     "exceeds 1 ms at all: the tail does not exist, it is the instrument's "
                     "quantisation appearing as data"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
