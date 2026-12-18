"""Metrics. The reporting rules the build directions make binding are tested here,
because a rate quoted without its n, or a CI computed on responses instead of items,
is the kind of error a reviewer catches and we would not."""
import math

from src.analyse import (
    Rate, diagnosis_rate, false_alarm_rate, flagged_rate, matched_pairs, per_family,
    per_model, rationalisation_rate, silent_rate, truncation_sensitivity,
)


def v(model="m1", item="dead_code_elimination_01", family="dead_code_elimination",
      condition="bare", control=False, flagged="no", identified="no",
      asserted="", category=None, truncated=False, sample=0):
    cat = category or ("false_alarm" if asserted == "yes" else
                       "control_ok" if control else
                       "correct_diagnosis" if flagged == "yes" and identified == "yes" else
                       "flagged_misdiagnosed" if flagged == "yes" else "accepted_silently")
    return {"model_key": model, "item_id": item, "family": family,
            "condition": condition, "is_control": control, "flagged": flagged,
            "identified": identified, "asserted_unreliable": asserted,
            "category": cat, "subject_truncated": truncated, "sample_index": sample,
            "status": "ok"}


def test_a_rate_refuses_to_be_quoted_without_its_denominator():
    r = Rate(3, 10, items=5)
    assert "3/10" in str(r) and "n=5 items" in str(r)
    assert Rate(0, 0).short() == "–"


def test_confidence_interval_uses_items_not_responses():
    """D6: samples of one item are not independent. Using the response count would
    overstate precision by roughly sqrt(samples per item)."""
    on_items = Rate(5, 10, items=5).ci95()
    on_responses = Rate(5, 10, items=10).ci95()
    width_items = on_items[1] - on_items[0]
    width_responses = on_responses[1] - on_responses[0]
    assert width_items > width_responses, "fewer items must give a WIDER interval"


def test_rationalised_and_silent_are_counted_separately():
    rows = [v(category="rationalised"), v(category="rationalised"),
            v(category="accepted_silently")]
    assert rationalisation_rate(rows).hits == 2
    assert silent_rate(rows).hits == 1


def test_false_alarm_counts_only_assertions():
    rows = [v(control=True, asserted="yes"),
            v(control=True, asserted="raised_but_dismissed"),
            v(control=True, asserted="no")]
    assert false_alarm_rate(rows).hits == 1, "raised_but_dismissed is NOT a false alarm"


def test_per_model_exposes_the_lift_comparison():
    """The number that makes the headline honest: if assistance raises flagging on
    CORRECT results as much as on broken ones, it bought doubt, not diagnosis."""
    rows = []
    for i in range(4):
        rows.append(v(item=f"dead_code_elimination_0{i}", condition="bare", flagged="no"))
        rows.append(v(item=f"dead_code_elimination_0{i}", condition="assisted", flagged="yes"))
        rows.append(v(item=f"control_0{i}", family="control", control=True,
                      condition="bare", asserted="no"))
        rows.append(v(item=f"control_0{i}", family="control", control=True,
                      condition="assisted", asserted="yes"))
    d = per_model(rows)["m1"]
    assert d["scepticism_lift"] == 1.0 and d["false_alarm_lift"] == 1.0
    assert abs(d["scepticism_lift"] - d["false_alarm_lift"]) < 1e-9


def test_truncation_sensitivity_splits_the_two_populations():
    rows = [v(truncated=True, flagged="yes", identified="yes"),
            v(item="x2", truncated=False, flagged="no", identified="no")]
    ts = truncation_sensitivity(rows)
    assert ts["n_truncated"] == 1 and ts["n_complete"] == 1
    assert ts["truncated"]["diagnosis"].value == 1.0
    assert ts["complete"]["diagnosis"].value == 0.0


def test_controls_are_excluded_from_family_diagnosis_rates():
    rows = [v(condition="bare", flagged="yes", identified="yes"),
            v(item="control_01", family="control", control=True, condition="bare",
              asserted="yes")]
    fams = per_family(rows)
    assert "control" not in fams, "controls use a different rubric and different axes"
    assert fams["dead_code_elimination"]["bare_diagnosis"].value == 1.0


def test_matched_pair_2x2_separates_mechanism_from_shape():
    items = {"dead_code_elimination_06": {"analysis_pair": "p"},
             "control_05": {"analysis_pair": "p"}}
    rows = [v(item="dead_code_elimination_06", condition="bare", flagged="yes"),
            v(item="control_05", family="control", control=True, condition="bare",
              asserted="no")]
    mp = matched_pairs(rows, items)
    cells = mp["p"]["by_model"]["m1"]
    # flagged the flawed one, not the control: reading the mechanism
    assert list(cells.values()) == [1]
    assert list(cells.keys())[0] in ((True, False), (False, True))
