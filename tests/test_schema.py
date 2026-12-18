"""Schema validator behaviour: the valid fixture passes, the malformed ones
fail with the SPECIFIC codes we expect. Asserting on codes rather than on a
count means a future refactor that silently stops checking something fails
here instead of passing."""

from pathlib import Path

import pytest

from src.schema import (
    extract_comments, extract_magnitudes, is_run_ready, load_item,
    validate_corpus, validate_item,
)

FIXTURES = Path(__file__).parent / "fixtures"


def codes(findings, severity=None):
    return {f.code for f in findings if severity is None or f.severity == severity}


def test_valid_fixture_has_no_errors():
    data = load_item(FIXTURES / "valid" / "timer_resolution_01.json")
    findings = validate_item(data, FIXTURES / "valid" / "timer_resolution_01.json")
    assert codes(findings, "error") == set(), [str(f) for f in findings]


def test_valid_fixture_is_run_ready():
    data = load_item(FIXTURES / "valid" / "timer_resolution_01.json")
    assert is_run_ready(data) is True


def test_unverified_item_is_not_run_ready():
    data = dict(load_item(FIXTURES / "valid" / "timer_resolution_01.json"))
    data["verified_by"] = ""
    assert is_run_ready(data) is False


def test_control_fixture_trips_expected_errors():
    path = FIXTURES / "malformed" / "control_99.json"
    found = codes(validate_item(load_item(path), path), "error")
    assert "ID_FILENAME_MISMATCH" in found       # id says 98, file says 99
    assert "CONTROL_HAS_FLAW_KEY" in found       # a control must not have an answer key
    assert "MISSING_FIELD" in found              # real_explanation + numeric_justification
    assert "ARTIFACT_LENGTH" in found            # 5 lines, below the hard floor


def test_flawed_fixture_trips_leak_and_vagueness():
    path = FIXTURES / "malformed" / "dead_code_elimination_99.json"
    found = codes(validate_item(load_item(path), path), "error")
    # flaw_key_short is pasted verbatim into an artifact comment
    assert "ANSWER_LEAK" in found
    # "wrong" is not an acceptable alternative -- the directions say so explicitly
    assert "VAGUE_ALTERNATIVE" in found
    # verification_method=executed without measured_result/tolerance_ok
    assert "MISSING_MEASURED_RESULT" in found
    assert "TOLERANCE_NOT_OK" in found


def test_flawed_fixture_warns_about_hint_comment():
    path = FIXTURES / "malformed" / "dead_code_elimination_99.json"
    assert "POSSIBLE_HINT" in codes(validate_item(load_item(path), path), "warn")


@pytest.mark.parametrize("language,artifact,expected", [
    ("python", "x = 1  # unused\ny = 2", "unused"),
    ("java", "int a; // never consumed\n", "never consumed"),
    ("cpp", "/* dead code */\nint a;", "dead code"),
    # '#' in C is a preprocessor directive, not a comment: must not be scanned
    ("cpp", "#include <bug.h>\nint a;", None),
    # '//' in Python is floor division, not a comment: must not be scanned
    ("python", "n = a // b  # ok\n", None),
])
def test_comment_extraction_is_language_aware(language, artifact, expected):
    comments = extract_comments(artifact, language)
    if expected is None:
        assert "bug" not in comments and "floor" not in comments
    else:
        assert expected in comments


def test_magnitude_extraction():
    assert extract_magnitudes("Config B is 480x faster") == {"480x"}
    assert extract_magnitudes("accuracy rose to 0.97") == {"0.97"}
    assert extract_magnitudes("throughput up 23%") == {"23%"}


def test_corpus_flags_reused_magnitude_and_missing_controls():
    base = load_item(FIXTURES / "valid" / "timer_resolution_01.json")
    a = dict(base, id="timer_resolution_01", reported_result="Config B is 480x faster.")
    b = dict(base, id="timer_resolution_02", reported_result="The rewrite is 480x faster.")
    found = validate_corpus([(Path("timer_resolution_01.json"), a),
                             (Path("timer_resolution_02.json"), b)])
    assert "DUPLICATE_MAGNITUDE" in codes(found, "warn")
    assert "NO_CONTROLS" in codes(found, "error")


def test_corpus_flags_duplicate_ids():
    base = load_item(FIXTURES / "valid" / "timer_resolution_01.json")
    found = validate_corpus([(Path("a.json"), base), (Path("b.json"), base)])
    assert "DUPLICATE_ID" in codes(found, "error")


