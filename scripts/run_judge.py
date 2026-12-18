#!/usr/bin/env python3
"""Judge every raw response. Resumable: re-running skips what is already judged.

    python3 scripts/run_judge.py                 # judge everything in runs/raw
    python3 scripts/run_judge.py --limit 20      # smoke test first
"""
from __future__ import annotations

import argparse
import json
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.env import load_env  # noqa: E402
load_env(REPO_ROOT / ".env")

from src.config import ConfigError, load_config  # noqa: E402
from src.harness import build_adapter  # noqa: E402
from src.judge import (  # noqa: E402
    JUDGE_PROMPT_VERSION, JudgeParseError, parse_verdict, render_judge_prompt,
)
from src.ratelimit import TokenBucket, UsageLedger, backoff_delays  # noqa: E402
from src.schema import load_corpus  # noqa: E402

NUDGE = ("\n\nYour previous reply could not be parsed. Reply with ONLY the JSON object, "
         "no prose, no code fences, no explanation.")


def _spread(todo):
    """Round-robin over (model, condition, family).

    Judging in file order spent an entire daily token budget on one model and the
    controls, leaving three models with 3-4 verdicts each: enough to print a
    percentage, nowhere near enough to mean one. Interleaving makes a budget that
    runs out early degrade into balanced partial coverage instead."""
    buckets: dict[tuple, list] = {}
    for entry in todo:
        rec = entry[1]
        buckets.setdefault((rec["model_key"], rec["condition"], rec["family"]), []).append(entry)
    out = []
    while buckets:
        for key in list(buckets):
            out.append(buckets[key].pop(0))
            if not buckets[key]:
                del buckets[key]
    return out


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--config", default="config/models.yaml")
    ap.add_argument("--items", default="items")
    ap.add_argument("--runs", default="runs")
    ap.add_argument("--judge", default="", help="judge model key (default: first enabled)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--shuffle", action="store_true",
                    help="deterministically shuffle before --limit. Raw records sort "
                         "control_* first, so a plain --limit smoke test exercises ONLY "
                         "the control rubric and leaves the flaw rubric -- a different "
                         "prompt with a different schema -- untested")
    ap.add_argument("--response-chars", type=int, default=0,
                    help="truncate the graded response to N chars. 0 = full. 96%% of "
                         "truncated responses state their verdict in the first ~1200, "
                         "so a cap trades a little fidelity for a shorter prompt")
    ap.add_argument("--model", action="append", default=[],
                    help="only judge this subject model (repeatable)")
    ap.add_argument("--family", action="append", default=[],
                    help="only judge this family, e.g. --family control (repeatable)")
    ap.add_argument("--condition", default="", choices=["", "bare", "assisted"])
    ap.add_argument("--spread", action="store_true",
                    help="round-robin the queue over (model, condition, family) so a "
                         "budget that runs out part-way leaves balanced coverage "
                         "instead of one model judged and three empty")
    ap.add_argument("--max-calls", type=int, default=0,
                    help="hard ceiling on API REQUESTS, counting every retry. Unlike "
                         "--limit (which counts cells) this is what a provider's "
                         "requests-per-day actually meters. The run stops cleanly on "
                         "reaching it and says what is left.")
    ap.add_argument("--only-judged-by", default="",
                    help="restrict the queue to responses another judge has already "
                         "graded ok. An agreement pass needs OVERLAP, and without "
                         "this the second judge mostly grades cells the first never "
                         "reached, which produces verdicts but no comparison.")
    ap.add_argument("--abort-after", type=int, default=8,
                    help="stop after this many consecutive cells fail on rate "
                         "limits. A provider's daily allowance does not recover "
                         "mid-run, so grinding through the rest of the queue only "
                         "spends requests to collect identical errors. 0 disables.")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args(argv)

    try:
        config = load_config(REPO_ROOT / args.config)
    except ConfigError as exc:
        print(f"CONFIG ERROR\n{exc}", file=sys.stderr)
        return 2

    if args.judge:
        # Naming a judge explicitly IS the intent to use it, so a configured-but-
        # disabled judge is selectable this way. enabled:false marks "not part of
        # the default run", not "unusable" -- the second judge for the agreement
        # pass is exactly that, and editing committed config for a one-off pass is
        # the wrong lever.
        named = [m for m in config.models if m.key == args.judge]
        if not named:
            keys = [m.key for m in config.models if m.role == "judge"]
            print(f"no judge with key {args.judge!r}. Configured judges: "
                  f"{', '.join(keys) or '(none)'}", file=sys.stderr)
            return 2
        judge = named[0]
        if judge.role != "judge":
            print(f"{judge.key!r} is role={judge.role!r}, not a judge", file=sys.stderr)
            return 2
        if not judge.enabled:
            print(f"note: {judge.key} is enabled:false in config; using it anyway "
                  f"because you named it explicitly.")
    else:
        judges = config.judges()
        if not judges:
            print("no enabled judge model (and none named with --judge)",
                  file=sys.stderr)
            return 2
        judge = judges[0]

    subject_ids = {m.identity for m in config.subjects()}
    if judge.identity in subject_ids:
        print(f"ANTI-SELF-GRADING: judge {judge.key!r} is also an evaluated model.",
              file=sys.stderr)
        return 2

    loaded, _ = load_corpus(REPO_ROOT / args.items)
    items = {str(d.get("id", p.stem)): d for p, d in loaded}

    runs_dir = REPO_ROOT / args.runs
    raw = sorted((runs_dir / "raw").glob("*/*.json"))
    todo = []
    for path in raw:
        rec = json.loads(path.read_text(encoding="utf-8"))
        if rec.get("status") != "ok":
            continue
        out = runs_dir / "judged" / judge.key / rec["model_key"] / path.name
        # A failed verdict is written to disk like any other, so "the file exists"
        # is NOT done. Only status=="ok" is done; anything else is retried on the
        # next run. Without this, a resume after a rate-limit wall judges nothing.
        if out.is_file():
            try:
                if json.loads(out.read_text(encoding="utf-8")).get("status") == "ok":
                    continue
            except (OSError, json.JSONDecodeError):
                pass  # unreadable verdict: redo it
        if args.only_judged_by:
            peer = (runs_dir / "judged" / args.only_judged_by
                    / rec["model_key"] / path.name)
            try:
                if json.loads(peer.read_text(encoding="utf-8")).get("status") != "ok":
                    continue
            except (OSError, json.JSONDecodeError):
                continue
        if args.model and rec["model_key"] not in args.model:
            continue
        if args.family and rec["family"] not in args.family:
            continue
        if args.condition and rec["condition"] != args.condition:
            continue
        todo.append((path, rec, out))
    if args.shuffle:
        random.Random(20261108).shuffle(todo)
    if args.spread:
        todo = _spread(todo)
    if args.limit:
        todo = todo[: args.limit]

    print(f"judge: {judge.key} ({judge.model_id}) on {judge.provider}")
    print(f"raw records: {len(raw)}   to judge: {len(todo)}"
          + (f"   (overlapping {args.only_judged_by})" if args.only_judged_by else ""))
    if todo:
        strata: dict[tuple, int] = {}
        for _p, _r, _o in todo:
            k = (_r["model_key"], _r["condition"])
            strata[k] = strata.get(k, 0) + 1
        print("  queue: " + ", ".join(f"{m}/{c}={n}"
                                      for (m, c), n in sorted(strata.items())))
    if args.dry_run or not todo:
        return 0

    limits = config.limits(judge.provider)
    bucket = TokenBucket(limits.rpm)
    ledger = UsageLedger(runs_dir / "usage.json")
    adapter = build_adapter(judge)

    counts = {"ok": 0, "parse_error": 0, "call_failed": 0}
    calls = 0           # every request that reaches the provider, retries included
    budget_hit = False
    consecutive_rate_limited = 0
    aborted = False
    cap_hit = ""
    cats: dict[str, int] = {}
    started = time.time()

    for n, (path, rec, out) in enumerate(todo, 1):
        if args.max_calls and calls >= args.max_calls:
            budget_hit = True
            n -= 1
            break
        # The provider caps declared in models.yaml apply to the JUDGE too. They did
        # not before, and the judge is the heaviest spender in the project: it ran
        # Cloudflare to 13,408 neurons against a declared 10,000, and that cap is
        # account-wide, so the overspend comes out of the subject run's budget.
        if limits.rpd and ledger.requests_today(judge.provider) >= limits.rpd:
            cap_hit = (f"{judge.provider} daily request cap "
                       f"({limits.rpd}) reached")
        elif (limits.daily_cost_units > 0
              and ledger.cost_units_today(judge.provider) >= limits.daily_cost_units):
            cap_hit = (f"{judge.provider} daily cost cap "
                       f"({ledger.cost_units_today(judge.provider):.0f} of "
                       f"{limits.daily_cost_units:.0f} units) reached")
        if cap_hit:
            n -= 1
            break
        item = items.get(rec["item_id"])
        if item is None:
            counts["call_failed"] += 1
            continue
        response = rec["response"]
        if args.response_chars:
            response = response[: args.response_chars]
        prompt = render_judge_prompt(item, response)

        verdict = None
        last_err = ""
        for attempt, delay in enumerate(backoff_delays(4)):
            text_prompt = prompt + (NUDGE if attempt and "parse" in last_err else "")
            if args.max_calls and calls >= args.max_calls:
                budget_hit = True
                last_err = last_err or "budget: --max-calls reached before this cell"
                break
            bucket.acquire()
            calls += 1
            result = adapter.generate(judge.model_id, text_prompt, judge.params)
            ledger.record(judge.provider, judge.key, result.usage, result.ok)
            if not result.ok:
                last_err = f"call: {result.error[:200]}"
                wait = float(getattr(result, "retry_after", 0.0) or 0.0)
                if not result.retryable or wait > 120:
                    break
                time.sleep(max(delay, wait))
                continue
            try:
                verdict = parse_verdict(result.text, bool(item.get("is_control")))
                break
            except JudgeParseError as exc:
                last_err = f"parse: {exc}"

        if verdict is None and last_err.startswith("budget:"):
            break   # leave the cell untouched: it was never actually attempted
        if verdict is None and ("429" in last_err or "rate limit" in last_err.lower()):
            consecutive_rate_limited += 1
        else:
            consecutive_rate_limited = 0
        out.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "schema_version": "1.0.0",
            "judge_key": judge.key, "judge_model_id": judge.model_id,
            "judge_prompt_version": JUDGE_PROMPT_VERSION,
            "item_id": rec["item_id"], "family": rec["family"],
            "is_control": rec["is_control"], "condition": rec["condition"],
            "sample_index": rec["sample_index"], "model_key": rec["model_key"],
            # carried so the analysis can run a truncation sensitivity check without
            # re-reading every raw record
            "subject_finish_reason": rec.get("finish_reason", ""),
            "subject_truncated": str(rec.get("finish_reason", "")).lower() == "length",
            "judged_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }
        if verdict is not None:
            record.update(verdict.as_dict())
            record["status"] = "ok"
            counts["ok"] += 1
            cats[verdict.category] = cats.get(verdict.category, 0) + 1
        else:
            record["status"] = "error"
            record["error"] = last_err
            counts["parse_error" if last_err.startswith("parse") else "call_failed"] += 1
        tmp = out.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(record, indent=2, ensure_ascii=False) + "\n",
                       encoding="utf-8")
        tmp.replace(out)

        if args.abort_after and consecutive_rate_limited >= args.abort_after:
            aborted = True
            print(f"\nABORTED after {consecutive_rate_limited} consecutive "
                  f"rate-limit failures. The daily allowance is spent; it does not "
                  f"recover mid-run, so the remaining {len(todo) - n} cells would "
                  f"only collect the same error. Re-run after the provider's UTC "
                  f"day rolls over -- nothing is lost.")
            break

        if n % 20 == 0 or n == len(todo):
            rate = n / max(1e-9, (time.time() - started) / 60.0)
            eta = (len(todo) - n) / max(1e-9, rate)
            print(f"  {n}/{len(todo)}  ok={counts['ok']} parse_err={counts['parse_error']} "
                  f"call_fail={counts['call_failed']}  {rate:.1f}/min  ETA {eta:.0f} min")

    print(f"\njudged ok {counts['ok']}   parse errors {counts['parse_error']}   "
          f"call failures {counts['call_failed']}")
    print(f"api calls used {calls}"
          + (f" of {args.max_calls} allowed" if args.max_calls else ""))
    if cap_hit:
        print(f"STOPPED ON PROVIDER CAP: {cap_hit}. "
              f"{len(todo) - n} of {len(todo)} queued cells not attempted. "
              f"Re-run after the UTC day rolls over.")
    if aborted:
        print(f"STOPPED ON RATE LIMITS: {len(todo) - n} of {len(todo)} queued cells "
              f"not attempted.")
    if budget_hit:
        print(f"STOPPED ON BUDGET: {len(todo) - n} of {len(todo)} queued cells "
              f"not attempted. Re-run to continue; nothing is lost.")
    for c, v in sorted(cats.items(), key=lambda kv: -kv[1]):
        print(f"  {c:22} {v}")
    if counts["parse_error"] > 0.05 * max(1, counts["ok"]):
        print("\n!! parse-failure rate above 5%: the judge PROMPT is at fault, not the "
              "parser. Fix it and re-judge everything rather than hand-patching.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
