"""adapter name -> constructor.

Adding a provider that speaks the OpenAI chat-completions wire format is a YAML block,
not an entry here: `openai_compat` already covers Groq, OpenRouter, Together, Cerebras,
Mistral, DeepInfra, Fireworks, Nebius, xAI, DeepSeek, Cloudflare and OpenAI itself.
"""
from __future__ import annotations

from typing import Any, Callable

from src.providers.base import Adapter
from src.providers.stub import StubAdapter

_BUILDERS: dict[str, Callable[..., Adapter]] = {"stub": StubAdapter}


def register(name: str, builder: Callable[..., Adapter]) -> None:
    _BUILDERS[name] = builder


def available() -> tuple[str, ...]:
    return tuple(sorted(_BUILDERS))


def build(name: str, **kwargs: Any) -> Adapter:
    try:
        builder = _BUILDERS[name]
    except KeyError:
        raise KeyError(f"unknown adapter {name!r}; available: {available()}") from None
    return builder(**kwargs)


def _load_optional() -> None:
    """Real adapters land in T8. Import failures must not break a stub-only run."""
    try:
        from src.providers.openai_compat import OpenAICompatAdapter  # noqa: F401
        register("openai_compat", OpenAICompatAdapter)
    except Exception:  # noqa: BLE001 - absent until T8
        pass


_load_optional()