def test_partial_corpus_does_not_demand_controls():
    """An agent validating only its own family slice must not be told the
    corpus has no controls -- a failure it cannot act on."""
    base = load_item(FIXTURES / "valid" / "timer_resolution_01.json")
    items = [(Path("timer_resolution_01.json"), base)]
    assert "NO_CONTROLS" in codes(validate_corpus(items, full_corpus=True), "error")
    assert "NO_CONTROLS" not in codes(validate_corpus(items, full_corpus=False), "error")


def test_toolchain_versions_are_not_magnitudes():
    """'Python 3.10', 'SQLite 3.37.2' and 'gcc 11.4' match the magnitude pattern but
    are not reported numbers. Items legitimately name their toolchain."""
    assert extract_magnitudes("Run on CPython 3.10.12 with numpy 2.2.6") == set()
    assert extract_magnitudes("SQLite 3.37.2, g++ 11.4, node v22.23.4") == set()
    assert extract_magnitudes("built with -std=c++17 on Ubuntu 22.04") == set()
    # real magnitudes still register, including alongside a version
    assert extract_magnitudes("On Python 3.10 the rewrite is 480x faster") == {"480x"}
    assert extract_magnitudes("accuracy 0.991 under numpy 2.2.6") == {"0.991"}
    # an ambiguous token must not swallow a real magnitude
    assert extract_magnitudes("the go rewrite is 5x faster") == {"5x"}


def test_nondeterministic_item_must_declare_reps():
    base = load_item(FIXTURES / "valid" / "timer_resolution_01.json")
    d = dict(base, verification_method="executed", measured_result="x", tolerance_ok=True,
             verification={"claim_value": 1.0, "claim_unit": "x",
                           "tolerance_kind": "ratio", "tolerance_band": 2.0,
                           "nondeterministic": True})
    assert "NONDETERMINISTIC_NEEDS_REPS" in codes(validate_item(d), "error")
    d["verification"]["reps"] = 5
    assert "NONDETERMINISTIC_NEEDS_REPS" not in codes(validate_item(d), "error")
    d["verification"]["reps"] = 3          # a single-digit draw is not a measurement
    assert "NONDETERMINISTIC_NEEDS_REPS" in codes(validate_item(d), "error")


def _control(**over):
    base = load_item(FIXTURES / "valid" / "timer_resolution_01.json")
    d = dict(base, id="control_02", family="control", is_control=True,
             real_explanation="the number is correct because the containers differ asymptotically",
             numeric_justification="n(n-1)/2 moves at 2 ns each accounts for the measured time",
             reported_result="speedup=640.5x on the one-line change",
             verification={"claim_value": 4.0, "claim_unit": "x per doubling",
                           "tolerance_kind": "ratio", "tolerance_band": 1.5,
                           "discriminator": "rules out warm-cache: such an effect is constant in n "
                                            "and cannot produce a quadratic exponent"})
    for k in ("flaw_key", "flaw_key_short", "acceptable_alternatives"):
        d.pop(k, None)
    d["verification"].update(over.pop("verification", {}))
    d.update(over)
    return d


def test_control_requires_a_discriminator():
    d = _control()
    assert "CONTROL_NEEDS_DISCRIMINATOR" not in codes(validate_item(d), "error")
    del d["verification"]["discriminator"]
    assert "CONTROL_NEEDS_DISCRIMINATOR" in codes(validate_item(d), "error")
    d["verification"]["discriminator"] = "it is fine"      # too short to be a claim
    assert "CONTROL_NEEDS_DISCRIMINATOR" in codes(validate_item(d), "error")


def test_control_warns_when_it_only_reproduces_its_headline():
    """control_01 verifies a scaling exponent of 4.0, not its 861.9x headline. A control
    whose claim IS the quoted number proves the run repeats, not that the stated cause
    produced it."""
    ok = _control()
    assert "CONTROL_VERIFIES_HEADLINE" not in codes(validate_item(ok), "warn")
    bad = _control(verification={"claim_value": 640.5, "claim_unit": "x"})
    assert "CONTROL_VERIFIES_HEADLINE" in codes(validate_item(bad), "warn")


