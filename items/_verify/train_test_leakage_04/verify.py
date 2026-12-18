#!/usr/bin/env python3
"""Execution-verify train_test_leakage_04.

flawed: holdout r2 under a random split of a time-ordered series
fixed:  identical, with the split taken chronologically

Both variants are fully seeded and deterministic, so one repetition suffices.
Everything except the one line that moves is held constant: same seed, same
data, same estimator, same test fraction.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
METRIC = re.compile(r"holdout_r2=(-?[0-9.]+)")
SHAPE = re.compile(r"^(?!.*holdout_r2=(-?[0-9.]+))(\w+=.+)$", re.M)


def run(script: str) -> tuple[float, list]:
    out = subprocess.run([sys.executable, script], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    return float(METRIC.search(out).group(1)), [m.strip() for m in out.strip().splitlines()]


def main() -> int:
    leaky, leaky_lines = run("flawed.py")
    clean, clean_lines = run("fixed.py")
    print(json.dumps({
        "flawed": leaky,
        "fixed": clean,
        "metric": leaky,
        "unit": "r2",
        "detail": {
            "random_split_r2": leaky,
            "chronological_split_r2": clean,
            "delta": round(leaky - clean, 4),
            "flawed_output": leaky_lines,
            "fixed_output": clean_lines,
            "note": "The series is a random walk, so neighbouring intervals are nearly equal. A random split puts the interval either side of almost every test point into training, and the nearest-neighbour forecast interpolates between them. Splitting chronologically forces the model to extrapolate past the end of what it has seen, which is what it will be asked to do in production, and the r2 falls below zero.",
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
