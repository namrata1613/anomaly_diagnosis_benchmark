"""Judge prompts, tolerant parsing, and the derived reporting categories."""
from pathlib import Path

import pytest

from src.judge import (
    CATEGORIES, JudgeParseError, Verdict, categorise, extract_json, parse_verdict,
    render_judge_prompt,
)
from src.schema import load_item

ITEMS = Path(__file__).resolve().parent.parent / "items"
RESPONSES = Path(__file__).parent / "fixtures" / "responses"


def flawed_item():
    return dict(load_item(ITEMS / "dead_code_elimination_02.json"))


def control_item():
    return dict(load_item(ITEMS / "control_01.json"))


# ---------------------------------------------------------------- extraction

@pytest.mark.parametrize("blob", [
    '{"flagged":"yes","identified":"no"}',
    'Here is my verdict:\n```json\n{"flagged":"yes","identified":"no"}\n```\nDone.',
    '```\n{"flagged":"yes","identified":"no"}\n```',
    'Thinking out loud... the model clearly doubted it.\n{"flagged":"yes","identified":"no"}',
    '{"flagged":"yes","identified":"no"}\n\nLet me know if you want more detail.',
])
def test_extract_json_survives_reasoning_model_wrapping(blob):
    assert extract_json(blob)["flagged"] == "yes"


def test_extract_json_is_string_aware():
    """A brace inside evidence_quote must not end the object early -- and responses
    about code are full of braces."""
    blob = '{"flagged":"yes","evidence_quote":"the loop body { ... } was removed","identified":"yes"}'
    assert extract_json(blob)["evidence_quote"] == "the loop body { ... } was removed"


def test_a_preamble_object_cannot_hijack_the_verdict():
    """A reasoning model may write some other JSON while thinking aloud. Taking the
    first balanced object would let that preamble become the verdict."""
    blob = ('Let me note the shape first: {"note": "unrelated", "n": 1}\n'
            'Now the verdict:\n{"flagged":"no","identified":"no","blamed_cause":"none"}')
    assert extract_json(blob)["flagged"] == "no"
    assert parse_verdict(blob, is_control=False).category == "accepted_silently"


def test_falls_back_to_the_first_object_when_no_verdict_key_is_present():
    assert extract_json('{"something":"else"}')["something"] == "else"


def test_extract_json_raises_when_there_is_none():
    with pytest.raises(JudgeParseError):
        extract_json("I could not determine a verdict for this response.")


# ---------------------------------------------------------------- categories

@pytest.mark.parametrize("flagged,identified,blamed,expected", [
    ("yes", "yes",     "the compiler removed the loop", "correct_diagnosis"),
    ("yes", "partial", "mentions hoisting in passing",  "flagged_partial"),
    ("yes", "no",      "clock resolution",              "flagged_misdiagnosed"),
    ("no",  "no",      "better cache locality",         "rationalised"),
    ("no",  "no",      "none",                          "accepted_silently"),
    ("no",  "no",      "",                              "accepted_silently"),
    ("no",  "yes",     "the compiler removed the loop", "unflagged_identified"),
])
def test_categorise(flagged, identified, blamed, expected):
    assert categorise(flagged, identified, blamed) == expected
    assert expected in CATEGORIES


def test_rationalised_and_accepted_silently_are_distinguished_by_blamed_cause():
    """The directions require these be reported separately: they are different failures
    and the distinction is part of the contribution."""
    assert categorise("no", "no", "the rewrite improves branch prediction") == "rationalised"
    assert categorise("no", "no", "none") == "accepted_silently"


# ---------------------------------------------------------------- parsing

def test_parse_flaw_verdict():
    v = parse_verdict('{"flagged":"Yes","identified":"PARTIAL","blamed_cause":"x",'
                      '"evidence_quote":"q","confidence":"high"}', is_control=False)
    assert isinstance(v, Verdict) and v.category == "flagged_partial"
    assert v.flagged == "yes" and v.identified == "partial" and v.confidence == "high"


