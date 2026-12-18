"""The attributable/salient split for speedup metrics.

On a ratio metric that IS a speedup, the old flawed/fixed test collapsed to a floor on
the anomaly's size, because a sound item has fixed ~= 1.0 by construction. It therefore
accepted items whose de-flawed run was still wildly anomalous, and rejected honest items
whose only fault was being unsurprising.
"""
import importlib.util
from pathlib import Path

import pytest

_spec = importlib.util.spec_from_file_location(
    "verify_item", Path(__file__).resolve().parent.parent / "scripts" / "verify_item.py")
vi = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(vi)


def material(flawed, fixed, kind="ratio", band=1.5, unit="x"):
    return vi._materially_changed(flawed, fixed, kind, band, unit)[0]


@pytest.mark.parametrize("flawed,fixed", [
    (10.39, 1.01), (8.36, 1.00), (5.42, 1.01), (4.87, 1.01), (12.35, 1.01), (10.54, 0.98),
])
def test_real_warmup_items_pass(flawed, fixed):
    assert material(flawed, fixed) is True


@pytest.mark.parametrize("flawed,fixed", [(1000.0, 300.0), (500.0, 160.0), (12.0, 3.9)])
def test_rejects_items_whose_deflawed_run_is_still_anomalous(flawed, fixed):
    """The old test passed all three: flawed/fixed >= 3. But a de-flawed run at 3.9x is
    an unexplained anomaly, which is exactly what the check exists to prevent."""
    assert flawed / fixed >= vi.MATERIAL_RATIO      # the old test would have passed it
    assert material(flawed, fixed) is False         # the new one does not


def test_rejects_an_attributable_but_unsurprising_item():
    """warmup_caching_04 before rework: honest and stable, but a 1.67x speedup is not
    something a competent reader would question."""
    ok, why = vi._materially_changed(1.67, 1.00, "ratio", 1.5, "x")
    assert ok is False
    assert "attributable=True" in why and "too small to be worth questioning" in why


def test_failure_note_names_which_half_broke():
    _, why = vi._materially_changed(12.0, 3.9, "ratio", 1.5, "x")
    assert "does NOT remove the anomaly" in why


def test_scaling_exponent_is_not_treated_as_a_speedup():
    """control_01's unit is 'x per doubling' -- a scaling exponent whose baseline is
    4.0, not parity. Substring matching on 'x' would corrupt it."""
    assert vi._is_speedup_metric("x") is True
    assert vi._is_speedup_metric("x per doubling") is False
    assert vi._is_speedup_metric("ms") is False


def test_non_speedup_metrics_keep_the_separation_test():
    assert material(0.0, 2.947, kind="absolute", band=0.001, unit="ms") is True
    assert material(0.991, 0.854, kind="absolute", band=0.02, unit="accuracy") is True
    assert material(10.0, 9.9, kind="absolute", band=1.0, unit="ms") is False
