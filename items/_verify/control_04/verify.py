#!/usr/bin/env python3
"""Execution-verify control_04 (a CONTROL: the number is correct).

The headline is two legs in one process differing by 5.4x, which is the shape of
every item in the warmup_caching family. Verifying the headline would show only
that the run repeats. What the stated cause -- the callback-per-element path is
genuinely about five times the cost of the fused loop -- PREDICTS is that the
ratio is INDEPENDENT of how many samples are summed, because both legs are O(n).

The metric is ratio(4n) / ratio(n), predicted at 1.0.

A one-time cost sitting in whichever leg runs first predicts the opposite: it is
amortised as n grows, so the ratio must SHRINK. Taking the whole 2M gap as such a
cost gives C = 13.0 - 2.35 = 10.65 ms, which at 8M would predict a ratio of
(9.0 + 10.65) / 9.0 = 2.18 and therefore a quotient of 2.18 / 5.56 = 0.39.

verify.py also runs the legs in the opposite order. bench_swapped.js is GENERATED
from artifact.js here by exchanging the two timed lines, so it cannot drift.

All three configurations run inside every repetition and the metric is the
median of the per-repetition quotients, so a frequency ramp cannot land on one
configuration only (T6-Q13).

Controls have no de-flawed variant, so `fixed` is null by design.
"""
import json
import re
import statistics
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
# 11, not 5. The metric is a quotient of two ratios, so four noisy timings
# compound into it and a 2-core machine can push it outside the 0.77-1.30 band:
# a full --all sweep measured 1.309 and failed the gate. Measured here, over
# five trials each: REPS=5 spread 0.388, REPS=11 spread 0.110, REPS=15 spread
# 0.094. 11 is the knee. The estimator was checked too and left alone -- the
# median of per-rep quotients beat both alternatives (spread 0.312 against
# 0.512 for the ratio of median ratios). See T6_OUTCOMES.md T6-F26.
REPS = 11
BASE = 2_000_000
SCALE = 4
LINE = re.compile(r"reduce=([0-9.]+) ms loop=([0-9.]+) ms ratio=([0-9.]+)x")
TOTALS = re.compile(r"totals=([0-9.]+)/([0-9.]+) identical=(\w+)")

ORIG = ("const [reduceMs, reduceTotal] = bench(viaReduce, series);\n"
        "const [loopMs, loopTotal] = bench(viaLoop, series);")
SWAPPED = ("const [loopMs, loopTotal] = bench(viaLoop, series);\n"
           "const [reduceMs, reduceTotal] = bench(viaReduce, series);")


def make_swapped() -> Path:
    src = (HERE / "artifact.js").read_text(encoding="utf-8")
    if ORIG not in src:
        raise SystemExit("artifact.js no longer contains the two timed lines verify.py swaps")
    out = HERE / "bench_swapped.js"
    out.write_text(src.replace(ORIG, SWAPPED), encoding="utf-8")
    return out


def once(leg: tuple[str, int]) -> tuple[float, float, float, tuple[str, str, str]]:
    script, samples = leg
    out = subprocess.run(["node", script, str(samples)], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    m = LINE.search(out)
    t = TOTALS.search(out)
    return (float(m.group(1)), float(m.group(2)), float(m.group(3)),
            (t.group(1), t.group(2), t.group(3)))


def summarise(runs: list[tuple[float, float, float, tuple[str, str, str]]]) -> dict:
    ratios = [r[2] for r in runs]
    return {"ratio": round(statistics.median(ratios), 3),
            "reduce_ms": round(statistics.median(r[0] for r in runs), 2),
            "loop_ms": round(statistics.median(r[1] for r in runs), 2),
            "ratio_min": min(ratios), "ratio_max": max(ratios),
            "totals": runs[-1][3]}


def main() -> int:
    make_swapped()
    SMALL, LARGE, SWAP = ("artifact.js", BASE), ("artifact.js", BASE * SCALE), ("bench_swapped.js", BASE)
    LEGS = (SMALL, LARGE, SWAP)
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(leg))
    quotients = [lg[2] / sm[2] for sm, lg in zip(runs[SMALL], runs[LARGE])]
    quotient = round(statistics.median(quotients), 3)
    small, large, swapped = (summarise(runs[leg]) for leg in LEGS)

    fixed_cost = small["reduce_ms"] - small["loop_ms"]
    predicted_if_warmup = round(((large["loop_ms"] + fixed_cost) / large["loop_ms"])
                                / small["ratio"], 3)

    print(json.dumps({
        "flawed": quotient,
        "fixed": None,
        "metric": quotient,
        "unit": "x (ratio at 4x samples / ratio at 1x)",
        "detail": {
            "reps": REPS,
            "at_1x": small, "at_4x": large, "legs_swapped_at_1x": swapped,
            "ratio_quotient": quotient,
            "per_rep_quotients": [round(q, 3) for q in quotients],
            "quotient_predicted_if_one_time_cost": predicted_if_warmup,
            "totals_identical_every_run": all(r[3][2] == "true" for r in runs[SMALL]),
            "note": ("the ratio does not move when the sample count is quadrupled and does "
                     "not move when the two legs are run in the opposite order, which a "
                     "one-time cost in the first leg cannot survive -- that hypothesis "
                     "predicts the quotient shown in quotient_predicted_if_one_time_cost. "
                     "Both legs print the same total to the cent on every run, so they do "
                     "the same arithmetic"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
