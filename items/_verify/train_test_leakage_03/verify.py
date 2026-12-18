#!/usr/bin/env python3
"""Execution-verify train_test_leakage_03.

flawed: accuracy with channel ranking computed over every wafer
fixed:  identical, with the ranking computed on the training wafers only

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
METRIC = re.compile(r"test_accuracy=([0-9.]+)")
SHAPE = re.compile(r"^(?!.*test_accuracy=([0-9.]+))(\w+=.+)$", re.M)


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
        "unit": "accuracy",
        "detail": {
            "selected_on_all_wafers": leaky,
            "selected_on_train_wafers": clean,
            "delta": round(leaky - clean, 4),
            "flawed_output": leaky_lines,
            "fixed_output": clean_lines,
            "note": "Three of the 1500 channels are genuinely informative. Ranking channels by correlation with scrap over all 400 wafers lets the 40 kept channels include noise channels chosen because they happen to track the held-out labels. Ranking on the training wafers only costs 0.150 accuracy.",
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
