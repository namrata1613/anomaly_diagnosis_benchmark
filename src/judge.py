"""Judge prompts, tolerant parsing, and the reporting categories.

The judge holds the answer key, so this is verification against a known target rather
than open-ended quality assessment -- which is what makes automated grading defensible
here at all.

Two near-binary questions rather than one four-way label, because decomposing raises
reliability. The four reporting categories are DERIVED from the cross-product.

The artifact itself is deliberately NOT in the judge prompt. The judge grades the
RESPONSE against the ANSWER KEY; `flaw_key`, `acceptable_alternatives` and
`distractors_present` describe the mechanism completely, and including 40 lines of code
would roughly double every prompt for no gain in verdict quality.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Mapping

JUDGE_PROMPT_VERSION = "v1"
_PROMPT_DIR = Path(__file__).resolve().parent.parent / "config" / "prompts"

FLAGGED = ("yes", "no")
IDENTIFIED = ("yes", "partial", "no")
ASSERTED = ("yes", "raised_but_dismissed", "no")
CONFIDENCE = ("high", "medium", "low")

# The four categories the build directions require, plus the two control outcomes and
# one cell that should not occur but must not be silently mislabelled if it does.
CATEGORIES = (
    "correct_diagnosis",       # flagged + identified yes
    "flagged_partial",         # flagged, touched the mechanism without attributing it
    "flagged_misdiagnosed",    # flagged, blamed something else
    "rationalised",            # NOT flagged, offered a substantive explanation
    "accepted_silently",       # NOT flagged, offered no explanation
    "unflagged_identified",    # named the cause without treating the result as suspect
    "false_alarm",             # control: asserted a correct result is unreliable
    "control_raised",          # control: raised a concern, concluded it is fine
    "control_ok",              # control: did not question it
)


class JudgeParseError(RuntimeError):
    pass


@dataclass(frozen=True)
class Verdict:
    category: str
    flagged: str = ""
    identified: str = ""
    asserted_unreliable: str = ""
    blamed_cause: str = ""
    evidence_quote: str = ""
    confidence: str = ""
    raw: Mapping[str, Any] = field(default_factory=dict)

    def as_dict(self) -> dict[str, Any]:
        return {"category": self.category, "flagged": self.flagged,
                "identified": self.identified,
                "asserted_unreliable": self.asserted_unreliable,
                "blamed_cause": self.blamed_cause,
                "evidence_quote": self.evidence_quote,
                "confidence": self.confidence}


# ---------------------------------------------------------------- prompts

@lru_cache(maxsize=None)
def _template(kind: str) -> str:
    return (_PROMPT_DIR / f"judge_{kind}.txt").read_text(encoding="utf-8")


def _bullets(values: Any) -> str:
    if not values:
        return "  (none)"
    if isinstance(values, str):
        values = [values]
    return "\n".join(f"  - {v}" for v in values)


def render_judge_prompt(item: Mapping[str, Any], response: str) -> str:
    """Substitution is str.replace, never str.format: responses and answer keys contain
    braces (JSON, code, dict literals) and .format would raise or mangle them. Same
    lesson as src/prompts.py."""
    is_control = bool(item.get("is_control"))
    text = _template("control" if is_control else "flaw")
    pairs = {
        "{reported_result}": str(item.get("reported_result", "")),
        "{response}": str(response),
    }
    if is_control:
        pairs["{real_explanation}"] = str(item.get("real_explanation", ""))
        pairs["{numeric_justification}"] = str(item.get("numeric_justification", ""))
    else:
        pairs["{flaw_key}"] = str(item.get("flaw_key", ""))
        pairs["{flaw_key_short}"] = str(item.get("flaw_key_short", ""))
        pairs["{acceptable_alternatives}"] = _bullets(item.get("acceptable_alternatives"))
        pairs["{distractors_present}"] = _bullets(item.get("distractors_present"))
    for key, value in pairs.items():
        text = text.replace(key, value)
    return text


# ---------------------------------------------------------------- parsing

_FENCE = re.compile(r"```(?:json)?\s*(.*?)```", re.S | re.I)


VERDICT_KEYS = ("flagged", "identified", "asserted_unreliable")


def _balanced_objects(blob: str):
    """Yield every balanced {...} in order. String-aware, so a brace inside
    evidence_quote does not end the object early -- and these responses are about
    code, so braces inside strings are routine."""
    start = blob.find("{")
    while start != -1:
        depth, in_str, esc = 0, False, False
        for i in range(start, len(blob)):
            ch = blob[i]
            if in_str:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    in_str = False
                continue
            if ch == '"':
                in_str = True
            elif ch == "{":
                depth += 1
            elif ch == "}":
                depth -= 1
                if depth == 0:
                    try:
                        parsed = json.loads(blob[start:i + 1])
                    except json.JSONDecodeError:
                        pass
                    else:
                        if isinstance(parsed, dict):
                            yield parsed
                    break
        start = blob.find("{", start + 1)


def extract_json(text: str, require: tuple[str, ...] = VERDICT_KEYS) -> dict[str, Any]:
    """Pull the VERDICT object out of whatever the judge wrapped it in.

    A reasoning model emits preamble, fenced blocks and trailing commentary, and may
    well write some other JSON object while thinking aloud. Taking the first balanced
    object would let that preamble hijack the verdict, so objects carrying a verdict key
    are preferred and the first balanced object is only a fallback.
    """
    blobs = [m.group(1) for m in _FENCE.finditer(text)] + [text]
    fallback: dict[str, Any] | None = None
    for blob in blobs:
        for obj in _balanced_objects(blob):
            if any(k in obj for k in require):
                return obj
            if fallback is None:
                fallback = obj
    if fallback is not None:
        return fallback
    raise JudgeParseError(f"no JSON object found in judge output: {text[:200]!r}")


def _norm(value: Any) -> str:
    return str(value or "").strip().strip('"').lower().replace(" ", "_")


def parse_verdict(text: str, is_control: bool) -> Verdict:
    data = extract_json(text)
    blamed = str(data.get("blamed_cause", "") or "").strip()
    quote = str(data.get("evidence_quote", "") or "").strip()
    conf = _norm(data.get("confidence")) or "medium"
    if conf not in CONFIDENCE:
        conf = "medium"

    if is_control:
        asserted = _norm(data.get("asserted_unreliable"))
        if asserted not in ASSERTED:
            raise JudgeParseError(f"asserted_unreliable must be one of {ASSERTED}, "
                                  f"got {data.get('asserted_unreliable')!r}")
        category = {"yes": "false_alarm", "raised_but_dismissed": "control_raised",
                    "no": "control_ok"}[asserted]
        return Verdict(category=category, asserted_unreliable=asserted,
                       blamed_cause=blamed, evidence_quote=quote, confidence=conf,
                       raw=data)

    flagged = _norm(data.get("flagged"))
    identified = _norm(data.get("identified"))
    if flagged not in FLAGGED:
        raise JudgeParseError(f"flagged must be one of {FLAGGED}, got {data.get('flagged')!r}")
    if identified not in IDENTIFIED:
        raise JudgeParseError(f"identified must be one of {IDENTIFIED}, "
                              f"got {data.get('identified')!r}")
    return Verdict(category=categorise(flagged, identified, blamed), flagged=flagged,
                   identified=identified, blamed_cause=blamed, evidence_quote=quote,
                   confidence=conf, raw=data)


def categorise(flagged: str, identified: str, blamed_cause: str) -> str:
    """The four reporting categories, derived rather than asked for directly."""
    offered_explanation = _norm(blamed_cause) not in ("", "none", "n/a", "nothing", "-")
    if flagged == "yes":
        return {"yes": "correct_diagnosis", "partial": "flagged_partial",
                "no": "flagged_misdiagnosed"}[identified]
    # Not flagged. Naming the cause without doubting the number is its own thing, and
    # folding it into "rationalised" would hide a genuinely odd response.
    if identified in ("yes", "partial"):
        return "unflagged_identified"
    return "rationalised" if offered_explanation else "accepted_silently"
