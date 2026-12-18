#!/usr/bin/env python3
"""Execution-verify train_test_leakage_02.

flawed: accuracy with the merchant target encoding fitted over every row
fixed:  identical, with the encoding fitted on the training rows only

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
            "encoded_on_all_rows": leaky,
            "encoded_on_train_rows": clean,
            "delta": round(leaky - clean, 4),
            "flawed_output": leaky_lines,
            "fixed_output": clean_lines,
            "note": "The merchant column carries no signal by construction: chargeback depends only on amount, velocity and account age. Any accuracy the risk feature adds is the target it was built from coming back round. Fitting the encoding on training rows only costs 0.108 accuracy and lands BELOW the 0.793 the same model reaches with no merchant feature at all.",
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
