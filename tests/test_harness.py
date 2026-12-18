"""Run loop: resume, cache invalidation, retry, quota, leak abort, ordering."""
import json
from pathlib import Path

import pytest

from src.config import load_config
from src.harness import Cell, Harness, is_done, plan_cells, record_path
from src.prompts import PromptLeakError, render_for_item
from src.ratelimit import UsageLedger
from src.providers.base import Usage
from src.schema import load_item

REPO = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).parent / "fixtures"

CFG = """
defaults:
  params: {temperature: 0.7, max_tokens: 64}
run:
  samples: 2
  conditions: [bare, assisted]
providers:
  stub: {rpm: 100000, rpd: %d}
models:
  - {key: m1, role: subject, provider: stub, adapter: stub, model_id: stub-1}
  - {key: m2, role: subject, provider: stub, adapter: stub, model_id: stub-2}
  - {key: jj, role: judge, provider: stub, adapter: stub, model_id: stub-judge}
"""


def mkconfig(tmp_path, rpd=100000):
    p = tmp_path / "models.yaml"
    p.write_text(CFG % rpd, encoding="utf-8")
    return load_config(p)


def mkitems(n=2):
    base = dict(load_item(FIXTURES / "valid" / "timer_resolution_01.json"))
    out = {}
    for i in range(n):
        d = dict(base, id=f"timer_resolution_{i:02d}",
                 reported_result=f"{base['reported_result']} variant {i}")
        out[d["id"]] = d
    return out


def harness(tmp_path, items, config, **kw):
    return Harness(config, items, tmp_path / "runs", log=lambda m: None,
                   sleep=lambda s: None, **kw)


def test_full_matrix_then_resume_makes_no_calls(tmp_path):
    items, cfg = mkitems(2), mkconfig(tmp_path)
    cells = plan_cells(items, cfg)
    assert len(cells) == 2 * 2 * 2 * 2          # items x models x conditions x samples

    s1 = harness(tmp_path, items, cfg).run(cells)
    assert (s1.completed, s1.cached, s1.failed) == (16, 0, 0)

    s2 = harness(tmp_path, items, cfg).run(cells)
    assert (s2.completed, s2.cached, s2.failed) == (0, 16, 0)


def test_changing_an_item_invalidates_only_its_cells(tmp_path):
    """D10: editing an artifact must discard that item's runs. Editing grading metadata
    must NOT -- a T6 verifier adding verified_by cannot be allowed to throw away a
    completed run."""
    items, cfg = mkitems(2), mkconfig(tmp_path)
    cells = plan_cells(items, cfg)
    harness(tmp_path, items, cfg).run(cells)

    items["timer_resolution_00"] = dict(items["timer_resolution_00"],
                                        verified_by="ND", notes="signed off")
    s = harness(tmp_path, items, cfg).run(cells)
    assert (s.cached, s.completed) == (16, 0), "metadata edit must not invalidate"

    items["timer_resolution_00"] = dict(items["timer_resolution_00"],
                                        reported_result="a different number entirely")
    s = harness(tmp_path, items, cfg).run(cells)
    assert s.completed == 8 and s.cached == 8, "only the edited item's cells re-run"


def test_is_done_rejects_failed_and_mismatched_records(tmp_path):
    cell = Cell("x", "bare", "m1", 0)
    p = record_path(tmp_path, cell)
    p.parent.mkdir(parents=True)
    assert is_done(p, "abc") is False                       # absent
    p.write_text(json.dumps({"status": "ok", "prompt_sha256": "abc"}))
    assert is_done(p, "abc") is True
    assert is_done(p, "different") is False                 # prompt changed
    p.write_text(json.dumps({"status": "failed", "prompt_sha256": "abc"}))
    assert is_done(p, "abc") is False                       # failures retry
    p.write_text("{ truncated")
    assert is_done(p, "abc") is False                       # corrupt cell re-runs


def test_a_failing_cell_retries_then_records_failed_without_killing_the_run(tmp_path):
    items, cfg = mkitems(1), mkconfig(tmp_path)
    cells = plan_cells(items, cfg)
    s = harness(tmp_path, items, cfg, stub_overrides={"fail_rate": 1.0}).run(cells)
    assert s.failed == len(cells) and s.completed == 0
    rec = json.loads(record_path(tmp_path / "runs", cells[0]).read_text())
    assert rec["status"] == "failed" and rec["attempts"] == 5   # MAX_ATTEMPTS
    # and the partial result is still usable: a later run picks the cell back up
    s2 = harness(tmp_path, items, cfg).run(cells)
    assert s2.completed == len(cells)


