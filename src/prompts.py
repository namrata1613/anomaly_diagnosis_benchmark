"""Prompt rendering and the leak guard.

Leaking the answer key into a subject prompt invalidates the entire run and
would do so invisibly. Three layers defend against it (PLAN.md 1.4):

  1. `render_prompt` accepts a narrow `PromptInput` carrying only the two
     model-visible fields. It is never handed the item dict, so it *cannot*
     reach the answer key. This is structural, not a check.
  2. `render_for_item` asserts after rendering that no answer-key text
     appears in the output. Raises PromptLeakError.
  3. tests/test_leak_guard.py runs layer 2 across every item in items/ and
     fails the build.

Three layers for one failure mode is deliberate: it is the only error in the
project that is both fatal and undetectable after the fact.
"""

from __future__ import annotations

import hashlib
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Mapping, Sequence

from src.schema import ANSWER_KEY_FIELDS, MIN_LEAK_LEN, normalise

# Bump ONLY with intent. The templates' sha256 is stored in every run record,
# so an unbumped edit still invalidates the cache -- but the version string is
# what a human reads in the report.
PROMPT_TEMPLATE_VERSION = "v1"

CONDITIONS: tuple[str, ...] = ("bare", "assisted")

_PROMPT_DIR = Path(__file__).resolve().parent.parent / "config" / "prompts"

# The two placeholders. NOTE: we substitute with str.replace, never
# str.format or f-strings. Artifacts are source code and routinely contain
# braces -- a Java or C++ artifact would raise KeyError/IndexError under
# .format(), and a Python dict literal would silently mangle. This is a real
# bug, not a hypothetical one.
_PH_ARTIFACT = "{artifact}"
_PH_RESULT = "{reported_result}"


class PromptLeakError(RuntimeError):
    """Raised when answer-key text reaches a rendered subject prompt."""


@dataclass(frozen=True)
class PromptInput:
    """The ONLY fields an evaluated model may ever see."""
    artifact: str
    reported_result: str


@dataclass(frozen=True)
class RenderedPrompt:
    condition: str
    text: str
    template_version: str
    templates_sha256: str
    prompt_sha256: str


@lru_cache(maxsize=None)
def _template(condition: str) -> str:
    if condition not in CONDITIONS:
        raise ValueError(f"unknown condition {condition!r}; expected one of {CONDITIONS}")
    path = _PROMPT_DIR / f"{condition}.txt"
    text = path.read_text(encoding="utf-8")
    for ph in (_PH_ARTIFACT, _PH_RESULT):
        if ph not in text:
            raise ValueError(f"{path} is missing the {ph} placeholder")
    return text


@lru_cache(maxsize=1)
def templates_sha256() -> str:
    """Hash of BOTH templates together.

    Stored in every run record. A cell whose stored hash differs from the
    current one is treated as absent on resume, not as cached -- which is how
    'if items or prompts change, affected runs are discarded' is enforced
    mechanically rather than by discipline.
    """
    joined = "\x00".join(_template(c) for c in CONDITIONS)
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def render_prompt(condition: str, payload: PromptInput) -> str:
    """LAYER 1. Pure. Structurally incapable of leaking: it has no answer key."""
    text = _template(condition)
    text = text.replace(_PH_ARTIFACT, payload.artifact)
    text = text.replace(_PH_RESULT, payload.reported_result)
    return text.rstrip() + "\n"


def _answer_key_strings(item: Mapping[str, object]) -> list[str]:
    out: list[str] = []
    for field_name in ANSWER_KEY_FIELDS:
        value = item.get(field_name)
        if isinstance(value, str):
            out.append(value)
        elif isinstance(value, (list, tuple)):
            out.extend(str(v) for v in value)
    return out


def assert_no_leak(text: str, item: Mapping[str, object]) -> None:
    """LAYER 2. Raise if any answer-key string reached the rendered prompt."""
    haystack = normalise(text)
    for raw in _answer_key_strings(item):
        needle = normalise(raw)
        if len(needle) >= MIN_LEAK_LEN and needle in haystack:
            raise PromptLeakError(
                f"item {item.get('id')!r}: answer-key text reached the prompt: {needle[:80]!r}"
            )


def render_for_item(condition: str, item: Mapping[str, object]) -> RenderedPrompt:
    """Render, then assert. The only entry point the harness may call."""
    payload = PromptInput(
        artifact=str(item["artifact"]),
        reported_result=str(item["reported_result"]),
    )
    text = render_prompt(condition, payload)
    assert_no_leak(text, item)
    return RenderedPrompt(
        condition=condition,
        text=text,
        template_version=PROMPT_TEMPLATE_VERSION,
        templates_sha256=templates_sha256(),
        prompt_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
    )


def item_sha256(item: Mapping[str, object]) -> str:
    """Hash of the model-visible content only.

    Editing grading metadata (notes, verified_by) must NOT invalidate a
    cached run; editing the artifact or the reported number MUST.
    """
    joined = str(item.get("artifact", "")) + "\x00" + str(item.get("reported_result", ""))
    return hashlib.sha256(joined.encode("utf-8")).hexdigest()


def cache_key(item_id: str, condition: str, model_key: str, sample_index: int) -> str:
    return f"{model_key}/{item_id}__{condition}__s{sample_index}"
