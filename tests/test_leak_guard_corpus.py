"""LAYER 3 of the leak guard.

Runs layer 2 across every item actually in items/. Trivially green while the
corpus is empty; becomes the real build gate once T2 and T5 land items. Keep
it in CI and never xfail it."""

from pathlib import Path

import pytest

from src.prompts import CONDITIONS, render_for_item
from src.schema import load_corpus

REPO_ROOT = Path(__file__).resolve().parent.parent
ITEMS, _ = load_corpus(REPO_ROOT / "items")


@pytest.mark.parametrize("path,item", ITEMS, ids=[p.stem for p, _ in ITEMS] or None)
@pytest.mark.skipif(not ITEMS, reason="no items authored yet (pre-T2)")
def test_no_item_leaks_its_answer_key(path, item):
    for condition in CONDITIONS:
        render_for_item(condition, item)
