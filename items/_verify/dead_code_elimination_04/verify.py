#!/usr/bin/env python3
"""Execution-verify dead_code_elimination_04.

Both variants are run exactly as the write-up says the benchmark was run:
`python3 -O`. The generation stage is timed on the same clock in both and
reports ~0.8 s, which is what rules out a clock-resolution reading.

flawed: median rollup_ms, from the artifact as the model sees it
fixed:  same, with the call moved out of the assert statement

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
ROLL = re.compile(r"rollup=([0-9.]+) ms")
GEN = re.compile(r"generate=([0-9.]+) ms")


def once(src: str) -> tuple[float, float]:
    out = subprocess.run([sys.executable, "-O", src], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    return float(ROLL.search(out).group(1)), float(GEN.search(out).group(1))


def main() -> int:
    LEGS = ("flawed.py", "fixed.py")
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(leg))
    (f_roll, f_gen), (x_roll, x_gen) = (
        tuple(statistics.median(col) for col in zip(*runs[leg])) for leg in LEGS)
    print(json.dumps({
        "flawed": f_roll,
        "fixed": x_roll,
        "metric": f_roll,
        "unit": "ms",
        "detail": {
            "reps": REPS, "interpreter_flags": "-O",
            "flawed_rollup_ms": f_roll, "fixed_rollup_ms": x_roll,
            "flawed_generate_ms": f_gen, "fixed_generate_ms": x_gen,
            "note": ("under -O the whole assert statement is removed from the bytecode, "
                     "so the call inside it never happens; the generate stage is timed on "
                     "the same perf_counter and reports ~0.8 s in both variants"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
