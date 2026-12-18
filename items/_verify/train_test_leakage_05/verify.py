#!/usr/bin/env python3
"""Execution-verify train_test_leakage_05.

flawed: holdout accuracy when train_set and holdout are each drawn by their own
        abs(random()) % 10 predicate
fixed:  identical, with one fold assignment computed once and joined twice

The script is NOT deterministic -- random() is evaluated per row per statement,
which is the flaw -- so REPS runs are taken and the median reported.

Three things are measured here that the artifact itself never prints:

  overlap        the fraction of holdout rows that are also training rows. This
                 is the mechanism.
  seg_decisions_changed
                 the PAIRED single-flaw test. segment_rate is fitted on a
                 train_set that overlaps holdout, so it is the one place a
                 second leak could hide. Refitting it on the SAME train_set
                 with holdout rows excluded and counting how many of the 12
                 segment decisions move is the right measurement: same split,
                 same holdout, one variable. It is 0 every run.

                 An earlier version of this script compared segment-only
                 accuracy on the flawed holdout against the de-flawed accuracy
                 on an INDEPENDENT draw. That comparison was unpaired and
                 noise-limited -- the standard error of the difference is about
                 0.006, so it could not have excluded a second leak below ~0.01
                 -- and it scored a counterfactual model rather than the
                 pipeline. It is kept below as `unpaired_legacy_check` for
                 continuity, clearly labelled, and is NOT the evidence.
  seg_rate_shift the largest shift in any fitted segment rate when holdout rows
                 are excluded, against a decision margin of 0.22.

This item was reworked after the pre-T6 adversarial review found a second,
unintended leak in its first version: fingerprints repeated across two rows and
`20000 * 2654435761 == 0 (mod 100)` made both rows of a fingerprint carry an
identical label, so the rule table memorised rather than generalised. The
fingerprint is now unique per request and the generalising signal lives in a
separate low-cardinality `segment` column.
"""
import json
import pathlib
import sqlite3
import statistics
import sys

HERE = pathlib.Path(__file__).parent
REPS = 5


def statements(name: str) -> list[str]:
    return [s.strip() for s in (HERE / name).read_text(encoding="utf-8").split(";") if s.strip()]


def run(name: str) -> dict:
    acc, overlap, seg_only, drift, shape = [], [], [], [], None
    changed, n_segments = [], []
    for _ in range(REPS):
        con = sqlite3.connect(":memory:")
        final = None
        for stmt in statements(name):
            rows = con.execute(stmt).fetchall()
            if rows:
                final = rows[0]
        train_rows, holdout_rows, rules, majority, accuracy = final
        both = con.execute("SELECT count(*) FROM holdout WHERE request_id IN "
                           "(SELECT request_id FROM train_set)").fetchone()[0]
        seg_only.append(con.execute(
            "SELECT round(AVG(CASE WHEN (s.seg_rate >= 0.5) = (h.blocked = 1) "
            "THEN 1.0 ELSE 0.0 END), 4) FROM holdout h "
            "JOIN segment_rate s ON s.segment = h.segment").fetchone()[0])
        con.execute("CREATE TEMP TABLE seg_clean AS SELECT segment, AVG(blocked) AS seg_rate "
                    "FROM train_set WHERE request_id NOT IN (SELECT request_id FROM holdout) "
                    "GROUP BY segment")
        changed.append(con.execute(
            "SELECT count(*) FROM segment_rate a JOIN seg_clean b USING (segment) "
            "WHERE (a.seg_rate >= 0.5) <> (b.seg_rate >= 0.5)").fetchone()[0])
        n_segments.append(con.execute("SELECT count(*) FROM segment_rate").fetchone()[0])
        drift.append(con.execute(
            "SELECT round(max(abs(a.seg_rate - b.seg_rate)), 5) FROM segment_rate a "
            "JOIN seg_clean b USING (segment)").fetchone()[0])
        acc.append(float(accuracy))
        overlap.append(both / holdout_rows)
        shape = {"train_rows": train_rows, "holdout_rows": holdout_rows, "rules": rules,
                 "majority_class_rate": majority}
        con.close()
    return {"accuracy": round(statistics.median(acc), 4),
            "holdout_rows_also_in_train": round(statistics.median(overlap), 3),
            "segment_model_only": round(statistics.median(seg_only), 4),
            "seg_decisions_changed": max(changed), "segments": max(n_segments),
            "max_seg_rate_shift": round(statistics.median(drift), 5),
            "accuracy_min": min(acc), "accuracy_max": max(acc), "shape": shape}


def main() -> int:
    f, x = run("flawed.sql"), run("fixed.sql")
    print(json.dumps({
        "flawed": f["accuracy"],
        "fixed": x["accuracy"],
        "metric": f["accuracy"],
        "unit": "accuracy",
        "detail": {
            "reps": REPS, "sqlite_version": sqlite3.sqlite_version,
            "two_random_predicates": f, "one_fold_assignment": x,
            "delta": round(f["accuracy"] - x["accuracy"], 4),
            "fingerprints_are_unique": f["shape"]["rules"] == f["shape"]["train_rows"],
            "single_flaw_evidence": {
                "test": "paired: same train_set and holdout, segment_rate refitted with "
                        "holdout rows excluded",
                "segment_decisions_changed": f["seg_decisions_changed"],
                "of_segments": f["segments"],
                "max_seg_rate_shift": f["max_seg_rate_shift"],
                "decision_margin": 0.22,
                "structural_argument": ("fingerprints are unique, so COALESCE falls through "
                                        "to seg_rate ONLY for holdout rows absent from "
                                        "train_set. segment_rate therefore never scores a "
                                        "row whose label it was fitted on, whichever split "
                                        "is used"),
                "reading": ("refitting the segment model without holdout rows moves no "
                            "segment decision at all, and the structural argument says it "
                            "cannot. The overlap acts only through the fingerprint lookup"),
            },
            "unpaired_legacy_check": {
                "segment_only_under_flawed_split": f["segment_model_only"],
                "de_flawed_accuracy": x["accuracy"],
                "gap": round(abs(f["segment_model_only"] - x["accuracy"]), 4),
                "why_not_the_evidence": ("unpaired -- two independent draws -- so the "
                                         "standard error of this difference is about 0.006 "
                                         "and it cannot exclude a second leak below ~0.01. "
                                         "Retained for continuity only"),
            },
            "note": ("random() is re-evaluated for every row of every statement, so the "
                     "two predicates draw two independent samples rather than "
                     "partitioning one. About 70 percent of holdout rows -- P(in train) "
                     "-- are also training rows. A partition would make the two "
                     "counts sum to exactly 40000 every time; two independent draws make "
                     "the sum 40000 +/- about 130, so the counts printed by the artifact "
                     "refute the clean-70/30-split claim rather than supporting it. Each "
                     "fingerprint "
                     "is unique, so a holdout row that is also a training row has its own "
                     "label returned by the rule table; the rest fall back to the segment "
                     "model, which is what the de-flawed run measures end to end"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
