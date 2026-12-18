#!/usr/bin/env python3
"""Execution-verify train_test_leakage_06.

flawed: recall with the class balancing applied before the split
fixed:  identical, with balancing applied to the training rows only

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
METRIC = re.compile(r"test_recall=([0-9.]+)")
SHAPE = re.compile(r"^(?!.*test_recall=([0-9.]+))(\w+=.+)$", re.M)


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
        "unit": "recall",
        "detail": {
            "oversampled_then_split": leaky,
            "split_then_oversampled": clean,
            "delta": round(leaky - clean, 4),
            "flawed_output": leaky_lines,
            "fixed_output": clean_lines,
            "note": "The balancing step copies each failure row several times with small jitter. Copies of the same original unit then land on both sides of the split, so the nearest neighbour of a held-out failure is usually a jittered copy of itself. Balancing the training rows only -- the same remedy, applied after the split -- drops recall from 1.0 to 0.317.",
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
