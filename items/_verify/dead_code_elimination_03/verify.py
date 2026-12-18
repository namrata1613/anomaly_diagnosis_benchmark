#!/usr/bin/env python3
"""Execution-verify dead_code_elimination_03.

Metric: the printed build time in microseconds, median of several runs.
Both legs print an identical dc sum, so the bank they produce is identical;
the only thing that moves is WHEN the 262,144 quadrature evaluations happen.

flawed: cutoff is a literal, so the constexpr builder is evaluated at compile
        time and the timed region covers only a copy of the finished table
fixed:  cutoff arrives at run time, so the same builder has to execute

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
BUILD = re.compile(r"build=([0-9.]+) us")
DC = re.compile(r"dc=([0-9.eE+-]+)")


def build(src: str, exe: str) -> str:
    subprocess.run(["g++", "-O2", "-std=c++17", "-o", exe, src],
                   cwd=HERE, check=True, capture_output=True, text=True)
    return exe


def once(exe: str) -> tuple[float, str]:
    out = subprocess.run([f"./{exe}"], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    return float(BUILD.search(out).group(1)), DC.search(out).group(1)


def main() -> int:
    LEGS = (build("flawed.cpp", "bench_flawed"), build("fixed.cpp", "bench_fixed"))
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(leg))
    (f_us, f_dc), (x_us, x_dc) = (
        (statistics.median(r[0] for r in runs[leg]), runs[leg][-1][1]) for leg in LEGS)
    print(json.dumps({
        "flawed": f_us,
        "fixed": x_us,
        "metric": f_us,
        "unit": "us",
        "detail": {
            "reps": REPS,
            "flawed_build_us": f_us, "fixed_build_us": x_us,
            "flawed_dc": f_dc, "fixed_dc": x_dc, "dc_identical": f_dc == x_dc,
            "evaluations": 256 * 1024,
            "flawed_evals_per_second": round(256 * 1024 / (f_us * 1e-6)),
            "fixed_evals_per_second": round(256 * 1024 / (x_us * 1e-6)),
            "note": ("identical dc sums confirm both binaries end up with the same bank; "
                     "the flawed timing covers only the copy of a table the compiler had "
                     "already finished, the fixed timing covers the integration itself"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
