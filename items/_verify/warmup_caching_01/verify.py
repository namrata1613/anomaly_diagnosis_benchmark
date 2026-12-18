#!/usr/bin/env python3
"""Execution-verify warmup_caching_01.

flawed: bigram_speedup as the artifact reports it, both passes sharing one
        warm memo table
fixed:  identical, with canonical.cache_clear() between the two passes

The de-flawed number lands slightly BELOW 1x, which is the honest result:
count_pairs does strictly more work than count_tokens, so once both passes pay
the same stemming cost the bigram pass is marginally slower. The entire
reported speedup is the memo table, not the algorithm.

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
REPS = 5
SPEEDUP = re.compile(r"bigram_speedup=([0-9.]+)x")
UNI = re.compile(r"unigram_ms=([0-9.]+)")
BI = re.compile(r"bigram_ms=([0-9.]+)")


def once(script: str) -> tuple[float, float, float]:
    out = subprocess.run([sys.executable, script], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    return (float(SPEEDUP.search(out).group(1)), float(UNI.search(out).group(1)),
            float(BI.search(out).group(1)))


def summarise(runs: list[tuple[float, float, float]]) -> dict:
    sp, uni, bi = (statistics.median(col) for col in zip(*runs))
    return {"speedup": sp, "unigram_ms": uni, "bigram_ms": bi}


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
        "flawed": f["speedup"],
        "fixed": x["speedup"],
        "metric": f["speedup"],
        "unit": "x",
        "detail": {
            "reps": REPS, "discarded_warmup_reps": 1,
            "shared_cache": f, "cleared_cache": x,
            "note": ("With the memo table shared, the first pass pays stemming for all 4000 "
                     "distinct tokens and the second pays none. Clearing it between passes "
                     "drops the speedup to roughly 0.94x -- below 1x, because the bigram pass "
                     "genuinely does more work."),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
