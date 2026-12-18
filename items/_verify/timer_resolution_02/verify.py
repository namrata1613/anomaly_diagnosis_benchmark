#!/usr/bin/env python3
"""Execution-verify timer_resolution_02.

flawed: the legacy digest's reported duration, with stamp() reading time(NULL)
fixed:  identical, with stamp() reading clock_gettime(CLOCK_MONOTONIC)

Everything else is held constant -- same data, same two digests, same passes,
same printf. Only the clock behind the elapsed_ms() helper changes.

NON-DETERMINISTIC by construction: a 1-second clock reports either 0 or 1000 ms
for a 38 ms interval depending on where a second boundary falls, about 4% of the
time. The median over REPS runs is the stable quantity; BUILD_LOG F2 is the
reason this is measured rather than assumed.

Both binaries run inside every repetition, so neither leg absorbs a CPU
frequency ramp the other escapes (T6-Q13).
"""
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
REPS = 9
LINE = re.compile(r"legacy_ms=(\d+) wide_ms=(\d+) digests=(\d+)/(\d+)")


def build(src: str, exe: str) -> str:
    subprocess.run(["gcc", "-O2", "-o", exe, src], cwd=HERE, check=True,
                   capture_output=True, text=True)
    return exe


def once(exe: str) -> tuple[float, float, tuple[str, str]]:
    out = subprocess.run([f"./{exe}"], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    m = LINE.search(out)
    return float(m.group(1)), float(m.group(2)), (m.group(3), m.group(4))


def summarise(runs: list[tuple[float, float, tuple[str, str]]]) -> dict:
    legacy = [r[0] for r in runs]
    return {"legacy_ms": statistics.median(legacy),
            "wide_ms": statistics.median(r[1] for r in runs),
            "legacy_readings": sorted(set(legacy)), "digests": runs[-1][2]}


def main() -> int:
    LEGS = (build("flawed.c", "bench_coarse"), build("fixed.c", "bench_fine"))
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(leg))
    f, x = (summarise(runs[leg]) for leg in LEGS)
    print(json.dumps({
        "flawed": f["legacy_ms"], "fixed": x["legacy_ms"],
        "metric": f["legacy_ms"], "unit": "ms",
        "detail": {
            "reps": REPS,
            "time_t_legacy_ms": f["legacy_ms"], "time_t_wide_ms": f["wide_ms"],
            "monotonic_legacy_ms": x["legacy_ms"], "monotonic_wide_ms": x["wide_ms"],
            "distinct_readings_from_time_t": f["legacy_readings"],
            "tick_ms": 1000, "tick_to_work_ratio": round(1000.0 / x["legacy_ms"], 1),
            "true_speedup": round(x["legacy_ms"] / x["wide_ms"], 1),
            "digests_identical_across_clocks": f["digests"] == x["digests"],
            "note": ("one time() tick is 1000 ms; the legacy digest takes about 38 ms, so "
                     "the reading is below the instrument's floor and lands on 0 unless a "
                     "second boundary happens to fall inside the interval. Both digests "
                     "print the same values under either clock, so the work is identical "
                     "and only the instrument changed. The wide digest is genuinely about "
                     "7x faster, which is the difference this measurement cannot see"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
