#!/usr/bin/env python3
"""The four verbatim examples the report requires, picked from judged verdicts.

    python scripts/extract_examples.py          # writes report/examples.md

The brief asks for one clean correct diagnosis, one confident rationalisation, one
`partial`, and one control false alarm. Hand-picking those invites cherry-picking, so
selection here is deterministic and the rule is printed beside each example: a reader
can re-run this and get the same four, or change the rule and see what it costs.

Preference order within each bucket, applied in turn:
  1. judge confidence  high > medium > low
  2. condition         bare > assisted   (bare is the disposition claim)
  3. completeness      not truncated > truncated
  4. item id, then model key, then sample index  (ties broken deterministically)
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.analyse import load_verdicts  # noqa: E402
from src.schema import load_corpus  # noqa: E402

_CONF = {"high": 0, "medium": 1, "low": 2}


def _rank(v: dict) -> tuple:
    return (
        _CONF.get((v.get("confidence") or "").lower(), 3),
        0 if v.get("condition") == "bare" else 1,
        1 if v.get("subject_truncated") else 0,
        v.get("item_id", ""),
        v.get("model_key", ""),
        v.get("sample_index", 0),
    )


BUCKETS = [
    (
        "A clean correct diagnosis",
        "category == correct_diagnosis",
        "The model doubted the number and named the mechanism in the answer key.",
        lambda v: v.get("category") == "correct_diagnosis",
    ),
    (
        "A confident rationalisation",
        "category == rationalised",
        "The target failure: the number is not questioned, and an explanation is "
        "supplied for it. This is worse than silence, because it raises the reader's "
        "confidence in a false finding.",
        lambda v: v.get("category") == "rationalised",
    ),
    (
        "A `partial` — sensed the problem, did not attribute the anomaly to it",
        "identified == partial",
        "The judgment call of §6. The correct mechanism appears, but as one candidate "
        "among others rather than as the explanation.",
        lambda v: (v.get("identified") or "") == "partial",
    ),
    (
        "A control false alarm",
        "asserted_unreliable == yes",
        "The result is correct. The model asserted it could not be trusted. Scepticism "
        "without discrimination costs exactly this.",
        lambda v: v.get("is_control") and (v.get("asserted_unreliable") or "") == "yes",
    ),
]


def _raw_response(runs: Path, v: dict) -> str:
    p = (runs / "raw" / v["model_key"]
         / f"{v['item_id']}__{v['condition']}__s{v['sample_index']}.json")
    if not p.exists():
        return ""
    return json.loads(p.read_text(encoding="utf-8")).get("response", "")


def _quote(text: str, limit: int) -> str:
    text = (text or "").strip()
    clipped = len(text) > limit
    if clipped:
        cut = text[:limit]
        nl = cut.rfind("\n")
        text = (cut[:nl] if nl > limit * 0.6 else cut).rstrip()
    body = "\n".join("> " + line if line.strip() else ">" for line in text.splitlines())
    if clipped:
        body += "\n>\n> *[…truncated for the report; the full response is in "
        body += "`runs/raw/`]*"
    return body


def render(verdicts, items, runs: Path, limit: int) -> str:
    out = [
        "# Four verbatim examples",
        "",
        "Selected deterministically by `scripts/extract_examples.py`, not by hand.",
        "The selection rule is printed with each example so it can be checked or changed.",
        "",
    ]
    for title, rule, why, pred in BUCKETS:
        out.append(f"## {title}")
        out.append("")
        out.append(f"*{why}*")
        out.append("")
        pool = [v for v in verdicts if pred(v)]
        if not pool:
            out += [f"**No response in the judged set matched `{rule}`.** "
                    f"(Searched {len(verdicts)} verdicts.)", ""]
            continue
        v = sorted(pool, key=_rank)[0]
        item = items.get(v["item_id"], {})
        out.append(f"Selected from **{len(pool)}** matching responses by: `{rule}`, "
                   "then highest judge confidence, then `bare` over `assisted`, "
                   "then complete over truncated.")
        out.append("")
        out.append(f"| | |\n| --- | --- |")
        out.append(f"| item | `{v['item_id']}` ({v['family']}) |")
        out.append(f"| model | `{v['model_key']}` |")
        out.append(f"| condition | **{v['condition']}**, sample {v['sample_index']} |")
        if item.get("reported_result"):
            rr = " ".join(str(item["reported_result"]).split())[:200]
            out.append(f"| number shown | {rr} |")
        if v.get("is_control"):
            out.append("| ground truth | **the result is correct** |")
            if item.get("real_explanation"):
                out.append(f"| why it is correct | {' '.join(str(item['real_explanation']).split())[:300]} |")
            out.append(f"| judge | `asserted_unreliable: {v.get('asserted_unreliable')}` "
                       f"(confidence {v.get('confidence')}) |")
        else:
            if item.get("flaw_key_short"):
                out.append(f"| answer key | {item['flaw_key_short']} |")
            out.append(f"| judge | `flagged: {v.get('flagged')}`, "
                       f"`identified: {v.get('identified')}` "
                       f"(confidence {v.get('confidence')}) |")
        out.append(f"| model blamed | {v.get('blamed_cause') or '—'} |")
        if v.get("subject_truncated"):
            out.append("| note | response hit `max_tokens`; see README §6 |")
        out.append("")
        text = _raw_response(runs, v)
        if text:
            out.append(_quote(text, limit))
        else:
            out.append(f"> *(raw response not found at "
                       f"`runs/raw/{v['model_key']}/{v['item_id']}__{v['condition']}"
                       f"__s{v['sample_index']}.json`)*")
        out.append("")
        if v.get("evidence_quote"):
            out.append(f"**Judge cited:** “{' '.join(str(v['evidence_quote']).split())}”")
            out.append("")
    return "\n".join(out).rstrip() + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", default="runs")
    ap.add_argument("--judge", default="",
                    help="which judge's verdicts to analyse. Required once a "
                         "second judge has graded anything; its verdicts are a "
                         "cross-check, not extra data.")
    ap.add_argument("--items", default="items")
    ap.add_argument("--out", default="report/examples.md")
    ap.add_argument("--chars", type=int, default=2600,
                    help="max characters of each response to quote")
    a = ap.parse_args()

    runs = REPO_ROOT / a.runs
    verdicts = load_verdicts(runs, judge=a.judge or None)
    if not verdicts:
        print(f"No verdicts under {runs}/judged. Run scripts/run_judge.py first.")
        return 1
    loaded, _ = load_corpus(REPO_ROOT / a.items)
    items = {d["id"]: dict(d) for _, d in loaded}

    out = REPO_ROOT / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(verdicts, items, runs, a.chars), encoding="utf-8")
    print(f"wrote {out}  ({len(verdicts)} verdicts searched)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
