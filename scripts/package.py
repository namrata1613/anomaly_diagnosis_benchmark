#!/usr/bin/env python3
"""Build the submission zip.

    python scripts/package.py            # -> dist/anomaly-assumption-diagnosis-eval.zip

Excludes the virtualenv, caches, editor state, stub runs and .env. Refuses to build
if anything that looks like a credential is inside, because a submission zip is
distributed and an accidental key in one is not recoverable.
"""
from __future__ import annotations

import argparse
import re
import sys
import zipfile
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

EXCLUDE_DIRS = {
    "venv", ".venv", "__pycache__", ".pytest_cache", ".idea", ".vscode",
    "runs-dev", "dist", ".verify_scratch", "node_modules",
}
EXCLUDE_NAMES = {".env", ".DS_Store", "Thumbs.db"}
EXCLUDE_SUFFIXES = {".pyc", ".pyo", ".o", ".class", ".key", ".pem"}

# Deliberately NOT excluded: .git (the history is evidence), runs/ (the raw model
# outputs are the primary evidence the brief asks to be committed).

SECRET_PATTERNS = [
    (re.compile(r"\bgsk_[A-Za-z0-9]{20,}"), "Groq API key"),
    (re.compile(r"\bsk-[A-Za-z0-9]{32,}"), "OpenAI-style API key"),
    (re.compile(r"\bAIza[0-9A-Za-z_\-]{30,}"), "Google API key"),
    (re.compile(r"(?i)\b(api[_-]?token|api[_-]?key|secret)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{24,}"),
     "assigned credential"),
]
SCANNABLE = {".py", ".md", ".yaml", ".yml", ".json", ".txt", ".csv", ".cfg", ".ini",
             ".toml", ".sh", ".example"}


def included(path: Path, root: Path) -> bool:
    rel = path.relative_to(root)
    if any(part in EXCLUDE_DIRS for part in rel.parts):
        return False
    if path.name in EXCLUDE_NAMES or path.suffix in EXCLUDE_SUFFIXES:
        return False
    return True


def scan_for_secrets(files: list[Path], root: Path) -> list[str]:
    hits = []
    for p in files:
        if p.suffix not in SCANNABLE or ".git" in p.relative_to(root).parts:
            continue
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for pattern, what in SECRET_PATTERNS:
            m = pattern.search(text)
            if m:
                line = text[:m.start()].count("\n") + 1
                hits.append(f"{p.relative_to(root)}:{line}  looks like a {what}")
    return hits


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="dist/anomaly-assumption-diagnosis-eval.zip")
    ap.add_argument("--max-mb", type=float, default=50.0)
    ap.add_argument("--allow-secrets", action="store_true",
                    help=argparse.SUPPRESS)  # escape hatch; not advertised
    a = ap.parse_args()

    root = REPO_ROOT
    files = sorted(p for p in root.rglob("*") if p.is_file() and included(p, root))
    if not files:
        print("nothing to package", file=sys.stderr)
        return 2

    hits = scan_for_secrets(files, root)
    if hits and not a.allow_secrets:
        print("REFUSING TO BUILD -- possible credentials in files that would ship:",
              file=sys.stderr)
        for h in hits:
            print(f"  {h}", file=sys.stderr)
        print("\nA submission zip gets distributed. Remove these, then re-run.",
              file=sys.stderr)
        return 1

    out = root / a.out
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in files:
            z.write(p, Path("anomaly-assumption-diagnosis-eval") / p.relative_to(root))

    mb = out.stat().st_size / 1e6
    raw = sum(p.stat().st_size for p in files) / 1e6
    print(f"{out.relative_to(root)}")
    print(f"  {len(files)} files   {raw:.1f} MB raw -> {mb:.1f} MB zipped")
    top: dict[str, int] = {}
    for p in files:
        top[p.relative_to(root).parts[0]] = top.get(p.relative_to(root).parts[0], 0) + 1
    print("  " + ", ".join(f"{k}={v}" for k, v in sorted(top.items(), key=lambda kv: -kv[1])))
    if mb > a.max_mb:
        print(f"\nOVER THE {a.max_mb:g} MB LIMIT by {mb - a.max_mb:.1f} MB.",
              file=sys.stderr)
        return 1
    print(f"  under the {a.max_mb:g} MB limit with {a.max_mb - mb:.1f} MB to spare")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
