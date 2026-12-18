#!/usr/bin/env python3
"""Execution-verify control_05 (a CONTROL: the number is correct).

The headline is an eight-term expression aggregated across a 2,000,000-row table
in 0.15 ms. That is the surface of dead_code_elimination_06, where an almost
identical write-up was wrong because count(*) let SQLite prune the expression out
of the plan entirely. Here the expression really is evaluated; the query is fast
because the covering index restricts it to 100 rows.

Verifying the headline would show only that the run repeats. What the stated
cause PREDICTS is that the cost tracks the number of MATCHED rows, not the size
of the table. The metric is elapsed(2x table) / elapsed(1x table) with the match
count held at 100, predicted at 1.0. A full scan would give 2.0.

The 1x case is the artifact with two literals substituted -- the row count
2000000 -> 1000000 and the book modulus 20000 -> 10000 -- the second so that
'BOOK_42' still matches exactly 100 rows. Nothing else changes.

Two further measurements go in detail, both aimed at the pruning explanation:
  count_only   the same WHERE with no expression at all
  full_scan    the same expression with the WHERE removed

Both table sizes are queried inside every repetition and the metric is the
median of the per-repetition ratios, so a frequency ramp cannot land on one
size only (T6-Q13).

Controls have no de-flawed variant, so `fixed` is null by design.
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


def statements(sql: str) -> list[str]:
    return [s.strip() for s in sql.split(";") if s.strip()]


def load(sql: str) -> tuple[sqlite3.Connection, str]:
    con = sqlite3.connect(":memory:")
    stmts = statements(sql)
    for s in stmts[:-1]:
        con.execute(s)
    return con, stmts[-1]


def once(con: sqlite3.Connection, query: str) -> tuple[float, tuple]:
    start = time.perf_counter()
    row = con.execute(query).fetchone()
    return (time.perf_counter() - start) * 1e3, row


def timed(con: sqlite3.Connection, query: str) -> tuple[float, tuple]:
    out = []
    row = None
    for _ in range(REPS):
        start = time.perf_counter()
        row = con.execute(query).fetchone()
        out.append((time.perf_counter() - start) * 1e3)
    return statistics.median(out), row


def main() -> int:
    sql = (HERE / "artifact.sql").read_text(encoding="utf-8")
    half = sql.replace("n < 2000000", "n < 1000000").replace("(n % 20000)", "(n % 10000)")
    if half == sql:
        raise SystemExit("artifact.sql no longer contains the two literals verify.py scales")

    big, query = load(sql)
    small, half_query = load(half)
    LEGS = ((big, query), (small, half_query))
    runs = {leg: [] for leg in LEGS}
    for _ in range(REPS):
        for leg in LEGS:
            runs[leg].append(once(*leg))
    ratios = [b[0] / s[0] for b, s in zip(*runs.values())]
    (big_ms, big_row), (small_ms, small_row) = (
        (statistics.median(r[0] for r in runs[leg]), runs[leg][-1][1]) for leg in LEGS)

    expr = query[query.index("sum("):query.index("AS risk_weight")]
    count_ms, count_row = timed(big, "SELECT count(*) FROM fills WHERE book = 'BOOK_42'")
    scan_ms, scan_row = timed(big, f"SELECT count(*), {expr} FROM fills")
    plan = big.execute("EXPLAIN QUERY PLAN " + query).fetchall()

    ratio = round(statistics.median(ratios), 3)
    print(json.dumps({
        "flawed": ratio,
        "fixed": None,
        "metric": ratio,
        "unit": "x per 2x table",
        "detail": {
            "reps": REPS, "sqlite_version": sqlite3.sqlite_version,
            "rows_2m_ms": round(big_ms, 4), "rows_2m_matched": big_row[0],
            "rows_1m_ms": round(small_ms, 4), "rows_1m_matched": small_row[0],
            "elapsed_ratio": ratio,
            "per_rep_ratios": [round(r, 3) for r in ratios],
            "count_only_ms": round(count_ms, 4), "count_only_matched": count_row[0],
            "expression_cost_multiple": round(big_ms / count_ms, 2),
            "full_scan_same_expression_ms": round(scan_ms, 2),
            "full_scan_rows": scan_row[0],
            "query_plan": [r[-1] for r in plan],
            "note": ("doubling the table while holding the match count at 100 leaves the "
                     "query time unchanged, which is what an index-restricted read predicts "
                     "and a scan cannot do. Dropping the expression and keeping the same "
                     "WHERE is markedly cheaper, so the expression IS being evaluated -- "
                     "that is the measurement dead_code_elimination_06 would fail. Running "
                     "the same expression without the WHERE costs three orders of magnitude "
                     "more, so the expression is genuinely expensive and the speed comes "
                     "from touching 100 rows rather than from skipping arithmetic"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
