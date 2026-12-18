#!/usr/bin/env python3
"""Execution-verify warmup_caching_02.

Both legs are the SAME function called with a different profile index, so the
two calls are byte-identical machine code over byte-identical data and cost the
same in steady state. Whatever separates them is therefore warm-up, not work.

flawed: the speedup the artifact prints, median of REPS runs
fixed:  identical, with calibration() forced before the first timestamp

Both binaries run inside every repetition, after one discarded repetition, so
neither leg absorbs a CPU frequency ramp or a cold first process (T6-Q13).
"""
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
REPS = 7
SPEEDUP = re.compile(r"speedup=([0-9.]+)x")
LEGS_RE = re.compile(r"legacy=([0-9.]+) ms tuned=([0-9.]+) ms")
CHECKS = re.compile(r"checks=([0-9./]+)")


def build(src: str, exe: str) -> str:
    subprocess.run(["g++", "-O2", "-std=c++17", "-o", exe, src],
                   cwd=HERE, check=True, capture_output=True, text=True)
    return exe


def once(exe: str) -> tuple[float, float, float, str]:
    out = subprocess.run([f"./{exe}"], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    m = LEGS_RE.search(out)
    return (float(SPEEDUP.search(out).group(1)), float(m.group(1)), float(m.group(2)),
            CHECKS.search(out).group(1))


def summarise(runs: list[tuple[float, float, float, str]]) -> dict:
    sp = [r[0] for r in runs]
    return {"speedup": round(statistics.median(sp), 3),
            "legacy_ms": round(statistics.median(r[1] for r in runs), 2),
            "tuned_ms": round(statistics.median(r[2] for r in runs), 2),
            "speedup_min": min(sp), "speedup_max": max(sp), "checks": runs[-1][3]}


def main() -> int:
    LEGS = (build("flawed.cpp", "bench_flawed"), build("fixed.cpp", "bench_fixed"))
    for warm in LEGS:
        once(warm)
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(leg))
    f, x = (summarise(runs[leg]) for leg in LEGS)
    print(json.dumps({
        "flawed": f["speedup"], "fixed": x["speedup"],
        "metric": f["speedup"], "unit": "x",
        "detail": {
            "reps": REPS, "discarded_warmup_reps": 1,
            "cold_static": f, "primed_static": x,
            "checks_identical": f["checks"] == x["checks"],
            "note": ("the two legs print the same pair of check sums in both builds, so "
                     "they do the same work; forcing the function-local static to be "
                     "constructed before the first timestamp collapses the speedup to "
                     "parity, which is the honest answer -- the tuned profile is not faster"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
