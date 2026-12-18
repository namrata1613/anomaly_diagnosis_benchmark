#!/usr/bin/env python3
"""Execution-verify warmup_caching_05.

Both legs call the SAME function over the SAME 400,000 samples and differ only
in the quantile requested, which costs the same to compute. Both print the same
mean, which is the check that the second call is not operating on less data.

flawed: the speedup the artifact prints, median of REPS runs
fixed:  identical, with one tiny priming call before the first timestamp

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
LEGS_RE = re.compile(r"p95_call=([0-9.]+) ms p99_call=([0-9.]+) ms")
MEAN = re.compile(r"mean=([0-9.]+)")


def once(script: str) -> tuple[float, float, float, str]:
    out = subprocess.run([sys.executable, script], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    m = LEGS_RE.search(out)
    return (float(SPEEDUP.search(out).group(1)), float(m.group(1)), float(m.group(2)),
            MEAN.search(out).group(1))


def summarise(runs: list[tuple[float, float, float, str]]) -> dict:
    sp = [r[0] for r in runs]
    return {"speedup": round(statistics.median(sp), 3),
            "p95_call_ms": round(statistics.median(r[1] for r in runs), 2),
            "p99_call_ms": round(statistics.median(r[2] for r in runs), 2),
            "speedup_min": min(sp), "speedup_max": max(sp), "mean": runs[-1][3]}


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
            "cold_import": f, "primed_import": x,
            "mean_identical": f["mean"] == x["mean"],
            "note": ("the import statement inside tail_latency runs on the first call "
                     "only; a priming call on eight samples pays it and returns the two "
                     "timed calls to parity. the spread on the flawed speedup is wider "
                     "than the other items in this family because the cost being "
                     "measured is a module import, which depends on page-cache state"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
