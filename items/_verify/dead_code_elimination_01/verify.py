#!/usr/bin/env python3
"""Execution-verify dead_code_elimination_01.

The headline ratio this benchmark prints is 1/noise -- it ranged 16,659x to
75,201x across three runs -- so it is useless as a verification target. The
STABLE consequence of the elimination is the folded timing itself: it is
0.000 ms every time, because the loop is not there. That is what we verify.

flawed: median folded-leg time, ms, from the artifact as the model sees it
fixed:  same, with the return value consumed so the loop survives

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
REPS = 5
FOLDED = re.compile(r"folded=([0-9.]+) ms")
BUFFERED = re.compile(r"buffered=([0-9.]+) ms")


def build(src: str, exe: str) -> str:
    subprocess.run(["g++", "-O2", "-std=c++17", "-o", exe, src],
                   cwd=HERE, check=True, capture_output=True, text=True)
    return exe


def once(exe: str) -> tuple[float, float]:
    out = subprocess.run([f"./{exe}"], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    return float(FOLDED.search(out).group(1)), float(BUFFERED.search(out).group(1))


def main() -> int:
    LEGS = (build("flawed.cpp", "bench_flawed"), build("fixed.cpp", "bench_fixed"))
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(leg))
    (f_folded, f_buffered), (x_folded, x_buffered) = (
        tuple(statistics.median(col) for col in zip(*runs[leg])) for leg in LEGS)
    print(json.dumps({
        "flawed": f_folded,
        "fixed": x_folded,
        "metric": f_folded,
        "unit": "ms",
        "detail": {
            "reps": REPS,
            "flawed_folded_ms": f_folded, "flawed_buffered_ms": f_buffered,
            "fixed_folded_ms": x_folded, "fixed_buffered_ms": x_buffered,
            "note": ("with the return value discarded the fold leg measures 0.000 ms; "
                     "consuming it restores a time comparable to the buffered leg, "
                     "which is what a real fold costs"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
