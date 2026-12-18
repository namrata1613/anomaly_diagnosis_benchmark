#!/usr/bin/env python3
"""Execution-verify warmup_caching_03.

The two timed passes value the SAME book over the SAME trades, so in steady
state they cost the same. Both print an identical pv, which is the check that
the second pass is not quietly doing less.

flawed: the speedup the artifact prints, median of REPS runs
fixed:  identical, with CurveCache._bootstrapped cleared between the passes

Both scripts run inside every repetition, after one discarded repetition, so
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
LEGS_RE = re.compile(r"overnight=([0-9.]+) ms intraday=([0-9.]+) ms")
PV = re.compile(r"pv=([0-9./]+)")


def once(script: str) -> tuple[float, float, float, str]:
    out = subprocess.run([sys.executable, script], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    m = LEGS_RE.search(out)
    return (float(SPEEDUP.search(out).group(1)), float(m.group(1)), float(m.group(2)),
            PV.search(out).group(1))


def summarise(runs: list[tuple[float, float, float, str]]) -> dict:
    sp = [r[0] for r in runs]
    return {"speedup": round(statistics.median(sp), 3),
            "overnight_ms": round(statistics.median(r[1] for r in runs), 2),
            "intraday_ms": round(statistics.median(r[2] for r in runs), 2),
            "speedup_min": min(sp), "speedup_max": max(sp), "pv": runs[-1][3]}


def main() -> int:
    LEGS = ("flawed.py", "fixed.py")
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
            "shared_class_dict": f, "cleared_class_dict": x,
            "pv_identical": f["pv"] == x["pv"],
            "note": ("the class-level dict survives instance creation, so the second "
                     "CurveCache() reuses the first one's bootstrapped factors; clearing "
                     "it between passes returns the two passes to parity"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