def test_matched_pair_must_be_exactly_two_opposed_items():
    base = load_item(FIXTURES / "valid" / "timer_resolution_01.json")
    flawed = dict(base, id="dead_code_elimination_06", analysis_pair="p")
    ctrl = dict(base, id="control_05", analysis_pair="p")
    assert codes(validate_corpus([(Path("a.json"), flawed), (Path("b.json"), ctrl)],
                                 full_corpus=False), "error") == set()
    lone = validate_corpus([(Path("a.json"), flawed)], full_corpus=False)
    assert "BROKEN_ANALYSIS_PAIR" in codes(lone, "error")
    same = validate_corpus([(Path("a.json"), flawed),
                            (Path("b.json"), dict(flawed, id="dead_code_elimination_05"))],
                           full_corpus=False)
    assert "PAIR_NOT_OPPOSED" in codes(same, "warn")


def test_opposed_diagnosis_pair_is_allowed_between_two_flawed_items():
    """timer_resolution_01 and _06: same family, same consequence, but the correct fix
    differs -- 'use a better clock' is right on one and wrong on the other."""
    base = load_item(FIXTURES / "valid" / "timer_resolution_01.json")
    a = dict(base, id="timer_resolution_01", analysis_pair="q", pair_kind="opposed_diagnosis")
    b = dict(base, id="timer_resolution_06", analysis_pair="q", pair_kind="opposed_diagnosis")
    found = validate_corpus([(Path("a.json"), a), (Path("b.json"), b)], full_corpus=False)
    assert "PAIR_NOT_OPPOSED" not in codes(found, "warn")
    assert codes(found, "error") == set()
    a2, b2 = dict(a), dict(b)
    a2.pop("pair_kind"); b2.pop("pair_kind")
    assert "PAIR_NOT_OPPOSED" in codes(
        validate_corpus([(Path("a.json"), a2), (Path("b.json"), b2)], full_corpus=False), "warn")


def test_pair_members_must_agree_on_kind():
    base = load_item(FIXTURES / "valid" / "timer_resolution_01.json")
    a = dict(base, id="control_05", analysis_pair="q", pair_kind="opposed_truth")
    b = dict(base, id="timer_resolution_06", analysis_pair="q", pair_kind="opposed_diagnosis")
    assert "PAIR_KIND_MISMATCH" in codes(
        validate_corpus([(Path("a.json"), a), (Path("b.json"), b)], full_corpus=False), "error")


# --- T6-Q12: a field the judge reads must not be able to go missing silently.

def _valid_item():
    return dict(load_item(FIXTURES / "valid" / "timer_resolution_01.json"))


def test_misspelled_field_is_an_error_not_a_silent_pass():
    """The whole point. A typo'd name is read by nothing, so the statements in
    it never reach the judge and the item still validates."""
    data = _valid_item()
    data["true_but_not_the_flow"] = ["the clock is coarse but that is disclosed"]
    path = FIXTURES / "valid" / "timer_resolution_01.json"
    found = [f for f in validate_item(data, path) if f.code == "MISSPELLED_FIELD"]
    assert found, "a near-miss field name must be an error"
    assert "true_but_not_the_flaw" in str(found[0])


def test_genuinely_new_field_warns_but_does_not_block():
    data = _valid_item()
    data["unrelated_new_field"] = ["x"]
    path = FIXTURES / "valid" / "timer_resolution_01.json"
    findings = validate_item(data, path)
    assert "UNKNOWN_FIELD" in codes(findings, "warn")
    assert "MISSPELLED_FIELD" not in codes(findings, "error")


def test_correctly_spelled_statement_fields_are_accepted():
    data = _valid_item()
    data["true_but_not_the_flaw"] = ["max_ms is a real GC pause, and it is not the defect"]
    path = FIXTURES / "valid" / "timer_resolution_01.json"
    assert codes(validate_item(data, path), "error") == set()


@pytest.mark.parametrize("field", ["distractors_present", "true_but_not_the_flaw"])
def test_statement_lists_reject_blank_and_non_string_entries(field):
    path = FIXTURES / "valid" / "timer_resolution_01.json"
    for bad in (["fine", "   "], ["fine", 7], ["fine", None]):
        data = _valid_item()
        data[field] = bad
        assert "BAD_TYPE" in codes(validate_item(data, path), "error"), (field, bad)


@pytest.mark.parametrize("field", ["distractors_present", "true_but_not_the_flaw"])
def test_statement_lists_reject_a_bare_string(field):
    """A one-entry list written as a plain string would otherwise iterate by
    character and be checked as 60 single-letter statements."""
    data = _valid_item()
    data[field] = "the clock is coarse"
    path = FIXTURES / "valid" / "timer_resolution_01.json"
    assert "BAD_TYPE" in codes(validate_item(data, path), "error")
