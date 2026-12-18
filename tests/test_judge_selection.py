"""One judge per analysis.

The directory holds a subtree per judge. Reading all of them pools two graders:
every response the second judge also saw is counted twice, n is silently inflated,
and because the judges disagree systematically rather than randomly the distortion
has a direction. This was invisible until a second judge existed, and then it
quietly changed every published rate -- qwen3-27b's net discrimination read -60
pooled and -75 clean.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.analyse import MultipleJudges, load_verdicts  # noqa: E402


def _verdict(tmp: Path, judge: str, model: str, item: str, cond: str, s: int,
             status: str = "ok"):
    d = tmp / "judged" / judge / model
    d.mkdir(parents=True, exist_ok=True)
    rec = {"judge_key": judge, "model_key": model, "item_id": item,
           "condition": cond, "sample_index": s, "family": "timer_resolution",
           "is_control": False, "status": status, "flagged": "yes",
           "identified": "yes", "category": "correct_diagnosis"}
    (d / f"{item}__{cond}__s{s}.json").write_text(json.dumps(rec), encoding="utf-8")


def test_single_judge_needs_no_choice(tmp_path):
    _verdict(tmp_path, "judge-a", "m1", "t_01", "bare", 0)
    _verdict(tmp_path, "judge-a", "m1", "t_02", "bare", 0)
    assert len(load_verdicts(tmp_path)) == 2


def test_two_judges_without_a_choice_is_an_error_not_a_pool(tmp_path):
    _verdict(tmp_path, "judge-a", "m1", "t_01", "bare", 0)
    _verdict(tmp_path, "judge-b", "m1", "t_01", "bare", 0)
    with pytest.raises(MultipleJudges) as exc:
        load_verdicts(tmp_path)
    # the message must name the candidates, or the caller cannot act on it
    assert "judge-a" in str(exc.value) and "judge-b" in str(exc.value)


def test_choosing_a_judge_returns_only_that_judge(tmp_path):
    _verdict(tmp_path, "judge-a", "m1", "t_01", "bare", 0)
    _verdict(tmp_path, "judge-a", "m1", "t_02", "bare", 0)
    _verdict(tmp_path, "judge-b", "m1", "t_01", "bare", 0)
    got = load_verdicts(tmp_path, judge="judge-a")
    assert len(got) == 2 and {g["judge_key"] for g in got} == {"judge-a"}
    assert len(load_verdicts(tmp_path, judge="judge-b")) == 1


def test_double_graded_response_is_never_counted_twice(tmp_path):
    """The concrete harm: the same response, graded by both, must contribute one
    observation to a rate, not two."""
    for judge in ("judge-a", "judge-b"):
        _verdict(tmp_path, judge, "m1", "t_01", "bare", 0)
    rows = load_verdicts(tmp_path, judge="judge-a")
    keys = [(r["model_key"], r["item_id"], r["condition"], r["sample_index"])
            for r in rows]
    assert len(keys) == len(set(keys)) == 1


def test_judge_with_only_failures_is_not_offered_as_a_candidate(tmp_path):
    """gemma left a single parse-error record here. Offering it would send the
    caller to an empty population, and -- worse -- make a one-judge run look like
    a two-judge ambiguity."""
    _verdict(tmp_path, "judge-a", "m1", "t_01", "bare", 0)
    _verdict(tmp_path, "broken-judge", "m1", "t_01", "bare", 0, status="error")
    assert len(load_verdicts(tmp_path)) == 1          # no MultipleJudges raised
    assert {r["judge_key"] for r in load_verdicts(tmp_path)} == {"judge-a"}


def test_unknown_judge_names_what_is_available(tmp_path):
    _verdict(tmp_path, "judge-a", "m1", "t_01", "bare", 0)
    with pytest.raises(MultipleJudges) as exc:
        load_verdicts(tmp_path, judge="nope")
    assert "judge-a" in str(exc.value)


def test_no_verdicts_at_all_is_empty_not_an_error(tmp_path):
    (tmp_path / "judged").mkdir(parents=True)
    assert load_verdicts(tmp_path) == []


def test_failed_verdicts_are_excluded_from_a_chosen_judge(tmp_path):
    _verdict(tmp_path, "judge-a", "m1", "t_01", "bare", 0)
    _verdict(tmp_path, "judge-a", "m1", "t_02", "bare", 0, status="error")
    assert len(load_verdicts(tmp_path, judge="judge-a")) == 1
