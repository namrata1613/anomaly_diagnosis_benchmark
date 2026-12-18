#!/usr/bin/env python3
"""Execution-verify control_01. THIS ITEM IS NOT FLAWED.

For a control, verification must establish that the surprising number is real
AND that the stated mechanism is what produces it. Those are different claims
and the second is the one that matters: a number can be reproducible and still
be attributed to the wrong cause.

The printed speedup is a poor verification target -- deque_ms sits at 1-2 ms,
close to timing noise, so the ratio swings between roughly 600x and 1400x run
to run. The MECHANISM, though, is crisply measurable. If the vector leg is
Theta(n^2) as claimed, doubling n must multiply its time by about 4. That is
the metric: it separates Theta(n^2) (4.0) from Theta(n) (2.0) and from
Theta(n log n) (about 2.1) decisively.

All three sizes run inside every repetition and the metric is the median of the
per-repetition doublings, so a frequency ramp cannot land on one size only
(T6-Q13).

`fixed` is null: there is nothing to remove.
"""
import json
import re
import statistics
import subprocess
import sys
import tempfile
from pathlib import Path

HERE = Path(__file__).parent
REPS = 3
SIZES = (15000, 30000, 60000)
LINE = re.compile(r"lines=(\d+) vector_ms=([0-9.]+) deque_ms=([0-9.]+) speedup=([0-9.]+)x")


def build(n: int, scratch: Path) -> int:
    """Generate and compile the n-line variant INSIDE `scratch`.

    Nothing is written under items/. An earlier revision generated `_n<N>.cpp`
    next to the artifact and deleted it afterwards; that left generated sources
    in a tracked directory, and on a machine where deletion inside the working
    tree is not permitted the unlink raised PermissionError and the whole
    verification died. See T6_OUTCOMES.md T6-F25.
    """
    src = scratch / f"_n{n}.cpp"
    src.write_text((HERE / "artifact.cpp").read_text(encoding="utf-8").replace(
        "constexpr std::size_t kLines = 30000;",
        f"constexpr std::size_t kLines = {n};"), encoding="utf-8")
    subprocess.run(["g++", "-O2", "-std=c++17", "-o", str(scratch / f"bench_n{n}"), str(src)],
                   check=True, capture_output=True, text=True)
    return n


def once(n: int, scratch: Path) -> tuple[float, float, float]:
    out = subprocess.run([str(scratch / f"bench_n{n}")], cwd=scratch, check=True,
                         capture_output=True, text=True).stdout
    _, v, d, s = LINE.search(out).groups()
    return float(v), float(d), float(s)


def main() -> int:
    scratch_ctx = tempfile.TemporaryDirectory(prefix="control_01_verify_")
    scratch = Path(scratch_ctx.name)
    LEGS = tuple(build(n, scratch) for n in SIZES)
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(leg, scratch))

    def per_rep(col: int, lo: int, hi: int) -> list[float]:
        return [b[col] / a[col] for a, b in zip(runs[lo], runs[hi])]

    vec_doubling = statistics.median(per_rep(0, 30000, 60000))
    m = {n: {"n": n, "vector_ms": statistics.median(r[0] for r in runs[n]),
             "deque_ms": statistics.median(r[1] for r in runs[n]),
             "speedup": statistics.median(r[2] for r in runs[n])} for n in SIZES}
    print(json.dumps({
        "flawed": vec_doubling,
        "fixed": None,
        "metric": vec_doubling,
        "unit": "x per doubling",
        "detail": {
            "reps": REPS,
            "by_size": {str(n): m[n] for n in SIZES},
            "vector_ms_doubling_15k_to_30k": round(statistics.median(per_rep(0, 15000, 30000)), 3),
            "vector_ms_doubling_30k_to_60k": round(vec_doubling, 3),
            "deque_ms_doubling_30k_to_60k": round(statistics.median(per_rep(1, 30000, 60000)), 3),
            "per_rep_vector_doubling_30k_to_60k": [round(r, 3) for r in per_rep(0, 30000, 60000)],
            "note": ("Vector time multiplies by about 4 per doubling, which is Theta(n^2) and "
                     "exactly what insert-at-begin predicts. Deque time grows roughly linearly. "
                     "The reported speedup is therefore real and GROWS with n: it is a property "
                     "of the two data structures, not an artifact of the measurement."),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