def test_daily_quota_skips_rather_than_fails(tmp_path):
    """A provider running dry must not be fatal -- the analysis still runs over whatever
    completed."""
    items, cfg = mkitems(2), mkconfig(tmp_path, rpd=4)
    led = UsageLedger(tmp_path / "runs" / "usage.json")
    for _ in range(4):
        led.record("stub", "m1", Usage(1, 1, 0, 2), ok=True)
    s = harness(tmp_path, items, cfg).run(plan_cells(items, cfg))
    assert s.quota_skipped == 16 and s.completed == 0 and s.failed == 0


def test_a_leak_aborts_before_any_call_is_made(tmp_path):
    items, cfg = mkitems(1), mkconfig(tmp_path)
    only = next(iter(items))
    items[only] = dict(items[only],
                       artifact=items[only]["artifact"] + "\n# " + items[only]["flaw_key_short"])
    h = harness(tmp_path, items, cfg)
    with pytest.raises(PromptLeakError):
        h.run(plan_cells(items, cfg))
    assert not (tmp_path / "runs" / "raw").exists(), "no cell may be written after a leak"


def test_plan_orders_items_outermost(tmp_path):
    """Stopping early must leave COMPLETE items across every model and condition, since
    the headline comparison is bare-vs-assisted within an item."""
    items, cfg = mkitems(3), mkconfig(tmp_path)
    cells = plan_cells(items, cfg)
    first_item = cells[0].item_id
    # the first 8 cells (2 models x 2 conditions x 2 samples) are all one item
    assert {c.item_id for c in cells[:8]} == {first_item}
    assert {c.model_key for c in cells[:8]} == {"m1", "m2"}
    assert {c.condition for c in cells[:8]} == {"bare", "assisted"}


def test_record_stores_the_exact_prompt_and_params(tmp_path):
    items, cfg = mkitems(1), mkconfig(tmp_path)
    cells = plan_cells(items, cfg)
    harness(tmp_path, items, cfg).run(cells)
    rec = json.loads(record_path(tmp_path / "runs", cells[0]).read_text())
    expected = render_for_item(cells[0].condition, items[cells[0].item_id])
    assert rec["prompt"] == expected.text
    assert rec["prompt_sha256"] == expected.prompt_sha256
    assert rec["params_sent"]["temperature"] == 0.7
    # the answer key must never appear in a stored prompt
    assert items[cells[0].item_id]["flaw_key_short"].lower() not in rec["prompt"].lower()


def test_judge_models_are_not_planned_as_subjects(tmp_path):
    items, cfg = mkitems(1), mkconfig(tmp_path)
    assert {c.model_key for c in plan_cells(items, cfg)} == {"m1", "m2"}


def test_truncated_responses_are_counted_separately_from_failures(tmp_path, monkeypatch):
    """finish_reason=length means the model was still talking. A diagnosis cut off
    mid-sentence grades as `identified: no` when the model was about to name the flaw,
    so it must be visible rather than silently folded into 'completed'."""
    import src.harness as H
    from src.providers.base import GenerationResult, Usage

    items, cfg = mkitems(1), mkconfig(tmp_path)

    class Truncating:
        def generate(self, model_id, prompt, params):
            return GenerationResult(text="The measurement looks unsound because the",
                                    usage=Usage(10, 10, 0, 20), finish_reason="length",
                                    params_sent=dict(params))

    monkeypatch.setattr(H, "build_adapter", lambda spec, **kw: Truncating())
    s = harness(tmp_path, items, cfg).run(plan_cells(items, cfg))
    assert s.completed == 8 and s.failed == 0
    assert s.truncated == 8, "a truncated answer is a validity problem, not a success"


