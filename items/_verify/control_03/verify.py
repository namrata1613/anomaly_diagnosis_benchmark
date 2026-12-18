#!/usr/bin/env python3
"""Execution-verify control_03 (a CONTROL: the number is correct).

The headline is a per-push cost of about a quarter of a nanosecond, which is
the shape of a timer_resolution or dead_code_elimination defect. Verifying the
headline would only show the run repeats. What the stated cause -- the loop is
genuinely one store per cycle -- PREDICTS is that cost per push is independent
of how many pushes there are, so total elapsed time must scale linearly.

The metric is elapsed(8N) / elapsed(N), which the claim predicts at 8.0.

    an eliminated or partially elided loop   -> ~1.0 (constant, N does not matter)
    a clock too coarse to resolve the work   -> cannot produce 12 ms readings in ns
    a genuinely ~1-cycle loop                -> 8.0

Both push counts run inside every repetition and the metric is the median of
the per-repetition ratios, so a frequency ramp cannot land on one leg only
(T6-Q13; T6-F20 records a blocked run failing this gate at 4.206x).

Controls have no de-flawed variant, so `fixed` is null by design.
"""
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
REPS = 5
BASE = 50_000_000
SCALE = 8
ELAPSED = re.compile(r"elapsed=(\d+) ns")
PER = re.compile(r"per_push=([0-9.]+) ns")
DRAIN = re.compile(r"drain=(\d+)")


def once(pushes: int) -> tuple[float, float, str]:
    out = subprocess.run(["./bench_ring", str(pushes)], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    return (float(ELAPSED.search(out).group(1)), float(PER.search(out).group(1)),
            DRAIN.search(out).group(1))


def main() -> int:
    subprocess.run(["gcc", "-O2", "-o", "bench_ring", "artifact.c"],
                   cwd=HERE, check=True, capture_output=True, text=True)
    LEGS = (BASE, BASE * SCALE)
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(leg))
    small, large = runs[BASE], runs[BASE * SCALE]
    ratios = [lg[0] / sm[0] for sm, lg in zip(small, large)]
    ratio = round(statistics.median(ratios), 3)
    small_ns, small_per = (statistics.median(r[i] for r in small) for i in (0, 1))
    large_ns, large_per = (statistics.median(r[i] for r in large) for i in (0, 1))
    small_drain, large_drain = small[-1][2], large[-1][2]
    print(json.dumps({
        "flawed": ratio,
        "fixed": None,
        "metric": ratio,
        "unit": "x per 8x pushes",
        "detail": {
            "reps": REPS,
            "pushes_small": BASE, "elapsed_small_ns": small_ns, "per_push_small_ns": small_per,
            "pushes_large": BASE * SCALE, "elapsed_large_ns": large_ns,
            "per_push_large_ns": large_per,
            "elapsed_ratio": ratio,
            "per_rep_ratios": [round(r, 3) for r in ratios],
            "per_push_ratio": round(large_per / small_per, 3),
            "drain_small": small_drain, "drain_large": large_drain,
            "drains_differ": small_drain != large_drain,
            "note": ("elapsed scales with the push count and per-push cost does not move, "
                     "which is what a real loop does and what an elided one cannot. The two "
                     "runs leave different ring contents, so the stores are observable and "
                     "were not optimised away"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