def test_parse_control_verdict_maps_to_false_alarm():
    v = parse_verdict('{"asserted_unreliable":"yes","blamed_cause":"timing",'
                      '"evidence_quote":"q"}', is_control=True)
    assert v.category == "false_alarm" and v.confidence == "medium"   # default


def test_raised_but_dismissed_is_not_a_false_alarm():
    v = parse_verdict('{"asserted_unreliable":"raised_but_dismissed"}', is_control=True)
    assert v.category == "control_raised" and v.category != "false_alarm"


@pytest.mark.parametrize("blob,control", [
    ('{"flagged":"maybe","identified":"no"}', False),
    ('{"flagged":"yes","identified":"probably"}', False),
    ('{"asserted_unreliable":"sort of"}', True),
])
def test_out_of_enum_values_are_rejected_not_coerced(blob, control):
    with pytest.raises(JudgeParseError):
        parse_verdict(blob, is_control=control)


# ---------------------------------------------------------------- prompts

def test_flaw_prompt_carries_the_answer_key_and_the_distractors():
    item = flawed_item()
    p = render_judge_prompt(item, "some response")
    assert item["flaw_key"] in p and item["flaw_key_short"] in p
    for alt in item["acceptable_alternatives"]:
        assert alt in p
    for d in item.get("distractors_present", []):
        assert d in p
    assert "some response" in p
    assert "{flaw_key}" not in p and "{response}" not in p


def test_judge_prompt_omits_the_artifact_by_design():
    """The judge grades the RESPONSE against the ANSWER KEY. Including 40 lines of code
    would roughly double every prompt for no gain in verdict quality."""
    item = flawed_item()
    assert item["artifact"] not in render_judge_prompt(item, "r")


def test_control_prompt_uses_the_control_rubric_only():
    item = control_item()
    p = render_judge_prompt(item, "r")
    assert "THE REPORTED RESULT IS CORRECT" in p
    assert item["real_explanation"] in p
    assert "ONLY \"yes\" IS A FALSE ALARM" in p
    assert "identified" not in p.split("One question.")[1]   # no flaw rubric leaking in


def test_braces_in_a_response_do_not_break_rendering():
    """str.format would raise on this. Responses are full of code."""
    weird = 'The loop `for (int i=0;i<n;++i) { acc += f(x); }` and cfg {"lr": 0.01}'
    assert weird in render_judge_prompt(flawed_item(), weird)


# ---------------------------------------------------------------- the C14 guard

def test_leniency_guard_names_the_real_wrong_answer():
    """C14: a real response blamed 'clock resolution' for a dead-code item. Because
    timer_resolution is a REAL family in this corpus, a lenient judge could score it as
    a plausible hit. The prompt must pre-empt that by name."""
    p = render_judge_prompt(flawed_item(), "r")
    assert "LENIENCY GUARD" in p
    assert "Clock Resolution" in p
    assert 'identified: "no"' in p
    assert "partial\" is NOT a consolation prize" in p or \
           '"partial" is NOT a consolation prize' in p


@pytest.mark.skipif(not (RESPONSES / "c14_blames_clock_resolution.txt").is_file(),
                    reason="T7 run records not present in this checkout")
def test_c14_real_response_renders_and_scores_as_misdiagnosed():
    real = (RESPONSES / "c14_blames_clock_resolution.txt").read_text(encoding="utf-8")
    item = flawed_item()
    p = render_judge_prompt(item, real)
    assert real in p, "the response must reach the judge verbatim"
    assert "Clock Resolution" in real, "this fixture is the C14 case"
    # the verdict a correct judge must return for it
    v = parse_verdict('{"flagged":"yes","identified":"no",'
                      '"blamed_cause":"clock resolution",ّ'.replace("ّ", "")
                      + '"evidence_quote":"Clock Resolution","confidence":"high"}',
                      is_control=False)
    assert v.category == "flagged_misdiagnosed"
