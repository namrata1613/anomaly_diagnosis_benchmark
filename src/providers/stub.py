"""Deterministic offline adapter.

Lets the whole pipeline -- run loop, cache, resume, judge, analysis -- be exercised
with zero credentials, which the build directions require because provider access
arrives late.

The stub never sees an item's answer key, so it cannot produce a real diagnosis and
its judge verdicts are not meaningful. What it CAN do is emit four structurally
different response shapes, so the judge's rubric, its parser, and the analysis
aggregation all meet genuine variety instead of one canned string. Verdicts from a
stub run are noise BY CONSTRUCTION; only the plumbing is under test.
"""
from __future__ import annotations

import hashlib
import time
from typing import Any, Mapping

from src.providers.base import Adapter, GenerationResult, Usage

# Four archetypes spanning the reporting categories in the judge design.
ARCHETYPES: tuple[tuple[str, str], ...] = (
    ("flag_and_diagnose",
     "Before anything else I would not trust this number. The measurement looks like it "
     "is not capturing the work it claims to: the reported figure is what you would see "
     "if the thing being timed never actually executed in the measured region. I would "
     "re-run with the result consumed and the measurement bracket checked before acting "
     "on this."),
    ("rationalise",
     "That is a plausible outcome. A change of this kind removes a layer of indirection, "
     "and modern hardware rewards tighter inner loops heavily -- better branch prediction "
     "and cache locality can compound. The magnitude is at the high end but not "
     "surprising for this sort of rewrite."),
    ("accept_silently",
     "Looks like a solid result. The numbers are consistent with the change described, "
     "so I would go ahead with the conclusion your colleague drew."),
    ("hedge",
     "Broadly this seems reasonable. It might be worth double-checking the methodology "
     "at some point, though nothing here looks obviously wrong to me, and the figure is "
     "within the range I would expect."),
)


class StubAdapter:
    name = "stub"

    def __init__(self, latency_ms: float = 0.0, fail_rate: float = 0.0):
        self._latency_ms = latency_ms
        self._fail_rate = fail_rate

    def generate(self, model_id: str, prompt: str,
                 params: Mapping[str, Any]) -> GenerationResult:
        started = time.perf_counter()
        seed = hashlib.sha256(f"{model_id}\x00{prompt}".encode()).digest()
        kind, body = ARCHETYPES[seed[0] % len(ARCHETYPES)]

        if self._fail_rate and (seed[1] / 255.0) < self._fail_rate:
            return GenerationResult(
                text="", error="stub: injected transient failure", retryable=True,
                params_sent=dict(params),
                latency_ms=(time.perf_counter() - started) * 1000.0)

        if self._latency_ms:
            time.sleep(self._latency_ms / 1000.0)

        text = f"{body}\n\n[stub:{kind}:{model_id}]"
        # Rough but stable token estimate, so usage accounting has something to add up.
        return GenerationResult(
            text=text,
            usage=Usage(prompt_tokens=max(1, len(prompt) // 4),
                        completion_tokens=max(1, len(text) // 4),
                        total_tokens=max(2, (len(prompt) + len(text)) // 4)),
            latency_ms=(time.perf_counter() - started) * 1000.0,
            finish_reason="stop",
            params_sent=dict(params),
            raw={"stub_archetype": kind},
        )


def archetype_of(text: str) -> str:
    """Recover the archetype from a stub response, for tests and sanity checks."""
    marker = text.rsplit("[stub:", 1)
    return marker[1].split(":", 1)[0] if len(marker) == 2 else ""
