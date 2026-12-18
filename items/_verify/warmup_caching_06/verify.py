#!/usr/bin/env python3
"""Execution-verify warmup_caching_06.

Both legs run the SAME aggregate against the SAME table with no index, so each
is a full scan of 500,000 rows and they cost the same in steady state. The
printed row counts confirm the two desks are the same size to within one row.

flawed: the speedup the artifact prints, median of REPS runs
fixed:  identical, with checkout() forced before the first timestamp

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
LEGS_RE = re.compile(r"rates=([0-9.]+) ms credit=([0-9.]+) ms")
ROWS = re.compile(r"rows=([0-9/]+)")


def once(script: str) -> tuple[float, float, float, str]:
    out = subprocess.run([sys.executable, script], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    m = LEGS_RE.search(out)
    return (float(SPEEDUP.search(out).group(1)), float(m.group(1)), float(m.group(2)),
            ROWS.search(out).group(1))


def summarise(runs: list[tuple[float, float, float, str]]) -> dict:
    sp = [r[0] for r in runs]
    return {"speedup": round(statistics.median(sp), 3),
            "rates_ms": round(statistics.median(r[1] for r in runs), 2),
            "credit_ms": round(statistics.median(r[2] for r in runs), 2),
            "speedup_min": min(sp), "speedup_max": max(sp), "rows": runs[-1][3]}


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
            "cold_session": f, "primed_session": x,
            "rows_identical": f["rows"] == x["rows"],
            "note": ("the module-level session is opened and loaded by whichever report "
                     "runs first; checking it out before the clock starts returns the two "
                     "reports to parity, so the rates/credit difference was never about "
                     "the desks"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
