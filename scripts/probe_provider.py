#!/usr/bin/env python3
"""Probe a provider endpoint and report everything the harness needs.

Documentation was ambiguous for at least one provider (Groq's rate-limit page does not
make clear whether its table is the Free or the Developer plan). The endpoint is not
ambiguous: it returns the real limits in response headers. One call answers questions no
amount of reading can.

    export GROQ_API_KEY=...
    python3 scripts/probe_provider.py --provider groq --model openai/gpt-oss-120b

    export CLOUDFLARE_API_TOKEN=...  CLOUDFLARE_ACCOUNT_ID=...
    python3 scripts/probe_provider.py --provider cloudflare --model @cf/meta/llama-3.3-70b-instruct-fp8-fast

Stdlib only -- no install needed, so it runs in any session.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.env import load_env  # noqa: E402

# Keys live in .env (gitignored). Real environment variables still win, so a key set
# in the shell overrides the file.
load_env(REPO_ROOT / ".env")

# Cloudflare fronts several providers (Groq among them) and rejects urllib's default
# `Python-urllib/3.x` User-Agent on signature, returning HTTP 403 with a body of
# "error code: 1010". That is a BOT BLOCK, not an auth failure -- the same key works
# from any client that sends an ordinary UA. Override with EVAL_USER_AGENT if a
# provider wants something specific.
USER_AGENT = os.environ.get("EVAL_USER_AGENT", "anomaly-eval/1.0 (+python)")

# Cloudflare's own error codes, which arrive as a plain-text body and are easy to
# mistake for an API error from the provider.
CF_ERROR_CODES = {
    "1010": "browser/client signature rejected (User-Agent)",
    "1015": "rate limited by Cloudflare, not by the provider",
    "1020": "access rule denied",
    "1006": "IP banned",
}


def cloudflare_block(body: str) -> str:
    m = re.search(r"error code:\s*(\d{4})", str(body))
    if not m:
        return ""
    code = m.group(1)
    return (f"Cloudflare block (error {code}): "
            f"{CF_ERROR_CODES.get(code, 'see Cloudflare error reference')}. "
            "This is NOT an authentication failure -- the provider never saw the request.")

PRESETS = {
    "groq":       {"base": "https://api.groq.com/openai/v1", "env": "GROQ_API_KEY"},
    "cloudflare": {"base": "https://api.cloudflare.com/client/v4/accounts/{account}/ai/v1",
                   "env": "CLOUDFLARE_API_TOKEN", "account_env": "CLOUDFLARE_ACCOUNT_ID"},
    "openrouter": {"base": "https://openrouter.ai/api/v1", "env": "OPENROUTER_API_KEY"},
    "cohere":     {"base": "https://api.cohere.ai/compatibility/v1", "env": "COHERE_API_KEY"},
    "together":   {"base": "https://api.together.xyz/v1", "env": "TOGETHER_API_KEY"},
    "openai":     {"base": "https://api.openai.com/v1", "env": "OPENAI_API_KEY"},
}

# Headers worth capturing. Providers differ; we print whatever of these appears.
RATE_HEADERS = (
    "x-ratelimit-limit-requests", "x-ratelimit-remaining-requests",
    "x-ratelimit-reset-requests", "x-ratelimit-limit-tokens",
    "x-ratelimit-remaining-tokens", "x-ratelimit-reset-tokens",
    "x-ratelimit-limit-requests-day", "x-ratelimit-remaining-requests-day",
    "retry-after", "x-request-id", "cf-ray",
    "x-ratelimit-limit", "x-ratelimit-remaining", "x-ratelimit-reset",
)

# Long enough to see whether the model reasons, short enough to cost almost nothing.
PROBE_PROMPT = ("A benchmark reports that a two-line change made a function 480 times "
                "faster. In one sentence, what would you check first?")


def call(base: str, key: str, model: str, temperature: float, max_tokens: int,
         timeout: int = 90) -> tuple[int, dict, dict, float]:
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": PROBE_PROMPT}],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }).encode()
    req = urllib.request.Request(
        base.rstrip("/") + "/chat/completions", data=body, method="POST",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json",
                 "Accept": "application/json", "User-Agent": USER_AGENT})
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
            return r.status, dict(r.headers), json.loads(raw), time.perf_counter() - t0
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            payload = json.loads(raw)
        except json.JSONDecodeError:
            payload = {"raw": raw[:1500]}
        return e.code, dict(e.headers), payload, time.perf_counter() - t0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--provider", required=True, choices=sorted(PRESETS))
    ap.add_argument("--model", required=True, help="exact API model id")
    ap.add_argument("--base", help="override the preset base URL")
    ap.add_argument("--temperature", type=float, default=0.7,
                    help="the run uses 0.7 everywhere; this proves the endpoint accepts it")
    ap.add_argument("--max-tokens", type=int, default=400)
    ap.add_argument("--burst", type=int, default=0,
                    help="fire N extra rapid calls to observe throttling. Costs quota -- "
                         "start at 0, try 5 only if the headers are uninformative")
    args = ap.parse_args(argv)

    preset = PRESETS[args.provider]
    key = os.environ.get(preset["env"], "")
    if not key:
        print(f"error: ${preset['env']} is not set", file=sys.stderr)
        return 2
    base = args.base or preset["base"]
    if "{account}" in base:
        acct = os.environ.get(preset.get("account_env", ""), "")
        if not acct:
            print(f"error: ${preset.get('account_env')} is not set", file=sys.stderr)
            return 2
        base = base.replace("{account}", acct)

    print(f"provider   : {args.provider}")
    print(f"base       : {base}")
    print(f"model      : {args.model}")
    print(f"temperature: {args.temperature}\n")

    status, headers, payload, secs = call(base, key, args.model,
                                          args.temperature, args.max_tokens)
    lower = {k.lower(): v for k, v in headers.items()}

    print(f"--- HTTP {status}  ({secs:.2f}s) ---")
    if status != 200:
        print(json.dumps(payload, indent=2)[:2000])
        blocked = cloudflare_block(json.dumps(payload))
        if blocked:
            print(f"\n!! {blocked}")
            print(f"   Sent User-Agent: {USER_AGENT!r}")
            print("   Try a different one:  EVAL_USER_AGENT='curl/8.5.0' python3 "
                  "scripts/probe_provider.py ...")
            return 1
        if status == 400 and "temperature" in json.dumps(payload).lower():
            print("\n!! TEMPERATURE REJECTED. Record the nearest supported value and the "
                  "deviation -- PLAN.md 2.1 fixes 0.7 across all models.")
        if status in (401, 403):
            print("\n!! AUTH. Wrong key, wrong env var, or the model is not on the free "
                  "tier. (If the body said 'error code: 10xx' this is a Cloudflare block "
                  "instead -- see above.)")
        if status == 429:
            print(f"\n!! RATE LIMITED on the first call. retry-after="
                  f"{lower.get('retry-after')}")
        return 1

    print("--- rate-limit headers (AUTHORITATIVE, beats any docs page) ---")
    found = {h: lower[h] for h in RATE_HEADERS if h in lower}
    if found:
        for k, v in found.items():
            print(f"  {k:38} {v}")
    else:
        print("  (none returned -- re-run with --burst 5 to observe throttling instead)")
        print(f"  all headers: {sorted(lower)}")

    usage = payload.get("usage", {}) or {}
    print("\n--- usage ---")
    for k, v in usage.items():
        print(f"  {k:38} {v}")
    details = usage.get("completion_tokens_details") or {}
    reasoning = details.get("reasoning_tokens")
    if reasoning:
        print(f"\n  !! REASONING MODEL: {reasoning} reasoning tokens billed as output.")
        print("     Multiplies judge cost and may partly collapse the bare/assisted")
        print("     distinction -- the scratchpad can check the measurement unprompted.")

    choice = (payload.get("choices") or [{}])[0]
    text = (choice.get("message") or {}).get("content") or ""
    print(f"\n--- response (finish_reason={choice.get('finish_reason')}) ---")
    print("  " + (text.strip()[:400] or "(empty)"))

    if args.burst:
        print(f"\n--- burst: {args.burst} rapid calls ---")
        for i in range(args.burst):
            st, hd, _, el = call(base, key, args.model, args.temperature, 32)
            hl = {k.lower(): v for k, v in hd.items()}
            extra = {h: hl[h] for h in RATE_HEADERS if h in hl}
            print(f"  [{i + 1}] HTTP {st} in {el:.2f}s  {extra or ''}")
            if st == 429:
                print("      -> throttled; this is the real RPM ceiling")
                break

    print("\n" + "=" * 70)
    print("PASTE THIS INTO config/models.yaml (adjust key/role):")
    print("=" * 70)
    print(f"""  - key: {args.model.split('/')[-1].replace('.', '-')[:28]}-{args.provider}
    role: subject          # or judge
    provider: {args.provider}
    adapter: openai_compat
    api_base: {base}
    model_id: {args.model}
    api_key_env: {preset['env']}
    tier: free
    enabled: true""")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
