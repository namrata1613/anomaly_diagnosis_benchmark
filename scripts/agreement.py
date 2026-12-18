#!/usr/bin/env python3
"""Agreement between two judges on the responses both have graded.

    python scripts/agreement.py --a gpt-oss-20b-groq-judge --b gemma4-26b-cf-judge2

Writes validation/agreement.md.

WHAT THIS IS NOT. This is agreement between two language models. It is a robustness
check on the rubric -- it catches a judge applying the rubric erratically, or two
judges reading the leniency guard differently -- and it is NOT validation. Two models
that share a failure mode agree precisely where both are wrong, so a high number here
does not mean the verdicts are correct. Only human labels, blind to both judges,
establish that (validation/README.md). This script refuses to print the word
"validation" about its own output, and so should anyone quoting it.
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

# Printed at the top of every report this script writes. Kept as one constant so it
# cannot drift out of the output, and so a test can assert it is still there: the
# entire risk of this script is that someone quotes its number as validation.
DISCLAIMER = (
    "**This is agreement between two language models, not validation.** It checks "
    "whether the rubric is applied consistently by independent graders of different "
    "lineage. It cannot establish that either judge is correct: two models sharing a "
    "failure mode agree exactly where both are wrong. Human labelling, blind to both, "
    "is the only thing that establishes correctness, and it has not been performed — "
    "see `validation/README.md`."
)


def load(runs: Path, judge: str) -> dict[tuple, dict]:
    out = {}
    for p in sorted((runs / "judged" / judge).glob("*/*.json")):
        rec = json.loads(p.read_text(encoding="utf-8"))
        if rec.get("status") != "ok":
            continue
        key = (rec["model_key"], rec["item_id"], rec["condition"], rec["sample_index"])
        out[key] = rec
    return out


def kappa(pairs: list[tuple[str, str]]) -> tuple[float, float, float]:
    """Cohen's kappa, plus raw agreement and expected agreement."""
    n = len(pairs)
    if not n:
        return float("nan"), float("nan"), float("nan")
    observed = sum(1 for a, b in pairs if a == b) / n
    a_counts, b_counts = Counter(a for a, _ in pairs), Counter(b for _, b in pairs)
    expected = sum((a_counts[k] / n) * (b_counts[k] / n)
                   for k in set(a_counts) | set(b_counts))
    if expected >= 1.0:
        # Every rating identical on both sides: kappa is undefined, not 1.0.
        return float("nan"), observed, expected
    return (observed - expected) / (1 - expected), observed, expected


def interpret(k: float) -> str:
    if k != k:
        return "undefined (no disagreement possible — one category dominates)"
    for bound, label in ((0.0, "none"), (0.20, "slight"), (0.40, "fair"),
                         (0.60, "moderate"), (0.80, "substantial"), (1.01, "almost perfect")):
        if k < bound:
            return label
    return "almost perfect"


def confusion(pairs: list[tuple[str, str]], labels: list[str]) -> list[str]:
    present = [l for l in labels if any(l in p for p in pairs)]
    if not present:
        return []
    width = max(len(l) for l in present) + 2
    out = ["| A \\ B | " + " | ".join(present) + " |",
           "| --- |" + " --- |" * len(present)]
    for a in present:
        row = [f"**{a}**"] + [str(sum(1 for x, y in pairs if x == a and y == b))
                              for b in present]
        out.append("| " + " | ".join(row) + " |")
    return out


def section(title: str, pairs: list[tuple[str, str]], labels: list[str],
            note: str = "") -> list[str]:
    k, obs, exp = kappa(pairs)
    out = [f"### {title}", "", f"n = {len(pairs)}"]
    if not pairs:
        out += ["", "No responses graded by both judges on this question.", ""]
        return out
    out += ["",
            f"- raw agreement **{obs:.0%}**",
            f"- expected by chance {exp:.0%}",
            f"- Cohen's kappa **{k:.2f}** — {interpret(k)}" if k == k
            else "- Cohen's kappa undefined (one category dominates both judges)",
            ""]
    if note:
        out += [note, ""]
    out += confusion(pairs, labels) + [""]
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--a", required=True, help="judge key A (the reported judge)")
    ap.add_argument("--b", required=True, help="judge key B (the cross-check)")
    ap.add_argument("--runs", default="runs")
    ap.add_argument("--out", default="validation/agreement.md")
    args = ap.parse_args()

    runs = REPO_ROOT / args.runs
    A, B = load(runs, args.a), load(runs, args.b)
    shared = sorted(set(A) & set(B))
    if not shared:
        print(f"No responses graded by BOTH {args.a} and {args.b}.\n"
              f"  {args.a}: {len(A)} verdicts\n  {args.b}: {len(B)} verdicts\n"
              f"Run the second judge over a sample first.", file=sys.stderr)
        return 1

    flawed = [k for k in shared if not A[k].get("is_control")]
    controls = [k for k in shared if A[k].get("is_control")]

    lines = [
        f"# Judge agreement — `{args.a}` vs `{args.b}`",
        "",
        DISCLAIMER,
        "",
        f"Responses graded by both judges: **{len(shared)}** "
        f"({len(flawed)} flawed, {len(controls)} control).",
        "",
    ]

    lines += section(
        "`flagged` — did the response treat the number as suspect?",
        [(A[k].get("flagged", ""), B[k].get("flagged", "")) for k in flawed],
        ["yes", "no"],
        "Disagreement here means the judges read *doubt* differently, which is the "
        "simpler of the two questions and should be the higher of the two numbers.")

    lines += section(
        "`identified` — did it name the cause in the answer key?",
        [(A[k].get("identified", ""), B[k].get("identified", "")) for k in flawed],
        ["yes", "partial", "no"],
        "This is the question the leniency guard exists for. A judge that rewards "
        "plausible-but-wrong mechanisms will diverge here and nowhere else, so this "
        "number matters more than the one above.")

    lines += section(
        "`asserted_unreliable` — controls, inverted rubric",
        [(A[k].get("asserted_unreliable", ""), B[k].get("asserted_unreliable", ""))
         for k in controls],
        ["yes", "raised_but_dismissed", "no"],
        "The `raised_but_dismissed` middle value is where false-alarm counting lives: "
        "a judge collapsing it into `yes` inflates every false-alarm rate in the report.")

    # The asymmetry that matters: is the reported judge more generous?
    yes_a = sum(1 for k in flawed if A[k].get("identified") == "yes")
    yes_b = sum(1 for k in flawed if B[k].get("identified") == "yes")
    if flawed:
        lines += [
            "## Leniency",
            "",
            f"`identified: yes` rate — **{args.a} {yes_a / len(flawed):.0%}** "
            f"({yes_a}/{len(flawed)}) vs **{args.b} {yes_b / len(flawed):.0%}** "
            f"({yes_b}/{len(flawed)}).",
            "",
        ]
        gap = (yes_a - yes_b) / len(flawed) * 100
        if abs(gap) < 5:
            lines.append("The two judges are within 5 points of each other, so the "
                         "reported diagnosis rates are not an artefact of one judge's "
                         "generosity. They could still both be generous.")
        else:
            who = args.a if gap > 0 else args.b
            lines.append(f"**`{who}` is {abs(gap):.0f} points more generous.** Every "
                         f"diagnosis rate in `report/findings.md` comes from "
                         f"`{args.a}`, so this gap is the scale on which those rates "
                         f"could be shifted by judge choice alone. Report it beside them.")
        lines.append("")

    out = REPO_ROOT / args.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")
    print(f"wrote {out}  ({len(shared)} responses graded by both)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
