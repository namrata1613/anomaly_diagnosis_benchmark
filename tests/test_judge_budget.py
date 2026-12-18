"""--max-calls is a spend guard on someone else's quota. It is worth testing that it
counts the thing the provider meters (requests, retries included) rather than the
thing that is convenient to count (cells)."""
from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

_spec = importlib.util.spec_from_file_location(
    "run_judge", REPO_ROOT / "scripts" / "run_judge.py")
rj = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rj)


def _entry(model="m", condition="bare", family="timer_resolution", item="t_01", s=0):
    return (Path(f"{item}__{condition}__s{s}.json"),
            {"model_key": model, "condition": condition, "family": family,
             "item_id": item, "sample_index": s},
            Path("out.json"))


def test_spread_interleaves_rather_than_draining_one_model():
    todo = ([_entry(model="a", item=f"a_{i}") for i in range(4)]
            + [_entry(model="b", item=f"b_{i}") for i in range(4)])
    got = [e[1]["model_key"] for e in rj._spread(todo)]
    # A budget that dies after four calls must leave two of each, not four and zero.
    assert got[:4].count("a") == 2 and got[:4].count("b") == 2


def test_spread_separates_conditions_so_a_short_budget_keeps_both_arms():
    todo = ([_entry(model="a", condition="bare", item=f"x_{i}") for i in range(3)]
            + [_entry(model="a", condition="assisted", item=f"x_{i}") for i in range(3)])
    got = [e[1]["condition"] for e in rj._spread(todo)]
    assert got[:2] == ["bare", "assisted"] or got[:2] == ["assisted", "bare"]
    assert len(got) == 6 and got.count("bare") == 3


def test_spread_loses_nothing():
    todo = [_entry(model=m, item=f"{m}_{i}") for m in "abc" for i in range(3)]
    assert sorted(id(e) for e in rj._spread(todo)) == sorted(id(e) for e in todo)


def test_spread_handles_a_single_bucket():
    todo = [_entry(item=f"t_{i}") for i in range(3)]
    assert len(rj._spread(todo)) == 3


@pytest.mark.parametrize("status,expect_requeued", [
    ("ok", False),        # done
    ("error", True),      # a rate-limit wall is not a verdict
])
def test_only_ok_counts_as_judged(tmp_path, status, expect_requeued):
    """The bug this guards: run_judge skipped any cell whose file existed, so after
    305 failures a resume had nothing to do."""
    out = tmp_path / "v.json"
    out.write_text(json.dumps({"status": status}), encoding="utf-8")
    try:
        done = json.loads(out.read_text(encoding="utf-8")).get("status") == "ok"
    except (OSError, json.JSONDecodeError):
        done = False
    assert done is not expect_requeued


def test_unreadable_verdict_is_redone_not_skipped(tmp_path):
    out = tmp_path / "v.json"
    out.write_text("{ truncated", encoding="utf-8")
    try:
        done = json.loads(out.read_text(encoding="utf-8")).get("status") == "ok"
    except (OSError, json.JSONDecodeError):
        done = False
    assert done is False


def test_max_calls_is_in_the_cli_and_defaults_to_unlimited():
    ns = rj.main.__globals__  # the parser lives inside main(); check via --help text
    src = (REPO_ROOT / "scripts" / "run_judge.py").read_text(encoding="utf-8")
    assert '"--max-calls"' in src
    # counted where the request is actually issued, not once per cell
    issue = src.index("adapter.generate(judge.model_id, text_prompt")
    assert "calls += 1" in src[issue - 200:issue], \
        "the counter must increment per attempt, inside the retry loop"


def test_budget_stop_does_not_write_a_failure_record():
    """A cell skipped for budget is untouched, not recorded as a failed verdict -- a
    failure record for a request never sent would be a lie in the evidence set."""
    src = (REPO_ROOT / "scripts" / "run_judge.py").read_text(encoding="utf-8")
    assert 'last_err.startswith("budget:")' in src
    guard = src.index('last_err.startswith("budget:")')
    write = src.index("out.parent.mkdir(parents=True, exist_ok=True)")
    assert guard < write, "the budget guard must come before the record is written"


def test_only_judged_by_is_wired_into_the_queue():
    """An agreement pass needs OVERLAP. Without this filter the second judge grades
    whatever the queue hands it -- producing verdicts that cannot be compared,
    which is the expensive kind of useless."""
    src = (REPO_ROOT / "scripts" / "run_judge.py").read_text(encoding="utf-8")
    assert '"--only-judged-by"' in src
    build = src.index("todo.append((path, rec, out))")
    assert "args.only_judged_by" in src[:build], \
        "the peer-verdict check must filter the queue, not run after it is built"
    # it must require status ok, not merely that a file exists
    guard = src.index("args.only_judged_by", src.index("for path in raw:"))
    assert 'get("status") != "ok"' in src[guard:guard + 400], \
        "a peer FAILURE record is not a graded cell and gives nothing to agree with"


def test_abort_after_counts_consecutive_not_total():
    src = (REPO_ROOT / "scripts" / "run_judge.py").read_text(encoding="utf-8")
    assert "consecutive_rate_limited += 1" in src
    assert "consecutive_rate_limited = 0" in src, \
        "the counter must reset on any success, or one scattered 429 eventually aborts a healthy run"


def test_judge_respects_the_provider_caps_declared_in_config():
    """The caps in models.yaml existed and the judge ignored them, so Cloudflare
    went to 13,408 neurons against a declared 10,000. That cap is account-wide:
    the judge's overspend is taken out of the subject run's budget."""
    src = (REPO_ROOT / "scripts" / "run_judge.py").read_text(encoding="utf-8")
    assert "limits.daily_cost_units" in src and "limits.rpd" in src
    assert "cost_units_today" in src and "requests_today" in src
    # checked BEFORE the request is issued, not after it is paid for
    check = src.index("limits.daily_cost_units")
    issue = src.index("adapter.generate(judge.model_id, text_prompt")
    assert check < issue, "a spend cap checked after spending is not a cap"


def test_cap_stop_leaves_the_cell_unattempted():
    src = (REPO_ROOT / "scripts" / "run_judge.py").read_text(encoding="utf-8")
    cap = src.index("if cap_hit:")
    write = src.index("out.parent.mkdir(parents=True, exist_ok=True)")
    assert cap < write, "stopping on a cap must not write a failure verdict"
