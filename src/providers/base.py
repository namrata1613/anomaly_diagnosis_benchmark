"""Adapter protocol and the result record.

PLAN.md 1.2 specifies `generate(model_id, prompt) -> text`. The call surface is kept;
the RETURN is widened to a record, because `runs/usage.json` is a stated deliverable and
cannot be produced from a bare string, and because D4 requires recording any temperature
the endpoint refused.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Mapping, Protocol


@dataclass(frozen=True)
class Usage:
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0
    # Provider-specific billing unit. Cloudflare caps on NEURONS, not requests, and
    # the cap is account-wide across every model including the judge. Counting only
    # requests would run blind into it.
    cost_units: float = 0.0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(self.prompt_tokens + other.prompt_tokens,
                     self.completion_tokens + other.completion_tokens,
                     self.reasoning_tokens + other.reasoning_tokens,
                     self.total_tokens + other.total_tokens,
                     self.cost_units + other.cost_units)

    def as_dict(self) -> dict[str, int]:
        return {"prompt_tokens": self.prompt_tokens,
                "completion_tokens": self.completion_tokens,
                "reasoning_tokens": self.reasoning_tokens,
                "total_tokens": self.total_tokens,
                "cost_units": round(self.cost_units, 4)}


@dataclass(frozen=True)
class GenerationResult:
    text: str
    usage: Usage = Usage()
    latency_ms: float = 0.0
    finish_reason: str = ""
    params_sent: Mapping[str, Any] = field(default_factory=dict)
    error: str = ""
    retryable: bool = False
    # Providers ask for waits far longer than any backoff curve would choose: observed
    # Retry-After values ranged to 997s. Honouring it beats guessing.
    retry_after: float = 0.0
    raw: Mapping[str, Any] = field(default_factory=dict)

    @property
    def ok(self) -> bool:
        return not self.error


class RetryableError(RuntimeError):
    """429 or 5xx — the run loop backs off and tries again."""
    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after


class FatalError(RuntimeError):
    """4xx that will not fix itself: bad key, unknown model, rejected parameter."""


class Adapter(Protocol):
    name: str

    def generate(self, model_id: str, prompt: str,
                 params: Mapping[str, Any]) -> GenerationResult:
        ...
