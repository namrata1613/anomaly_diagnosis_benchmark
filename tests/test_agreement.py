"""Agreement statistics are easy to compute and easy to compute wrongly, and a wrong
kappa in a report is worse than no kappa. These pin the cases that mislead."""
from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

_spec = importlib.util.spec_from_file_location(
    "agreement", REPO_ROOT / "scripts" / "agreement.py")
ag = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(ag)


def test_perfect_agreement_is_kappa_one():
    k, obs, _ = ag.kappa([("yes", "yes"), ("no", "no"), ("yes", "yes"), ("no", "no")])
    assert obs == 1.0 and k == 1.0


def test_total_disagreement_is_negative():
    k, obs, _ = ag.kappa([("yes", "no"), ("no", "yes"), ("yes", "no"), ("no", "yes")])
    assert obs == 0.0 and k < 0


def test_unanimous_single_category_is_undefined_not_perfect():
    """The trap: both judges say 'yes' to everything. Raw agreement is 100%, and
    kappa is undefined because chance agreement is also 100%. Reporting 1.00 here
    would claim the judges confirmed each other when neither discriminated at all."""
    k, obs, exp = ag.kappa([("yes", "yes")] * 40)
    assert obs == 1.0 and exp == 1.0
    assert math.isnan(k)
    assert "undefined" in ag.interpret(k)


def test_high_raw_agreement_can_still_be_poor_kappa():
    """95% raw agreement sounds conclusive; when one label is 95% of the data it is
    almost entirely chance. This is the number most likely to be quoted carelessly."""
    pairs = [("no", "no")] * 95 + [("yes", "no")] * 3 + [("no", "yes")] * 2
    k, obs, _ = ag.kappa(pairs)
    assert obs >= 0.94
    assert k < 0.2, f"kappa {k} should expose that agreement is near-chance"


def test_empty_input_does_not_divide_by_zero():
    k, obs, exp = ag.kappa([])
    assert all(math.isnan(x) for x in (k, obs, exp))


def test_kappa_is_symmetric():
    pairs = [("yes", "no"), ("no", "no"), ("partial", "yes"), ("yes", "yes")] * 5
    a, _, _ = ag.kappa(pairs)
    b, _, _ = ag.kappa([(y, x) for x, y in pairs])
    assert abs(a - b) < 1e-12


def test_interpretation_bands_are_ordered():
    assert ag.interpret(0.1) == "slight"
    assert ag.interpret(0.5) == "moderate"
    assert ag.interpret(0.9) == "almost perfect"


def test_confusion_table_counts_every_pair():
    pairs = [("yes", "yes"), ("yes", "no"), ("no", "no")]
    rows = ag.confusion(pairs, ["yes", "no"])
    nums = [int(c) for r in rows[2:] for c in r.split("|")[2:-1]]
    assert sum(nums) == len(pairs)


def test_output_never_calls_itself_validation():
    """The whole risk of this script is someone quoting it as validation. The header
    must say what it is not, every time."""
    assert "not validation" in ag.DISCLAIMER
    assert "has not been performed" in ag.DISCLAIMER
    assert "validation/README.md" in ag.DISCLAIMER
