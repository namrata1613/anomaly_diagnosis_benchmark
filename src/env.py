"""Load key=value pairs from a .env file.

`.env.example` has shipped since T1 and the docs have told the operator to put keys
there, but nothing read it -- so the keys only existed for as long as one shell
session, and on Windows a closed terminal silently lost them. Stdlib only; no
python-dotenv dependency.

Real environment variables always win, so `GROQ_API_KEY=... python3 ...` still
overrides the file.
"""
from __future__ import annotations

import os
from pathlib import Path

DEFAULT_NAME = ".env"


def parse_env(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        key = key.strip()
        if key.startswith("export "):
            key = key[len("export "):].strip()
        if not key:
            continue
        value = value.strip()
        # strip one matching pair of quotes, and anything after an unquoted #
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        else:
            value = value.split(" #", 1)[0].strip()
        out[key] = value
    return out


def load_env(path: str | Path = DEFAULT_NAME, *, override: bool = False) -> list[str]:
    """Load `path` into os.environ. Returns the names that were set."""
    p = Path(path)
    if not p.is_file():
        return []
    applied = []
    for key, value in parse_env(p.read_text(encoding="utf-8")).items():
        if override or not os.environ.get(key):
            os.environ[key] = value
            applied.append(key)
    return applied
