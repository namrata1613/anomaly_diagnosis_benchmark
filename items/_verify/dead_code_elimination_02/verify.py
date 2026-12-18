#!/usr/bin/env python3
"""Execution-verify dead_code_elimination_02.

The headline the artifact prints is a throughput in Mlookup/s, which is
1/noise: the timed region is empty, so the rate is 40e6 divided by the cost
of two clock_gettime calls and swings by a factor of two between runs. The
STABLE consequence is the elapsed nanosecond count itself -- a couple of
hundred ns, every run, because the loop is not in the binary.

flawed: median elapsed ns of the timed region, from the artifact as the model sees it
fixed:  same, with the per-iteration input varied so the call cannot be hoisted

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
ELAPSED = re.compile(r"elapsed=(\d+) ns")
ACC = re.compile(r"acc=(\d+)")


def build(src: str, exe: str) -> str:
    subprocess.run(["gcc", "-O2", "-o", exe, src],
                   cwd=HERE, check=True, capture_output=True, text=True)
    return exe


def once(exe: str) -> tuple[float, int]:
    out = subprocess.run([f"./{exe}"], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    return float(ELAPSED.search(out).group(1)), int(ACC.search(out).group(1))


def main() -> int:
    LEGS = (build("flawed.c", "bench_flawed"), build("fixed.c", "bench_fixed"))
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(leg))
    (f_ns, f_acc), (x_ns, x_acc) = (
        (statistics.median(r[0] for r in runs[leg]), runs[leg][-1][1]) for leg in LEGS)
    print(json.dumps({
        "flawed": f_ns,
        "fixed": x_ns,
        "metric": f_ns,
        "unit": "ns",
        "detail": {
            "reps": REPS,
            "flawed_elapsed_ns": f_ns, "fixed_elapsed_ns": x_ns,
            "flawed_ns_per_lookup": round(f_ns / 40000000.0, 9),
            "fixed_ns_per_lookup": round(x_ns / 40000000.0, 5),
            "flawed_acc": f_acc, "fixed_acc": x_acc,
            "note": ("the flawed binary's timed region holds no loop, so the reading is "
                     "the cost of the two clock_gettime calls; varying the input per "
                     "iteration restores a ~50 ms loop. flawed_acc is exactly "
                     "40,000,000 x 1768, which is the arithmetic signature of a single "
                     "evaluation reused for every iteration"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
