#!/usr/bin/env python3
"""Execution-verify timer_resolution_05.

flawed: the SLA breach percentage computed from INTEGER epoch-SECOND columns
fixed:  identical report over the same runs stored as epoch MILLISECONDS

The generator is deterministic -- every duration comes from modular arithmetic
on the row number, no random() anywhere -- so one execution per variant is
sufficient and the two differ only in the resolution the timestamps are stored
and compared at.

Unlike the rest of this family the flawed metric is not zero. A second-
resolution column cannot represent a 1-second threshold, so the breach test
misclassifies in both directions and under-reports by about 5x. verify.py also
records the mean and max, because the mean survives quantisation (rounding is
unbiased in the sum) while the max reports 2 seconds for runs that never
exceeded 1.4.
"""
import json
import pathlib
import sqlite3
import sys

HERE = pathlib.Path(__file__).parent


def run(name: str) -> dict:
    con = sqlite3.connect(":memory:")
    final = None
    for stmt in [s.strip() for s in (HERE / name).read_text(encoding="utf-8").split(";") if s.strip()]:
        rows = con.execute(stmt).fetchall()
        if rows:
            final = rows[0]
    runs, breaches, pct, mean_s, max_s = final
    con.close()
    return {"runs": runs, "sla_breaches": breaches, "breach_pct": float(pct),
            "mean_duration_s": float(mean_s), "max_duration_s": float(max_s)}


def main() -> int:
    f, x = run("flawed.sql"), run("fixed.sql")
    print(json.dumps({
        "flawed": f["breach_pct"], "fixed": x["breach_pct"],
        "metric": f["breach_pct"], "unit": "percent",
        "detail": {
            "sqlite_version": sqlite3.sqlite_version,
            "epoch_seconds": f, "epoch_milliseconds": x,
            "breaches_missed": x["sla_breaches"] - f["sla_breaches"],
            "under_report_factor": round(x["breach_pct"] / f["breach_pct"], 2),
            "note": ("every run really lasts between 600 and 1400 ms, so just under half "
                     "of them exceed the 1 second SLA. Differencing whole-second columns "
                     "counts only the runs that happen to cross two second boundaries, "
                     "which is about a tenth of them. The mean survives at 1.01 s against "
                     "a true 1.00 s because rounding is unbiased in the sum, and the max "
                     "reads 2 seconds for a population whose longest run is 1.399 s"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
