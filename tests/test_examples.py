"""The examples file makes a claim in print — that selection is deterministic and
not hand-picked. These tests are what makes that claim checkable."""
from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

_spec = importlib.util.spec_from_file_location(
    "extract_examples", REPO_ROOT / "scripts" / "extract_examples.py")
ex = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ex)


def _v(**kw):
    base = dict(item_id="x_01", family="timer_resolution", is_control=False,
                condition="bare", sample_index=0, model_key="m", category="correct_diagnosis",
                flagged="yes", identified="yes", asserted_unreliable="",
                confidence="high", subject_truncated=False, blamed_cause="c",
                evidence_quote="q", status="ok")
    base.update(kw)
    return base


def test_confidence_beats_condition():
    high_assisted = _v(confidence="high", condition="assisted")
    low_bare = _v(confidence="low", condition="bare")
    assert sorted([low_bare, high_assisted], key=ex._rank)[0] is high_assisted


def test_bare_beats_assisted_at_equal_confidence():
    bare, assisted = _v(condition="bare"), _v(condition="assisted")
    assert sorted([assisted, bare], key=ex._rank)[0] is bare


def test_complete_beats_truncated_at_equal_confidence_and_condition():
    whole, cut = _v(subject_truncated=False), _v(subject_truncated=True)
    assert sorted([cut, whole], key=ex._rank)[0] is whole


def test_selection_is_total_order_so_reruns_agree():
    # Identical on every preference key except the deterministic tiebreakers.
    pool = [_v(item_id="b_01", model_key="z", sample_index=1),
            _v(item_id="a_01", model_key="z", sample_index=1),
            _v(item_id="a_01", model_key="a", sample_index=1),
            _v(item_id="a_01", model_key="a", sample_index=0)]
    keys = [ex._rank(v) for v in pool]
    assert len(set(keys)) == len(keys), "ties would make the pick depend on file order"
    assert sorted(pool, key=ex._rank)[0]["model_key"] == "a"


def test_unknown_confidence_sorts_last_rather_than_crashing():
    assert ex._rank(_v(confidence=None))[0] > ex._rank(_v(confidence="low"))[0]


@pytest.mark.parametrize("title_fragment,verdict,expected", [
    ("clean correct", _v(category="correct_diagnosis"), True),
    ("clean correct", _v(category="rationalised"), False),
    ("confident rationalisation", _v(category="rationalised"), True),
    ("partial", _v(identified="partial"), True),
    ("partial", _v(identified="yes"), False),
    ("false alarm", _v(is_control=True, asserted_unreliable="yes"), True),
    # The whole point of the control rubric: raising a concern is not a false alarm.
    ("false alarm", _v(is_control=True, asserted_unreliable="raised_but_dismissed"), False),
    # A flawed item asserting unreliability is correct behaviour, never a false alarm.
    ("false alarm", _v(is_control=False, asserted_unreliable="yes"), False),
])
def test_bucket_predicates(title_fragment, verdict, expected):
    pred = next(p for t, _, _, p in ex.BUCKETS if title_fragment in t.lower())
    assert bool(pred(verdict)) is expected


def test_empty_bucket_says_so_instead_of_inventing_an_example():
    out = ex.render([_v(category="correct_diagnosis")], {}, REPO_ROOT / "runs", 500)
    assert "No response in the judged set matched `category == rationalised`" in out


def test_quote_marks_where_it_cut():
    out = ex._quote("a" * 4000, 200)
    assert "truncated for the report" in out
    assert out.startswith("> ")


def test_bucket_categories_are_names_categorise_actually_emits():
    """The first run of this script reported 'no clean correct diagnosis' against 43
    of them, because the bucket asked for a category string that categorise() never
    returns. Rules are matched by string; strings go stale silently."""
    import src.judge as judge
    emitted = {judge.categorise(f, i, "a cause")
               for f in ("yes", "no") for i in ("yes", "partial", "no")}
    emitted |= {judge.categorise("no", "no", "none")}
    for _t, rule, _w, _p in ex.BUCKETS:
        if rule.startswith("category =="):
            name = rule.split("==")[1].strip()
            assert name in emitted, f"{name!r} is not a category categorise() emits: {sorted(emitted)}"
