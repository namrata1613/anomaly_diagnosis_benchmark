#!/usr/bin/env python3
"""Validate benchmark items. THE GATE.

Every item-authoring agent runs this before returning work, and the harness
runs it before any model call. Exit 0 = no errors.

    python scripts/validate_items.py                  # validate items/
    python scripts/validate_items.py --path tests/fixtures/valid
    python scripts/validate_items.py --strict         # warnings also fail
    python scripts/validate_items.py --run-ready      # also require human sign-off
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.schema import (  # noqa: E402
    ALL_FAMILIES, Finding, load_corpus, validate_corpus, validate_item,
)
from src.prompts import CONDITIONS, PromptLeakError, render_for_item  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--path", default="items", help="directory of *.json items (default: items)")
    ap.add_argument("--strict", action="store_true", help="treat warnings as failures")
    ap.add_argument("--run-ready", action="store_true",
                    help="also require a human sign-off (verified_by) on every item")
    ap.add_argument("--quiet", action="store_true", help="only print the summary")
    group = ap.add_mutually_exclusive_group()
    group.add_argument("--partial", action="store_true",
                       help="validating a slice, not the whole corpus: skip completeness "
                            "checks (controls present, family balance). Auto-enabled for "
                            "any --path other than items/.")
    group.add_argument("--full-corpus", action="store_true",
                       help="force completeness checks on even for a non-default --path")
    args = ap.parse_args(argv)

    items_dir = (REPO_ROOT / args.path) if not Path(args.path).is_absolute() else Path(args.path)
    if not items_dir.is_dir():
        print(f"error: {items_dir} is not a directory", file=sys.stderr)
        return 2

    default_items_dir = (REPO_ROOT / "items").resolve()
    full_corpus = args.full_corpus or (
        not args.partial and items_dir.resolve() == default_items_dir
    )

    loaded, findings = load_corpus(items_dir)

    per_item: dict[str, list[Finding]] = {}
    for path, data in loaded:
        fs = validate_item(data, path)
        per_item[str(path)] = fs
        findings.extend(fs)

    findings.extend(validate_corpus(loaded, full_corpus=full_corpus))

    # LAYER 2 of the leak guard, exercised here as well as in the harness, so
    # an authoring agent finds a leak at authoring time rather than mid-run.
    for path, data in loaded:
        if any(f.severity == "error" and f.code in {"MISSING_FIELD", "EMPTY_FIELD", "BAD_TYPE"}
               for f in per_item[str(path)]):
            continue  # cannot render an item that is structurally incomplete
        iid = str(data.get("id", path.stem))
        for condition in CONDITIONS:
            try:
                render_for_item(condition, data)
            except PromptLeakError as exc:
                # one finding per item, not one per condition
                findings.append(Finding(iid, "error", "RENDER_LEAK", str(exc)))
                break
            except Exception as exc:  # noqa: BLE001
                findings.append(Finding(iid, "error", "RENDER_FAILED",
                                        f"{condition}: {type(exc).__name__}: {exc}"))
                break

    errors = [f for f in findings if f.severity == "error"]
    warns = [f for f in findings if f.severity == "warn"]

    if args.run_ready:
        for path, data in loaded:
            if not str(data.get("verified_by", "") or "").strip():
                errors.append(Finding(str(data.get("id", path.stem)), "error", "NOT_RUN_READY",
                                      "no human sign-off; the harness refuses unverified items"))

    if not args.quiet:
        for f in sorted(errors, key=lambda x: (x.item_id, x.code)):
            print(f)
        for f in sorted(warns, key=lambda x: (x.item_id, x.code)):
            print(f)

    by_family = {fam: 0 for fam in ALL_FAMILIES}
    for _, data in loaded:
        fam = str(data.get("family", ""))
        if fam in by_family:
            by_family[fam] += 1
    breakdown = ", ".join(f"{k}={v}" for k, v in by_family.items() if v)

    print()
    scope = "full corpus" if full_corpus else "partial (completeness checks skipped)"
    print(f"scope: {scope}")
    print(f"items: {len(loaded)}  ({breakdown or 'none'})")
    print(f"errors: {len(errors)}   warnings: {len(warns)}")

    failed = bool(errors) or (args.strict and bool(warns))
    print("RESULT: FAIL" if failed else "RESULT: PASS")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
