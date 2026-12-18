"""One adapter for every provider that speaks the OpenAI chat-completions wire format.

That is Groq, Cloudflare Workers AI, OpenRouter, Together, Cerebras, Mistral, DeepInfra,
Fireworks, Nebius, xAI, DeepSeek and OpenAI itself. Adding any of them is a YAML block
plus an environment variable -- never a code change, which is the contract in PLAN.md 1.2.

stdlib urllib rather than httpx: one fewer dependency that can be missing in a session,
and the run is sequential per provider so there is nothing async to gain.
"""
from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.request
from typing import Any, Mapping

from src.providers.base import GenerationResult, Usage

DEFAULT_TIMEOUT = 120.0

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


# Captured into `raw` so usage logging can surface the provider's own view of the
# limits. These beat any documentation page -- see scripts/probe_provider.py.
RATE_HEADERS = (
    "x-ratelimit-limit-requests", "x-ratelimit-remaining-requests",
    "x-ratelimit-limit-tokens", "x-ratelimit-remaining-tokens",
    "x-ratelimit-reset-requests", "x-ratelimit-reset-tokens", "retry-after",
)


def _retry_after(headers: Mapping[str, str]) -> float | None:
    raw = headers.get("retry-after")
    if not raw:
        return None
    try:
        return float(raw)
    except (TypeError, ValueError):
        return None


class OpenAICompatAdapter:
    name = "openai_compat"

    def __init__(self, api_base: str, api_key: str, timeout: float = DEFAULT_TIMEOUT,
                 opener=None):
        if not api_base:
            raise ValueError("openai_compat requires api_base")
        self.api_base = api_base.rstrip("/")
        self.api_key = api_key
        self.timeout = timeout
        self._opener = opener or urllib.request.urlopen

    # ---------------------------------------------------------------- transport

    def _post(self, payload: Mapping[str, Any]) -> tuple[int, dict, Any]:
        """A transport failure (DNS, reset, timeout) is TRANSIENT and is surfaced as a
        retryable 503. 15 cells of a 480-cell run died on `getaddrinfo failed` because
        it fell through to the generic handler and was marked fatal."""
        req = urllib.request.Request(
            f"{self.api_base}/chat/completions",
            data=json.dumps(payload).encode(), method="POST",
            headers={"Authorization": f"Bearer {self.api_key}",
                     "Content-Type": "application/json",
                     "Accept": "application/json",
                     "User-Agent": USER_AGENT})
        try:
            with self._opener(req, timeout=self.timeout) as r:
                return r.status, {k.lower(): v for k, v in dict(r.headers).items()}, \
                    json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            # MUST come first: HTTPError subclasses URLError, so the order matters.
            body = e.read().decode(errors="replace")
            try:
                parsed = json.loads(body)
            except json.JSONDecodeError:
                parsed = {"raw": body[:1000]}
            return e.code, {k.lower(): v for k, v in dict(e.headers or {}).items()}, parsed
        except urllib.error.URLError as e:
            return 503, {}, {"error": {"message": f"transport: {e.reason}"}}
        except (TimeoutError, OSError) as e:
            return 503, {}, {"error": {"message": f"transport: {type(e).__name__}: {e}"}}

    # ---------------------------------------------------------------- parsing

    @staticmethod
    def _usage(payload: Mapping[str, Any]) -> Usage:
        u = payload.get("usage") or {}
        details = u.get("completion_tokens_details") or {}
        return Usage(prompt_tokens=int(u.get("prompt_tokens", 0) or 0),
                     completion_tokens=int(u.get("completion_tokens", 0) or 0),
                     reasoning_tokens=int(details.get("reasoning_tokens", 0) or 0),
                     total_tokens=int(u.get("total_tokens", 0) or 0),
                     # Cloudflare reports "neurons"; others may report nothing.
                     cost_units=float(u.get("neurons", 0) or 0))

    @staticmethod
    def _text(payload: Mapping[str, Any]) -> tuple[str, str]:
        choices = payload.get("choices") or []
        if not choices:
            return "", ""
        msg = choices[0].get("message") or {}
        return str(msg.get("content") or ""), str(choices[0].get("finish_reason") or "")

    # ---------------------------------------------------------------- generate

    def generate(self, model_id: str, prompt: str,
                 params: Mapping[str, Any]) -> GenerationResult:
        sent: dict[str, Any] = {"model": model_id,
                                "messages": [{"role": "user", "content": prompt}]}
        sent.update({k: v for k, v in params.items() if v is not None})
        started = time.perf_counter()
        status, headers, payload = self._post(sent)

        # Some endpoints renamed max_tokens. That rename is COSMETIC, so retry once
        # under the new name. Temperature is not cosmetic and is never auto-adjusted --
        # see below.
        if status == 400 and "max_tokens" in json.dumps(payload).lower() \
                and "max_tokens" in sent:
            retried = dict(sent)
            retried["max_completion_tokens"] = retried.pop("max_tokens")
            status, headers, payload = self._post(retried)
            if status == 200:
                sent = retried

        elapsed = (time.perf_counter() - started) * 1000.0
        rate = {h: headers[h] for h in RATE_HEADERS if h in headers}

        if status == 200:
            text, finish = self._text(payload)
            return GenerationResult(
                text=text, usage=self._usage(payload), latency_ms=elapsed,
                finish_reason=finish, params_sent=sent,
                raw={"rate_limit_headers": rate,
                     "model_returned": payload.get("model", "")})

        blob = json.dumps(payload)[:400]

        # A Cloudflare edge block never reaches the provider, so it is not an auth
        # problem and retrying the same request unchanged cannot help.
        blocked = cloudflare_block(blob)
        if blocked:
            return GenerationResult(
                text="", latency_ms=elapsed, params_sent=sent,
                retryable=(status == 429), raw={"rate_limit_headers": rate},
                error=f"HTTP {status}: {blocked} Sent User-Agent={USER_AGENT!r}; "
                      f"override with $EVAL_USER_AGENT.")

        # D4 fixes temperature at 0.7 for every model. An endpoint that refuses it is a
        # DESIGN event, not a transport error: silently adjusting would reintroduce the
        # confound the fixed temperature exists to remove. Fail loudly instead.
        if status == 400 and "temperature" in blob.lower():
            return GenerationResult(
                text="", latency_ms=elapsed, params_sent=sent, retryable=False,
                raw={"rate_limit_headers": rate},
                error=(f"HTTP 400: endpoint rejected temperature="
                       f"{sent.get('temperature')!r}. DO NOT silently adjust it -- record "
                       f"the nearest supported value as a deviation (PLAN.md 2.1). {blob}"))

        retryable = status == 429 or status >= 500
        wait = _retry_after(headers) or 0.0
        hint = ""
        if status in (401, 403):
            hint = " (auth: wrong key, wrong env var, or model not on this tier)"
        elif status == 404:
            hint = " (model id or api_base wrong -- copy the id exactly)"
        elif status == 429:
            ra = _retry_after(headers)
            hint = f" (rate limited{f'; retry-after={ra}s' if ra else ''})"
        return GenerationResult(
            text="", latency_ms=elapsed, params_sent=sent, retryable=retryable,
            retry_after=wait, error=f"HTTP {status}{hint}: {blob}",
            raw={"rate_limit_headers": rate})
