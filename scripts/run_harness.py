#!/usr/bin/env python3
"""Run the subject matrix. Resumable: re-running skips completed cells.

    python3 scripts/run_harness.py --dry-run
    python3 scripts/run_harness.py --allow-unverified --limit 3
    python3 scripts/run_harness.py                      # refuses unsigned items
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.env import load_env  # noqa: E402

# Keys live in .env (gitignored). Real environment variables still win.
load_env(REPO_ROOT / ".env")

from src.config import ConfigError, assert_runnable, load_config  # noqa: E402
from src.harness import Harness, plan_cells, record_path  # noqa: E402
from src.prompts import PromptLeakError  # noqa: E402
from src.schema import load_corpus, validate_corpus, validate_item  # noqa: E402


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="config/models.yaml")
    ap.add_argument("--items", default="items")
    ap.add_argument("--runs", default="runs")
    ap.add_argument("--models", default="", help="comma-separated model keys to restrict to")
    ap.add_argument("--limit", type=int, default=0,
                    help="first N items in ID order. NOT stratified -- the first 8 are "
                         "6 controls and 2 dead_code items. Use --items or "
                         "--stratify for a signal check")
    ap.add_argument("--items-list", default="",
                    help="comma-separated item ids to run, in that order")
    ap.add_argument("--stratify", type=int, default=0, metavar="N",
                    help="N items PER FAMILY, spread across families. This is what a "
                         "signal check wants; --limit is not")
    ap.add_argument("--dry-run", action="store_true", help="plan and report; make no calls")
    ap.add_argument("--allow-unverified", action="store_true",
                    help="run items a human has not signed off. Stub/dev use only")
    ap.add_argument("--stub-latency-ms", type=float, default=0.0)
    ap.add_argument("--stub-fail-rate", type=float, default=0.0)
    args = ap.parse_args(argv)

    root = REPO_ROOT
    try:
        config = load_config(root / args.config)
        assert_runnable(config)
    except ConfigError as exc:
        print(f"CONFIG ERROR\n{exc}", file=sys.stderr)
        return 2

    loaded, findings = load_corpus(root / args.items)
    for path, data in loaded:
        findings.extend(validate_item(data, path))
    findings.extend(validate_corpus(loaded))
    errors = [f for f in findings if f.severity == "error"]
    if errors:
        print("ITEMS ARE NOT VALID — refusing to spend calls on them:", file=sys.stderr)
        for f in errors[:20]:
            print(f"  {f}", file=sys.stderr)
        return 2

    items = {str(d.get("id", p.stem)): d for p, d in loaded}

    # The T6 gate, enforced rather than remembered.
    unsigned = [i for i, d in items.items() if not str(d.get("verified_by", "")).strip()]
    if unsigned and not args.allow_unverified:
        print(f"REFUSING TO RUN: {len(unsigned)} of {len(items)} items have no human "
              f"sign-off (verified_by is empty).", file=sys.stderr)
        print("  Agent-authored AND agent-verified is the circularity this benchmark "
              "exists to avoid.", file=sys.stderr)
        print("  Complete T6 (see T6_VERIFICATION_GUIDE.md), or pass --allow-unverified "
              "for a stub/dev run.", file=sys.stderr)
        return 2
    if unsigned:
        print(f"!! {len(unsigned)} unsigned items included via --allow-unverified. "
              "Results are NOT publishable.\n")

    if args.items_list:
        wanted = [i.strip() for i in args.items_list.split(",") if i.strip()]
        missing = [i for i in wanted if i not in items]
        if missing:
            print(f"unknown item ids: {missing}", file=sys.stderr)
            return 2
        items = {i: items[i] for i in wanted}
    elif args.stratify:
        by_family: dict[str, list[str]] = {}
        for iid, d in items.items():
            by_family.setdefault(str(d.get("family")), []).append(iid)
        picked: list[str] = []
        for fam in sorted(by_family):
            picked.extend(sorted(by_family[fam])[: args.stratify])
        items = {i: items[i] for i in picked}
        print(f"stratified: {args.stratify} per family -> {len(items)} items "
              f"across {len(by_family)} families")
    elif args.limit:
        items = dict(list(items.items())[: args.limit])

    chosen = None
    if args.models:
        wanted = {k.strip() for k in args.models.split(",") if k.strip()}
        chosen = [m for m in config.subjects() if m.key in wanted]
        missing = wanted - {m.key for m in chosen}
        if missing:
            print(f"unknown or disabled model keys: {sorted(missing)}", file=sys.stderr)
            return 2

    cells = plan_cells(items, config, chosen)
    subjects = chosen if chosen is not None else list(config.subjects())
    print(f"items {len(items)} x conditions {len(config.run.conditions)} x models "
          f"{len(subjects)} x samples {config.run.samples} = {len(cells)} cells")

    runs_dir = root / args.runs
    todo = [c for c in cells if not record_path(runs_dir, c).is_file()]
    print(f"on disk: {len(cells) - len(todo)}   to attempt: {len(todo)}")

    if args.dry_run:
        print("\n--- dry run, no calls made ---")
        for m in subjects:
            lim = config.limits(m.provider)
            n = sum(1 for c in cells if c.model_key == m.key)
            print(f"  {m.key:22} {m.provider or m.adapter:12} {n:4} cells   "
                  f"rpm={lim.rpm} rpd={lim.rpd}")
        return 0

    harness = Harness(config, items, runs_dir,
                      stub_overrides={"latency_ms": args.stub_latency_ms,
                                      "fail_rate": args.stub_fail_rate})
    try:
        stats = harness.run(cells)
    except PromptLeakError as exc:
        print(f"\nABORTED BEFORE ANY CALL — ANSWER KEY REACHED A PROMPT:\n  {exc}",
              file=sys.stderr)
        return 3
    except KeyboardInterrupt:
        print("\ninterrupted. Completed cells are on disk; re-run to resume.",
              file=sys.stderr)
        return 130

    print(f"\ncached {stats.cached}  completed {stats.completed}  failed {stats.failed}"
          f"  quota-skipped {stats.quota_skipped}  truncated {stats.truncated}")
    print(f"tokens: {stats.usage.as_dict()}")
    print(f"usage ledger: {runs_dir / 'usage.json'}")
    if stats.truncated:
        pct = 100.0 * stats.truncated / max(1, stats.completed)
        print(f"\n!! {stats.truncated} responses ({pct:.1f}%) hit finish_reason=length.")
        print("   CHECK WHERE THE CUT LANDS BEFORE DISCARDING ANYTHING. In the 2026-11-08")
        print("   run, 96% of truncated responses stated their verdict in the first ~300")
        print("   tokens and were cut while writing remediation CODE, so they graded fine.")
        print("   Discarding them would have thrown away the strongest model entirely.")
        print("   Inspect the first ~1200 chars of a sample; discard only if the verdict")
        print("   itself is missing. Either way, record the rate as a limitation and")
        print("   compare diagnosis rates for truncated vs complete responses.")

    if stats.quota_skipped:
        print("\n!! a provider hit its daily cap. Re-run tomorrow to continue; "
              "completed cells are cached.")
    return 1 if stats.failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
