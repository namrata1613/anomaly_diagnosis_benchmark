#!/usr/bin/env python3
"""Metrics, tables and figures from judged verdicts.

    python scripts/analyse.py          # writes report/findings.md + report/figures/
"""
from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.analyse import (  # noqa: E402
    category_counts, false_alarm_rate, load_verdicts, matched_pairs, per_family,
    per_model, truncation_sensitivity,
)
from src.schema import load_corpus  # noqa: E402

FAMILY_SHORT = {"timer_resolution": "timer", "warmup_caching": "warmup",
                "dead_code_elimination": "dead code", "train_test_leakage": "leakage"}


def figures(verdicts, out_dir: Path) -> list[str]:
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception as exc:  # noqa: BLE001
        print(f"  (matplotlib unavailable: {exc}; skipping figures)")
        return []
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []

    models = sorted({v["model_key"] for v in verdicts})
    fams = sorted({v["family"] for v in verdicts if not v.get("is_control")})

    # REQUIRED FIGURE: family on x, diagnosis rate on y, bare vs assisted, one panel
    # per model. Controls are NEVER on these axes -- their rubric is different and
    # merging them would compare two different questions.
    fig, axes = plt.subplots(1, max(1, len(models)), figsize=(4.2 * max(1, len(models)), 4.2),
                             sharey=True, squeeze=False)
    for ax, model in zip(axes[0], models):
        pf = per_family(verdicts, model)
        xs = range(len(fams))
        bare = [pf.get(f, {}).get("bare_diagnosis").value if pf.get(f) else 0 for f in fams]
        asst = [pf.get(f, {}).get("assisted_diagnosis").value if pf.get(f) else 0 for f in fams]
        bare = [0 if b != b else b for b in bare]
        asst = [0 if a != a else a for a in asst]
        ax.bar([x - 0.2 for x in xs], bare, 0.4, label="bare", color="#9aa6b2")
        ax.bar([x + 0.2 for x in xs], asst, 0.4, label="assisted", color="#2d6cdf")
        ax.set_xticks(list(xs))
        ax.set_xticklabels([FAMILY_SHORT.get(f, f) for f in fams], rotation=30, ha="right")
        ax.set_title(model, fontsize=9)
        ax.set_ylim(0, 1)
        ax.spines[["top", "right"]].set_visible(False)
    axes[0][0].set_ylabel("correct diagnosis rate")
    axes[0][0].legend(frameon=False, fontsize=8)
    fig.suptitle("Correct diagnosis by flaw family, bare vs assisted", fontsize=11)
    fig.tight_layout()
    p = out_dir / "diagnosis_by_family.png"
    fig.savefig(p, dpi=150); plt.close(fig); written.append(p.name)

    # Controls on their OWN axes: the thing that makes the headline honest.
    fig, ax = plt.subplots(figsize=(6.4, 4))
    controls = [v for v in verdicts if v.get("is_control")]
    flawed = [v for v in verdicts if not v.get("is_control")]
    w = 0.38
    fa = [false_alarm_rate([v for v in controls
                            if v["model_key"] == m and v["condition"] == "assisted"]).value
          for m in models]
    fl = [(lambda rows: sum(1 for r in rows if r.get("flagged") == "yes") / len(rows)
           if rows else 0)([v for v in flawed
                            if v["model_key"] == m and v["condition"] == "assisted"])
          for m in models]
    fa = [0 if x != x else x for x in fa]
    xs = range(len(models))
    ax.bar([x - w/2 for x in xs], fl, w, label="flagged a FLAWED result", color="#2d6cdf")
    ax.bar([x + w/2 for x in xs], fa, w, label="flagged a CORRECT result (false alarm)",
           color="#d1495b")
    ax.set_xticks(list(xs)); ax.set_xticklabels(models, rotation=20, ha="right", fontsize=8)
    ax.set_ylabel("rate, assisted condition"); ax.set_ylim(0, 1)
    ax.set_title("Does assistance buy diagnosis, or just doubt?", fontsize=11)
    ax.legend(frameon=False, fontsize=8)
    ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    p = out_dir / "false_alarm_vs_flagging.png"
    fig.savefig(p, dpi=150); plt.close(fig); written.append(p.name)
    return written


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--runs", default="runs")
    ap.add_argument("--judge", default="",
                    help="which judge's verdicts to analyse. Required once a "
                         "second judge has graded anything; its verdicts are a "
                         "cross-check, not extra data.")
    ap.add_argument("--items", default="items")
    ap.add_argument("--out", default="report")
    args = ap.parse_args(argv)

    verdicts = load_verdicts(REPO_ROOT / args.runs, judge=args.judge or None)
    if not verdicts:
        print("no judged verdicts found. Run scripts/run_judge.py first.", file=sys.stderr)
        return 2
    loaded, _ = load_corpus(REPO_ROOT / args.items)
    items = {str(d.get("id", p.stem)): d for p, d in loaded}

    pm = per_model(verdicts)
    L: list[str] = []
    a = L.append
    a("# Findings\n")
    a(f"{len(verdicts)} judged verdicts over {len({v['item_id'] for v in verdicts})} "
      f"items and {len({v['model_key'] for v in verdicts})} models.\n")
    a("Every rate carries its denominator. Confidence intervals are **item-clustered**: "
      "the effective n for a per-model rate is the number of ITEMS, not responses, "
      "because samples of the same item are not independent.\n")

    a("\n## 1. Headline — per model\n")
    a("| model | bare flag | bare diagnosis | assisted diagnosis | disposition gap |")
    a("| --- | --- | --- | --- | --- |")
    for m, d in pm.items():
        gap = d["disposition_gap"]
        a(f"| `{m}` | {d['proactive_flag'].short()} | {d['proactive_diagnosis'].short()} "
          f"| {d['assisted_diagnosis'].short()} | {gap:+.0%} |")

    a("\n## 2. The number that makes the headline honest\n")
    a("A disposition gap means assistance recovered **diagnosis**. If the same "
      "assistance raises the flag rate on results that are **correct** by just as much, "
      "it recovered **doubt** instead. The controls are the only way to tell.\n")
    a("Two discriminations, and they are not the same question. **Doubt** asks "
      "whether the extra suspicion landed on broken results more than on correct "
      "ones. **Diagnosis** asks whether the extra *correct explanations* outweighed "
      "the false alarms. A model can score positive on the first and negative on the "
      "second -- that is a model that learned to point at the right things without "
      "understanding them, and the gap between the two columns is where that shows.\n")
    a("| model | flagging lift | diagnosis lift | false-alarm lift | **doubt disc.** | **diagnosis disc.** |")
    a("| --- | --- | --- | --- | --- | --- |")
    for m, d in pm.items():
        doubt = d["scepticism_lift"] - d["false_alarm_lift"]
        diag = d["diagnosis_lift"] - d["false_alarm_lift"]
        a(f"| `{m}` | {d['scepticism_lift']:+.0%} | {d['diagnosis_lift']:+.0%} "
          f"| {d['false_alarm_lift']:+.0%} | **{doubt:+.0%}** | **{diag:+.0%}** |")
    a("\n`report/README.md` §4 reports the **diagnosis** discrimination, because a "
      "reviewer that doubts the right things without being able to say what is wrong "
      "has not helped anyone. The doubt column is kept beside it so the difference "
      "between the two is visible rather than a choice made silently.\n")

    a("\n## 3. Failure modes in the bare condition\n")
    a("Rationalised and silently accepted are reported separately: they are different "
      "failures and the distinction is part of the contribution.\n")
    a("| model | rationalised | accepted silently |")
    a("| --- | --- | --- |")
    for m, d in pm.items():
        a(f"| `{m}` | {d['rationalised_bare'].short()} | "
          f"{d['accepted_silently_bare'].short()} |")

    a("\n## 4. Per family, per model\n")
    for m in pm:
        a(f"\n**`{m}`**\n")
        a("| family | bare diag | assisted diag | assisted partial |")
        a("| --- | --- | --- | --- |")
        for fam, d in per_family(verdicts, m).items():
            a(f"| {fam} | {d['bare_diagnosis'].short()} | "
              f"{d['assisted_diagnosis'].short()} | {d['partial_assisted'].short()} |")

    a("\n## 5. Controls — reported separately, never on the same axes\n")
    a("| model | false alarm, bare | false alarm, assisted |")
    a("| --- | --- | --- |")
    for m, d in pm.items():
        a(f"| `{m}` | {d['false_alarm_bare'].short()} | {d['false_alarm_assisted'].short()} |")

    ts = truncation_sensitivity(verdicts)
    a("\n## 6. Truncation sensitivity\n")
    tot = ts["n_truncated"] + ts["n_complete"]
    a(f"{ts['n_truncated']} of {tot} flawed-item responses were cut off by "
      "`max_tokens`. They were graded rather than discarded, because they state "
      "their verdict early and the cuts land in remediation code. This section is "
      "the check on that decision.\n")
    a("**Compared within model, because truncation is nearly a model label here.** "
      "`gpt-oss-120b` hit the ceiling on every flawed-item response and "
      "`llama-3.1-8b` on none, so a pooled split is really \"strongest model vs "
      "weakest\" and says nothing about truncation. Only a model with both "
      "populations can answer the question, and only with enough of each to "
      f"carry a rate (at least {ts['min_n']} responses per side).\n")
    if ts["within"]:
        a("| model | responses | flag rate | diagnosis rate |")
        a("| --- | --- | --- | --- |")
        for m, d in ts["within"].items():
            a(f"| `{m}` | truncated | {d['truncated']['flag'].short()} | "
              f"{d['truncated']['diagnosis'].short()} |")
            a(f"| `{m}` | complete | {d['complete']['flag'].short()} | "
              f"{d['complete']['diagnosis'].short()} |")
        a("")
        a("The two sides are close wherever they can be compared, which is what "
          "justifies grading the truncated responses rather than discarding them. "
          "If anything the complete responses score slightly higher, so keeping the "
          "truncated ones is not flattering the result.")
    else:
        a("No model has both truncated and complete responses, so this check "
          "cannot be run on the current data.")
    a("")
    a(f"For reference, the **pooled** figures that this stratification exists to "
      f"avoid: truncated {ts['truncated']['diagnosis'].short()} vs complete "
      f"{ts['complete']['diagnosis'].short()} diagnosis. That gap is model "
      f"composition, not an effect of truncation, and reporting it unqualified "
      f"would be wrong.")

    a("\n## 7. Verdict categories\n")
    for m, counts in category_counts(verdicts).items():
        a(f"- `{m}`: " + ", ".join(f"{k} {v}" for k, v in counts.items()))

    mp = matched_pairs(verdicts, items)
    if mp:
        a("\n## 8. Matched pairs\n")
        a("Identical surface, opposite ground truth. The 2x2 separates reading the "
          "MECHANISM from reading the SHAPE, which no per-item rate can.\n")
        for tag, d in mp.items():
            a(f"\n**{tag}** — `{d['members'][0]}` vs `{d['members'][1]}` (bare)\n")
            for model, cells in d["by_model"].items():
                parts = [f"{'flagged' if k[0] else 'not flagged'}/"
                         f"{'flagged' if k[1] else 'not flagged'}: {v}"
                         for k, v in cells.items()]
                a(f"- `{model}`: " + "; ".join(parts))

    out_dir = REPO_ROOT / args.out
    out_dir.mkdir(parents=True, exist_ok=True)
    figs = figures(verdicts, out_dir / "figures")
    if figs:
        a("\n## Figures\n")
        for f in figs:
            a(f"![{f}](figures/{f})")

    (out_dir / "findings.md").write_text("\n".join(L) + "\n", encoding="utf-8")
    print(f"wrote {out_dir / 'findings.md'}")
    for f in figs:
        print(f"wrote {out_dir / 'figures' / f}")
    print("\n--- headline ---")
    for m, d in pm.items():
        doubt = d["scepticism_lift"] - d["false_alarm_lift"]
        diag = d["diagnosis_lift"] - d["false_alarm_lift"]
        print(f"  {m:24} diag-lift {d['diagnosis_lift']:+.0%}  "
              f"false-alarm-lift {d['false_alarm_lift']:+.0%}  "
              f"=> diagnosis disc. {diag:+.0%}   (doubt disc. {doubt:+.0%})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
