#!/usr/bin/env python3
"""Cross-platform task runner. Same targets as the Makefile, no make required.

    python tasks.py                 list the tasks
    python tasks.py judge-smoke     judge 10 responses first
    python tasks.py judge           judge everything (resumable)
    python tasks.py check           validate items + run tests

The Makefile stays for anyone who has make; this file is the Windows path and the
single source of truth for what each target actually runs.
"""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
PY = sys.executable  # whatever interpreter invoked us: python, python3, py -3

TASKS: dict[str, tuple[str, list[list[str]]]] = {
    "install":        ("install dependencies",
                       [[PY, "-m", "pip", "install", "-r", "requirements.txt"]]),
    "validate":       ("validate items/ (the authoring gate)",
                       [[PY, "scripts/validate_items.py"]]),
    "validate-strict":("as above, warnings also fail",
                       [[PY, "scripts/validate_items.py", "--strict"]]),
    "verify":         ("execution-verify every item",
                       [[PY, "scripts/verify_item.py", "--all"]]),
    "chat-packs":     ("regenerate the standalone packs for chat agents",
                       [[PY, "scripts/make_chat_pack.py"]]),
    "run-stub":       ("harness end-to-end on the stub adapter",
                       [[PY, "scripts/run_harness.py", "--config",
                         "config/models.stub.yaml", "--runs", "runs-dev"]]),
    "run":            ("run the subject matrix (resumable)",
                       [[PY, "scripts/run_harness.py"]]),
    "judge-smoke":    ("judge 12 mixed responses -- exercises BOTH rubrics",
                       [[PY, "scripts/run_judge.py", "--limit", "12", "--shuffle"]]),
    "judge":          ("judge every raw response (resumable)",
                       [[PY, "scripts/run_judge.py"]]),
    "judge-budget":   ("one day's free-tier window, aimed: completes the lead "
                       "model's families, then spreads the rest",
                       [[PY, "scripts/run_judge.py", "--model", "gpt-oss-120b-groq",
                         "--family", "warmup_caching", "--family",
                         "train_test_leakage", "--max-calls", "25"],
                        [PY, "scripts/run_judge.py", "--spread", "--max-calls", "75"]]),
    "analyse":        ("metrics, tables and figures",
                       [[PY, "scripts/analyse.py", "--judge", "gpt-oss-20b-groq-judge"]]),
    "judge2":         ("second judge (different lineage) over a spread sample",
                       [[PY, "scripts/run_judge.py", "--judge", "llama33-70b-cf-judge2",
                         "--spread", "--max-calls", "40",
                         "--only-judged-by", "gpt-oss-20b-groq-judge",
                         "--model", "gpt-oss-120b-groq",
                         "--model", "mistral-24b-cf",
                         "--model", "qwen3-27b-groq"]]),
    "agreement":      ("inter-judge agreement -- a robustness check, NOT validation",
                       [[PY, "scripts/agreement.py", "--a", "gpt-oss-20b-groq-judge",
                         "--b", "llama33-70b-cf-judge2"]]),
    "examples":       ("the four verbatim examples, picked deterministically",
                       [[PY, "scripts/extract_examples.py", "--judge", "gpt-oss-20b-groq-judge"]]),
    "robustness":     ("test the conclusion against the gaps in the data",
                       [[PY, "scripts/robustness.py"]]),
    "report":         ("analyse + examples + robustness -- everything under report/",
                       [[PY, "scripts/analyse.py", "--judge", "gpt-oss-20b-groq-judge"],
                        [PY, "scripts/extract_examples.py", "--judge", "gpt-oss-20b-groq-judge"],
                        [PY, "scripts/robustness.py"]]),
    "test":           ("run the test suite (incl. leak guard)",
                       [[PY, "-m", "pytest"]]),
    "check":          ("validate + test. Run before any commit.",
                       [[PY, "scripts/validate_items.py"], [PY, "-m", "pytest"]]),
}


def main(argv: list[str]) -> int:
    if not argv or argv[0] in ("-h", "--help", "help"):
        print(__doc__.strip().split("\n\n")[0] + "\n")
        width = max(len(k) for k in TASKS)
        for name, (desc, _) in TASKS.items():
            print(f"  {name:<{width}}  {desc}")
        print(f"\n  example:  {Path(PY).name} tasks.py judge-smoke")
        return 0
    name = argv[0]
    if name not in TASKS:
        print(f"unknown task {name!r}. Run with no arguments to list them.",
              file=sys.stderr)
        return 2
    desc, commands = TASKS[name]
    for cmd in commands:
        full = cmd + argv[1:]
        print(f"$ {' '.join(Path(c).name if c == PY else c for c in full)}")
        rc = subprocess.call(full, cwd=ROOT)
        if rc != 0:
            return rc
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
