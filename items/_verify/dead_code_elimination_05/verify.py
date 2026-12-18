#!/usr/bin/env python3
"""Execution-verify dead_code_elimination_05.

Metric: the printed `stage` interval in nanoseconds, median of several runs.
Both variants print an identical frame count and checksum, so the same work
is done either way -- what moves is whether it falls inside the timed region.

flawed: t1 is taken immediately after the pipeline is constructed
fixed:  t1 is taken after the pipeline has been drained

Both scripts run inside every repetition, so neither leg absorbs a CPU
frequency ramp the other escapes (T6-Q13).
"""
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
REPS = 5
STAGE = re.compile(r"stage=(\d+) ns")
CHECK = re.compile(r"checksum=(\d+)")


def once(src: str) -> tuple[float, str]:
    out = subprocess.run(["node", src], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    return float(STAGE.search(out).group(1)), CHECK.search(out).group(1)


def main() -> int:
    LEGS = ("flawed.js", "fixed.js")
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(leg))
    (f_ns, f_chk), (x_ns, x_chk) = (
        (statistics.median(r[0] for r in runs[leg]), runs[leg][-1][1]) for leg in LEGS)
    print(json.dumps({
        "flawed": f_ns,
        "fixed": x_ns,
        "metric": f_ns,
        "unit": "ns",
        "detail": {
            "reps": REPS,
            "flawed_stage_ns": f_ns, "fixed_stage_ns": x_ns,
            "flawed_ns_per_frame": round(f_ns / 3000000.0, 6),
            "fixed_ns_per_frame": round(x_ns / 3000000.0, 3),
            "checksum_identical": f_chk == x_chk, "checksum": f_chk,
            "note": ("identical checksums confirm both variants decode all 3,000,000 "
                     "frames; the flawed reading covers only the construction of a "
                     "generator object, which does no work until it is iterated"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
