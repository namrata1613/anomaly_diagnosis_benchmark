#!/usr/bin/env python3
"""Execution-verify train_test_leakage_01.

flawed: test accuracy under a random ROW split
fixed:  identical pipeline under a split by customer, so no customer's
        snapshots appear on both sides

Everything else is held constant: same seed, same data, same classifier, same
test fraction. The only difference is the unit the split is taken over, so the
accuracy delta is attributable to the leak and nothing else.

Both runs are deterministic, so one repetition is sufficient and REPS is 1.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
ACC = re.compile(r"test_accuracy=([0-9.]+)")
ROWS = re.compile(r"customers=(\d+) rows=(\d+) train=(\d+) test=(\d+)")


def run(script: str) -> tuple[float, tuple]:
    out = subprocess.run([sys.executable, script], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    return float(ACC.search(out).group(1)), ROWS.search(out).groups()


def main() -> int:
    leaky, shape = run("flawed.py")
    clean, _ = run("fixed.py")
    customers, rows, train, test = (int(v) for v in shape)
    print(json.dumps({
        "flawed": leaky,
        "fixed": clean,
        "metric": leaky,
        "unit": "accuracy",
        "detail": {
            "row_split_accuracy": leaky,
            "customer_split_accuracy": clean,
            "delta": round(leaky - clean, 4),
            "customers": customers, "rows": rows,
            "snapshots_per_customer": rows // customers,
            "train_rows": train, "test_rows": test,
            "note": ("Each customer contributes 5 jittered snapshots sharing one label. A "
                     "random row split puts roughly 3.5 of them in train for every one in "
                     "test, so 3-NN retrieves a near-copy of the test row and recovers its "
                     "label. Splitting by customer removes that and costs 0.137 accuracy."),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
