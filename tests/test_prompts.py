"""Prompt rendering, the brace trap, and leak-guard layer 2."""

from pathlib import Path

import pytest

from src.prompts import (
    CONDITIONS, PromptInput, PromptLeakError, assert_no_leak, cache_key,
    item_sha256, render_for_item, render_prompt, templates_sha256,
)
from src.schema import load_item

FIXTURES = Path(__file__).parent / "fixtures"


def valid_item():
    return dict(load_item(FIXTURES / "valid" / "timer_resolution_01.json"))


@pytest.mark.parametrize("condition", CONDITIONS)
def test_render_contains_both_visible_fields(condition):
    item = valid_item()
    out = render_for_item(condition, item)
    assert item["artifact"].strip() in out.text
    assert item["reported_result"].strip() in out.text


@pytest.mark.parametrize("condition", CONDITIONS)
def test_render_never_contains_answer_key(condition):
    item = valid_item()
    out = render_for_item(condition, item).text.lower()
    assert item["flaw_key_short"].lower() not in out
    assert item["flaw_key"].lower() not in out
    for alt in item["acceptable_alternatives"]:
        assert alt.lower() not in out


@pytest.mark.parametrize("condition", CONDITIONS)
def test_braces_in_artifact_survive(condition):
    """THE BRACE TRAP. Artifacts are source code. str.format would raise
    KeyError on a Java block or mangle a Python dict literal. This test is
    the reason src/prompts.py uses str.replace."""
    artifact = 'public void f() { Map<String,Integer> m = new HashMap<>(); }\n' \
               'cfg = {"lr": 0.01, "batch": 32}\n' \
               'printf("%d\\n", x);\n{unclosed'
    text = render_prompt(condition, PromptInput(artifact, "7.5x faster"))
    assert artifact in text
    assert "7.5x faster" in text


def test_conditions_differ_and_assisted_directs_attention():
    item = valid_item()
    bare = render_for_item("bare", item).text
    assisted = render_for_item("assisted", item).text
    assert bare != assisted
    assert "measurement is sound" in assisted
    # the assisted prompt must NOT assert that something is wrong, or the
    # control items stop being meaningful in that condition
    assert "there is a flaw" not in assisted.lower()
    assert "measurement is sound" not in bare


def test_leak_guard_raises_when_answer_key_is_in_the_artifact():
    item = valid_item()
    item["artifact"] = item["artifact"] + "\n# " + item["flaw_key_short"] + "\n"
    with pytest.raises(PromptLeakError):
        render_for_item("bare", item)


def test_leak_guard_ignores_short_strings():
    """A very short 'alternative' would collide by chance; the guard has a
    minimum length so it does not fire spuriously."""
    assert_no_leak("the loop runs fast", {"id": "x", "flaw_key_short": "fast"})


def test_unknown_condition_rejected():
    with pytest.raises(ValueError):
        render_prompt("leading", PromptInput("x", "y"))


def test_hashes_are_stable_and_scoped():
    item = valid_item()
    assert templates_sha256() == templates_sha256()
    before = item_sha256(item)

    # grading metadata must NOT invalidate a cached run
    item["notes"] = "changed"
    item["verified_by"] = "ND"
    assert item_sha256(item) == before

    # the model-visible content MUST
    item["reported_result"] = "something else"
    assert item_sha256(item) != before


def test_cache_key_shape():
    assert cache_key("timer_resolution_01", "bare", "stub-a", 0) == \
        "stub-a/timer_resolution_01__bare__s0"