def test_cloudflare_style_cost_cap_skips_like_a_request_cap(tmp_path):
    """Cloudflare caps on NEURONS, account-wide across every model including the judge.
    Counting only requests would run blind past it."""
    from src.ratelimit import UsageLedger
    p = tmp_path / "models.yaml"
    p.write_text("""
defaults: {params: {temperature: 0.7}}
run: {samples: 1, conditions: [bare]}
providers:
  stub: {rpm: 100000, rpd: 100000, daily_cost_units: 50}
models:
  - {key: m1, role: subject, provider: stub, adapter: stub, model_id: s1}
  - {key: jj, role: judge, provider: stub, adapter: stub, model_id: sj}
""", encoding="utf-8")
    cfg = load_config(p)
    assert cfg.limits("stub").daily_cost_units == 50
    items = mkitems(2)

    # just under the cap: calls still go out. The check is made BEFORE each call, so
    # the run can overshoot by at most one call's cost -- ~50 neurons on a 10,000
    # budget. That bound is deliberate; predicting a call's cost before making it
    # would be guesswork.
    led = UsageLedger(tmp_path / "runs" / "usage.json")
    led.record("stub", "m1", Usage(1, 1, 0, 2, cost_units=49.9), ok=True)
    assert harness(tmp_path, items, cfg).run(plan_cells(items, cfg)).completed == 2

    # at the cap: everything is skipped, not failed, so partial results stay usable
    import shutil
    shutil.rmtree(tmp_path / "runs" / "raw")
    led = UsageLedger(tmp_path / "runs" / "usage.json")
    led.record("stub", "m1", Usage(1, 1, 0, 2, cost_units=0.2), ok=True)
    assert led.cost_units_today("stub") >= 50
    s = harness(tmp_path, items, cfg).run(plan_cells(items, cfg))
    assert s.quota_skipped == 2 and s.completed == 0 and s.failed == 0


def test_cost_units_accumulate_in_the_ledger(tmp_path):
    from src.ratelimit import UsageLedger
    led = UsageLedger(tmp_path / "u.json")
    led.record("cloudflare", "m", Usage(10, 10, 0, 20, cost_units=25.28), ok=True)
    led.record("cloudflare", "m", Usage(10, 10, 0, 20, cost_units=2.30), ok=True)
    assert abs(led.cost_units_today("cloudflare") - 27.58) < 1e-6
    assert led.cost_units_today("groq") == 0.0


def test_a_long_retry_after_defers_the_cell_instead_of_stalling_the_provider(tmp_path, monkeypatch):
    """A provider asking for 997s must not block every other cell behind it. The run is
    resumable, so deferring costs nothing."""
    import src.harness as H
    from src.providers.base import GenerationResult

    slept = []
    items, cfg = mkitems(1), mkconfig(tmp_path)

    class Saturated:
        def generate(self, model_id, prompt, params):
            return GenerationResult(text="", error="HTTP 429", retryable=True,
                                    retry_after=997.0, params_sent=dict(params))

    monkeypatch.setattr(H, "build_adapter", lambda spec, **kw: Saturated())
    h = Harness(cfg, items, tmp_path / "runs", log=lambda m: None,
                sleep=lambda s: slept.append(s))
    s = h.run(plan_cells(items, cfg))
    # the token bucket also sleeps (microseconds), so look only at long waits
    long_waits = [x for x in slept if x > 1.0]
    assert s.failed == 8 and not long_waits, f"must not sleep 997s, slept {long_waits}"
    rec = json.loads(record_path(tmp_path / "runs", plan_cells(items, cfg)[0]).read_text())
    assert "deferred" in rec["error"] and "997s" in rec["error"]
    assert rec["status"] == "failed", "a deferred cell is retried on the next run"


def test_a_short_retry_after_is_honoured_over_the_backoff_curve(tmp_path, monkeypatch):
    import src.harness as H
    from src.providers.base import GenerationResult

    slept = []
    items, cfg = mkitems(1), mkconfig(tmp_path)

    class Busy:
        def generate(self, model_id, prompt, params):
            return GenerationResult(text="", error="HTTP 429", retryable=True,
                                    retry_after=45.0, params_sent=dict(params))

    monkeypatch.setattr(H, "build_adapter", lambda spec, **kw: Busy())
    Harness(cfg, items, tmp_path / "runs", log=lambda m: None,
            sleep=lambda s: slept.append(s)).run(plan_cells(items, cfg)[:1])
    long_waits = [x for x in slept if x > 1.0]
    assert long_waits and all(x >= 45.0 for x in long_waits), \
        "the provider's stated wait must beat our backoff guess"
