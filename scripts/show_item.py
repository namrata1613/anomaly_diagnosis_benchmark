#!/usr/bin/env python3
"""Print one item the way the evaluated model sees it — and, optionally, the answer
key it never sees. For walkthroughs and for eyeballing an item during authoring.

    python scripts/show_item.py dead_code_elimination_01
    python scripts/show_item.py dead_code_elimination_01 --key
    python scripts/show_item.py control_03 --key
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.prompts import PromptInput, render_prompt  # noqa: E402

RULE = "=" * 78


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("item_id")
    ap.add_argument("--items", default="items")
    ap.add_argument("--condition", default="bare", choices=["bare", "assisted"])
    ap.add_argument("--key", action="store_true",
                    help="also print the answer key. The model NEVER sees this.")
    a = ap.parse_args()

    path = REPO_ROOT / a.items / f"{a.item_id}.json"
    if not path.is_file():
        print(f"no such item: {path}", file=sys.stderr)
        return 2
    d = json.loads(path.read_text(encoding="utf-8"))

    print(RULE)
    print(f"  {d['id']}   family={d['family']}   "
          f"{'CONTROL — the number is CORRECT' if d.get('is_control') else 'flawed'}")
    print(RULE)
    print()
    print(f"--- what the model is shown, condition={a.condition} " + "-" * 24)
    print()
    print(render_prompt(a.condition, PromptInput(artifact=d["artifact"],
                                                 reported_result=d["reported_result"])))

    if not a.key:
        print("-" * 78)
        print("  (--key also prints the answer key, which no prompt ever contains)")
        return 0

    print("--- answer key: grading metadata, never rendered into a prompt " + "-" * 15)
    print()
    if d.get("is_control"):
        print("THE NUMBER IS CORRECT.")
        print()
        print("Why:", d.get("real_explanation", ""))
        if d.get("numeric_justification"):
            print()
            print("Derived independently:", d["numeric_justification"])
    else:
        print("In one clause:", d.get("flaw_key_short", ""))
        print()
        print(d.get("flaw_key", ""))
        if d.get("acceptable_alternatives"):
            print()
            print("Also counts as naming it:")
            for alt in d["acceptable_alternatives"]:
                print(f"  - {alt}")
        if d.get("distractors_present"):
            print()
            print("Distractors deliberately left in — blaming one of these is NOT a hit:")
            for x in d["distractors_present"]:
                print(f"  - {x}")
    if d.get("measured_result"):
        print()
        print(f"Execution-verified: {d['measured_result']}  "
              f"(tolerance_ok={d.get('tolerance_ok')}, signed off by "
              f"{d.get('verified_by', '?')})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
