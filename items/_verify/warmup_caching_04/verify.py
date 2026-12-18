#!/usr/bin/env python3
"""Execution-verify warmup_caching_04.

Both legs are the SAME function called with a different tier filter, over the
same inventory and the same probe sequence, so they cost the same in steady
state. The printed accrued pair is identical in both builds.

flawed: the speedup the artifact prints, median of REPS runs
fixed:  identical, with bySku() forced before the first timestamp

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
LEGS_RE = re.compile(r"retail=([0-9.]+) ms wholesale=([0-9.]+) ms")
ACC = re.compile(r"accrued=([0-9/]+)")


def once(script: str) -> tuple[float, float, float, str]:
    out = subprocess.run(["node", script], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    m = LEGS_RE.search(out)
    return (float(SPEEDUP.search(out).group(1)), float(m.group(1)), float(m.group(2)),
            ACC.search(out).group(1))


def summarise(runs: list[tuple[float, float, float, str]]) -> dict:
    sp = [r[0] for r in runs]
    return {"speedup": round(statistics.median(sp), 3),
            "retail_ms": round(statistics.median(r[1] for r in runs), 2),
            "wholesale_ms": round(statistics.median(r[2] for r in runs), 2),
            "speedup_min": min(sp), "speedup_max": max(sp), "accrued": runs[-1][3]}


def main() -> int:
    LEGS = ("flawed.js", "fixed.js")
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
            "cold_catalogue": f, "primed_catalogue": x,
            "accrued_identical": f["accrued"] == x["accrued"],
            "note": ("the catalogue Map and its sort are built inside the first pricing "
                     "pass; priming it before the clock starts returns the two passes to "
                     "parity, so the retail/wholesale difference was never about tiers"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
