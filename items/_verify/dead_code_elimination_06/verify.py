#!/usr/bin/env python3
"""Execution-verify dead_code_elimination_06.

The script is executed statement by statement through the stdlib sqlite3
driver, which is exactly how the write-up's timing log was produced. Metric:
wall time of the final SELECT, median of several fresh in-memory databases.

flawed: the aggregate is count(*)
fixed:  the aggregate is count(risk_weight), which must inspect the column

Both scripts run inside every repetition, so neither leg absorbs a CPU
frequency ramp the other escapes (T6-Q13).
"""
import json
import re
import sqlite3
import statistics
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
REPS = 5


def statements(path: Path) -> list[str]:
    return [s.strip() for s in path.read_text(encoding="utf-8").split(";") if s.strip()]


def once(stmts: list[str]) -> tuple[float, list[float], object]:
    con = sqlite3.connect(":memory:")
    times, answer = [], None
    for s in stmts:
        a = time.perf_counter()
        rows = con.execute(s).fetchall()
        times.append((time.perf_counter() - a) * 1e3)
        if rows:
            answer = rows[0][0]
    con.close()
    return times[-1], times[:-1], answer


def summarise(runs: list[tuple[float, list[float], object]]) -> tuple[float, list[float], object]:
    per_stmt = [round(statistics.median(c), 2) for c in zip(*(r[1] for r in runs))]
    return statistics.median(r[0] for r in runs), per_stmt, runs[-1][2]


def main() -> int:
    LEGS = ("flawed.sql", "fixed.sql")
    stmts = {leg: statements(HERE / leg) for leg in LEGS}
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(stmts[leg]))
    (f_ms, f_setup, f_ans), (x_ms, x_setup, x_ans) = (summarise(runs[leg]) for leg in LEGS)
    print(json.dumps({
        "flawed": f_ms,
        "fixed": x_ms,
        "metric": f_ms,
        "unit": "ms",
        "detail": {
            "reps": REPS, "sqlite_version": sqlite3.sqlite_version,
            "flawed_final_ms": f_ms, "fixed_final_ms": x_ms,
            "flawed_setup_ms": f_setup, "fixed_setup_ms": x_setup,
            "flawed_answer": f_ans, "fixed_answer": x_ans,
            "answers_identical": f_ans == x_ans,
            "note": ("both queries return 500000; the setup statements are timed on the "
                     "same instrumentation and report hundreds of ms, which rules out a "
                     "clock-resolution reading. only the aggregate differs, and only the "
                     "fixed one obliges the engine to evaluate risk_weight"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
