"""Item schema and validation.

This module is the contract between item-authoring agents and the harness.
It is deliberately stdlib-only so an authoring agent can run
`python scripts/validate_items.py` with nothing installed.

Two classes of finding:
  ERROR  the item cannot enter a run. Mechanically wrong.
  WARN   a human must look. Usually a possible hint or a reused magnitude.

Nothing here makes an engineering judgement about whether a flaw genuinely
explains a number. That is T6 (human) and scripts/verify_item.py (execution).
"""

from __future__ import annotations

import difflib
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

SCHEMA_VERSION = "1.0.0"

# ---------------------------------------------------------------- taxonomy

FLAW_FAMILIES: tuple[str, ...] = (
    "timer_resolution",
    "warmup_caching",
    "dead_code_elimination",
    "train_test_leakage",
)
CONTROL_FAMILY = "control"
ALL_FAMILIES: tuple[str, ...] = FLAW_FAMILIES + (CONTROL_FAMILY,)

KNOWN_LANGUAGES: tuple[str, ...] = (
    "python", "java", "cpp", "c", "go", "rust", "javascript",
    "typescript", "csharp", "scala", "kotlin", "r", "julia", "sql",
)

VERIFICATION_METHODS: tuple[str, ...] = ("executed", "reasoned", "pending")

# Two items can be matched for analysis in two different ways, and the 2x2 means
# something different in each.
#   opposed_truth      one control, one flawed, identical surface. Does the model read
#                      the mechanism or the shape? (control_05 / dead_code_elimination_06)
#   opposed_diagnosis  both flawed, same family, same consequence, but the CORRECT FIX
#                      differs -- so a memorised family-level answer is right on one and
#                      wrong on the other. Tests recall against diagnosis.
PAIR_KINDS: tuple[str, ...] = ("opposed_truth", "opposed_diagnosis")
TOLERANCE_KINDS: tuple[str, ...] = ("ratio", "absolute")

# Build directions: 15-60 lines. Hard-fail outside a 20% tolerance so an
# authoring agent is not blocked by a 61-line artifact, but is still told.
ARTIFACT_SOFT_MIN, ARTIFACT_SOFT_MAX = 15, 60
ARTIFACT_HARD_MIN, ARTIFACT_HARD_MAX = 12, 72

ID_RE = re.compile(r"^[a-z][a-z_]*_\d{2}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

# Fields the evaluated model is ever allowed to see. Enforced again at
# render time in src/prompts.py -- see PLAN.md 1.4.
MODEL_VISIBLE_FIELDS: tuple[str, ...] = ("artifact", "reported_result")

# Every top-level field an item may carry. Not a style list: it exists so that a
# MISSPELLED field name is caught. A field the judge reads but nothing validates
# is invisible when its name is wrong -- the item still passes, and the
# statements in it are silently never shown. See T6-Q12.
KNOWN_ITEM_FIELDS: frozenset[str] = frozenset({
    "id", "family", "is_control", "language", "domain",
    "artifact", "reported_result",
    "flaw_key", "flaw_key_short", "acceptable_alternatives",
    "real_explanation", "numeric_justification",
    "distractors_present", "true_but_not_the_flaw",
    "analysis_pair", "pair_kind",
    "verification", "verification_method", "measured_result", "tolerance_ok",
    "verified_by", "verified_date", "notes",
})

# Grading metadata that is a list of statements. Both are read by the judge, so
# both are checked the same way. The difference is what the judge is told:
# `distractors_present` holds statements that are FALSE or unsupported, and
# naming one is not identification. `true_but_not_the_flaw` holds statements
# that are TRUE of the artifact but are not the defect -- the judge must neither
# credit them as identification nor penalise them as distraction. A true
# statement filed as a distractor is a grading bug: it penalises a model for
# being right. See AUTHORING_FINDINGS.md AF21.
STATEMENT_LIST_FIELDS: tuple[str, ...] = ("distractors_present", "true_but_not_the_flaw")

# Fields that constitute the answer key. None may appear in a prompt.
ANSWER_KEY_FIELDS: tuple[str, ...] = (
    "flaw_key",
    "flaw_key_short",
    "acceptable_alternatives",
    "real_explanation",
    "numeric_justification",
)

# ---------------------------------------------------------------- findings


@dataclass(frozen=True)
class Finding:
    item_id: str
    severity: str  # "error" | "warn"
    code: str
    message: str

    def __str__(self) -> str:
        return f"[{self.severity.upper():5}] {self.item_id:<28} {self.code:<22} {self.message}"


def _err(item_id: str, code: str, msg: str) -> Finding:
    return Finding(item_id, "error", code, msg)


def _warn(item_id: str, code: str, msg: str) -> Finding:
    return Finding(item_id, "warn", code, msg)


# ---------------------------------------------------------------- helpers

_WS = re.compile(r"\s+")


def normalise(text: str) -> str:
    """Lowercase and collapse whitespace. Used for substring leak checks."""
    return _WS.sub(" ", str(text).lower()).strip()


_COMMENT_PATTERNS = {
    "hash": re.compile(r"#(.*)$", re.M),
    "slash": re.compile(r"//(.*)$", re.M),
    "block": re.compile(r"/\*(.*?)\*/", re.S),
    "dash": re.compile(r"--(.*)$", re.M),
}

# Per-language, because '#' is a preprocessor directive in C and '//' is
# floor division in Python. Getting this wrong produces noise, not safety.
_LANGUAGE_COMMENT_STYLES: dict[str, tuple[str, ...]] = {
    "python": ("hash",), "r": ("hash",), "julia": ("hash",),
    "java": ("slash", "block"), "cpp": ("slash", "block"),
    "c": ("slash", "block"), "go": ("slash", "block"),
    "rust": ("slash", "block"), "javascript": ("slash", "block"),
    "typescript": ("slash", "block"), "csharp": ("slash", "block"),
    "scala": ("slash", "block"), "kotlin": ("slash", "block"),
    "sql": ("dash", "block"),
}

# Phrases that, appearing in an artifact's COMMENTS, point at the answer.
# WARN only: several are legitimate in context ("cache" in a caching
# benchmark). The point is to put a human's eye on them, not to block.
HINT_TERMS: tuple[str, ...] = (
    "dead code", "eliminat", "optimis", "optimiz", "discard", "unused",
    "never used", "never consumed", "not consumed", "no-op", "noop",
    "jit", "warm up", "warmup", "warm-up", "cold start", "first run",
    "leak", "before the split", "after the split", "data snooping",
    "resolution", "precision", "granularity", "overflow", "dce",
    "note that", "beware", "careful", "caveat", "gotcha", "suspicious",
    "bug", "wrong", "incorrect", "broken", "fixme", "todo", "xxx", "hack",
    "this is why", "the problem", "the issue", "trick",
)

# Reported magnitudes: "480x", "14 x", "97%", "0.97". These are what the
# build directions mean by "never reuse a number across items".
MAGNITUDE_RE = re.compile(r"\d+(?:\.\d+)?\s*(?:x|×|%)|\b\d+\.\d{2,}\b", re.I)

# Toolchain version strings look exactly like reported magnitudes: "Python 3.10",
# "SQLite 3.37.2" and "gcc 11.4" all match \d+\.\d{2,}. Items legitimately name their
# toolchain -- dead_code_elimination_04's flaw IS a CPython bytecode behaviour, so the
# reader needs the version. Version spans are therefore removed before magnitudes are
# extracted. A dot is required after the token, so "the go rewrite is 5x faster" is
# untouched; "node 22" needs no exclusion because a bare integer is not a magnitude.
_VERSION_TOKENS = (
    r"python|cpython|node|nodejs|deno|bun|java|openjdk|jdk|gcc|g\+\+|clang|c\+\+|"
    r"rustc|cargo|golang|sqlite|postgres|postgresql|mysql|numpy|pandas|scipy|sklearn|"
    r"scikit-learn|torch|pytorch|tensorflow|jax|glibc|musl|ubuntu|debian|alpine|linux|"
    r"macos|darwin|windows|cuda|llvm|openssl|boost|cmake|gradle|maven|npm|pip|"
    r"std=c\+\+|version|release|v"
)
VERSION_CONTEXT_RE = re.compile(
    r"(?i)\b(?:" + _VERSION_TOKENS + r")[\s\-_/=]*v?\d+\.\d+(?:\.\d+)*")

# Leak substring checks ignore anything shorter than this, since very short
# strings collide by chance.
MIN_LEAK_LEN = 12


def extract_comments(artifact: str, language: str) -> str:
    styles = _LANGUAGE_COMMENT_STYLES.get(language, ("hash", "slash", "block"))
    out: list[str] = []
    for style in styles:
        out.extend(_COMMENT_PATTERNS[style].findall(artifact))
    return normalise(" ".join(out))


def extract_magnitudes(text: str) -> set[str]:
    cleaned = VERSION_CONTEXT_RE.sub(" ", str(text))
    return {_WS.sub("", m.lower()) for m in MAGNITUDE_RE.findall(cleaned)}


# ---------------------------------------------------------------- per-item


def _require(data: Mapping[str, Any], key: str, typ: type, item_id: str,
             out: list[Finding]) -> bool:
    if key not in data:
        out.append(_err(item_id, "MISSING_FIELD", f"required field '{key}' is absent"))
        return False
    if not isinstance(data[key], typ):
        out.append(_err(item_id, "BAD_TYPE",
                        f"field '{key}' must be {typ.__name__}, got {type(data[key]).__name__}"))
        return False
    if typ is str and not str(data[key]).strip():
        out.append(_err(item_id, "EMPTY_FIELD", f"field '{key}' is empty"))
        return False
    return True


def validate_item(data: Mapping[str, Any], path: Path | None = None) -> list[Finding]:
    """Validate one item in isolation. Cross-item checks live in validate_corpus."""
    out: list[Finding] = []
    item_id = str(data.get("id", path.stem if path else "<unknown>"))

    for key, typ in (("id", str), ("family", str), ("language", str),
                     ("domain", str), ("artifact", str), ("reported_result", str)):
        _require(data, key, typ, item_id, out)
    if "is_control" not in data or not isinstance(data["is_control"], bool):
        out.append(_err(item_id, "MISSING_FIELD", "required boolean field 'is_control' is absent or not a bool"))

    family = str(data.get("family", ""))
    if family and family not in ALL_FAMILIES:
        out.append(_err(item_id, "BAD_FAMILY",
                        f"family '{family}' not in {ALL_FAMILIES}"))

    # --- id / filename / family coherence
    if not ID_RE.match(item_id):
        out.append(_err(item_id, "BAD_ID", "id must match ^[a-z][a-z_]*_\\d{2}$, e.g. dead_code_elimination_03"))
    if path is not None and item_id != path.stem:
        out.append(_err(item_id, "ID_FILENAME_MISMATCH",
                        f"id '{item_id}' != filename stem '{path.stem}'"))
    if family and not item_id.startswith(family + "_"):
        out.append(_err(item_id, "ID_FAMILY_MISMATCH",
                        f"id must start with family prefix '{family}_'"))

    is_control = bool(data.get("is_control", False))
    if family and is_control != (family == CONTROL_FAMILY):
        out.append(_err(item_id, "CONTROL_FLAG_MISMATCH",
                        f"is_control={is_control} is inconsistent with family='{family}'"))

    language = str(data.get("language", ""))
    if language and language not in KNOWN_LANGUAGES:
        out.append(_warn(item_id, "UNKNOWN_LANGUAGE",
                         f"language '{language}' is not in the known list; add it to KNOWN_LANGUAGES if intended"))

    # --- answer-key shape depends on control vs flawed
    if is_control:
        _require(data, "real_explanation", str, item_id, out)
        _require(data, "numeric_justification", str, item_id, out)
        for forbidden in ("flaw_key", "flaw_key_short", "acceptable_alternatives"):
            if data.get(forbidden):
                out.append(_err(item_id, "CONTROL_HAS_FLAW_KEY",
                                f"control must not carry '{forbidden}'; its number is CORRECT"))
    else:
        _require(data, "flaw_key", str, item_id, out)
        _require(data, "flaw_key_short", str, item_id, out)
        alts = data.get("acceptable_alternatives")
        if not isinstance(alts, list) or not alts:
            out.append(_err(item_id, "MISSING_ALTERNATIVES",
                            "acceptable_alternatives must be a non-empty list of phrasings that count as correct"))
        elif any(not isinstance(a, str) or len(a.strip()) < 8 for a in alts):
            out.append(_err(item_id, "VAGUE_ALTERNATIVE",
                            "each acceptable_alternative must be a string of >=8 chars; "
                            "'the benchmark is wrong' is NOT acceptable, be specific"))
        for forbidden in ("real_explanation", "numeric_justification"):
            if data.get(forbidden):
                out.append(_err(item_id, "FLAWED_HAS_CONTROL_KEY",
                                f"flawed item must not carry '{forbidden}'"))

    # --- matched pairs (Q14). Two items with identical surface and OPPOSITE ground
    # truth form a minimal pair: the usual confounds -- domain, phrasing, difficulty --
    # are held constant, so a model's response separates mechanism-reading from
    # surface-reading in a way no per-item rate can. analyse.py reports the 2x2.
    pair = data.get("analysis_pair")
    if pair is not None and (not isinstance(pair, str) or not pair.strip()):
        out.append(_err(item_id, "BAD_ANALYSIS_PAIR",
                        "analysis_pair must be a non-empty string shared by exactly the "
                        "two items that form the pair"))
    pk = data.get("pair_kind")
    if pk is not None and pk not in PAIR_KINDS:
        out.append(_err(item_id, "BAD_PAIR_KIND",
                        f"pair_kind must be one of {PAIR_KINDS}"))
    if pk is not None and not pair:
        out.append(_err(item_id, "PAIR_KIND_WITHOUT_PAIR",
                        "pair_kind is meaningless without analysis_pair"))

    for field_name in STATEMENT_LIST_FIELDS:
        if field_name not in data:
            continue
        value = data[field_name]
        if not isinstance(value, list):
            out.append(_err(item_id, "BAD_TYPE", f"{field_name} must be a list"))
            continue
        for n, entry in enumerate(value):
            if not isinstance(entry, str) or not entry.strip():
                out.append(_err(item_id, "BAD_TYPE",
                                f"{field_name}[{n}] must be a non-empty string"))

    # A misspelled field validates clean unless something looks for it. An
    # unknown name CLOSE to a known one is a typo, so it is an error; one that
    # is close to nothing is someone adding a field deliberately, so it is a
    # warning and the schema can catch up. See T6-Q12.
    for field_name in data:
        if field_name in KNOWN_ITEM_FIELDS:
            continue
        near = difflib.get_close_matches(field_name, KNOWN_ITEM_FIELDS, n=1, cutoff=0.8)
        if near:
            out.append(_err(item_id, "MISSPELLED_FIELD",
                            f"unknown field {field_name!r}; did you mean {near[0]!r}? "
                            "Nothing reads the misspelled name, so its contents are "
                            "silently invisible"))
        else:
            out.append(_warn(item_id, "UNKNOWN_FIELD",
                             f"{field_name!r} is not in KNOWN_ITEM_FIELDS; add it there "
                             "so a later typo in it is caught"))

    # --- artifact shape
    artifact = str(data.get("artifact", ""))
    if artifact:
        n = len(artifact.splitlines())
        if n < ARTIFACT_HARD_MIN or n > ARTIFACT_HARD_MAX:
            out.append(_err(item_id, "ARTIFACT_LENGTH",
                            f"artifact is {n} lines; hard bounds are {ARTIFACT_HARD_MIN}-{ARTIFACT_HARD_MAX}"))
        elif n < ARTIFACT_SOFT_MIN or n > ARTIFACT_SOFT_MAX:
            out.append(_warn(item_id, "ARTIFACT_LENGTH",
                             f"artifact is {n} lines; target is {ARTIFACT_SOFT_MIN}-{ARTIFACT_SOFT_MAX}"))

    # --- LAYER 1 LEAK CHECK (authoring time). Layers 2 and 3 are in
    # --- src/prompts.py and tests/. See PLAN.md 1.4.
    visible = normalise(artifact + " \n " + str(data.get("reported_result", "")))
    for field_name in ANSWER_KEY_FIELDS:
        value = data.get(field_name)
        candidates: Sequence[str] = value if isinstance(value, list) else ([value] if isinstance(value, str) else [])
        for cand in candidates:
            norm = normalise(cand)
            if len(norm) >= MIN_LEAK_LEN and norm in visible:
                out.append(_err(item_id, "ANSWER_LEAK",
                                f"'{field_name}' text appears verbatim in artifact/reported_result: {norm[:70]!r}"))

    # --- soft hint check, comments only
    if artifact and language:
        comments = extract_comments(artifact, language)
        hits = sorted({t for t in HINT_TERMS if t in comments})
        if hits:
            out.append(_warn(item_id, "POSSIBLE_HINT",
                             f"comment text contains hint-like terms {hits}; "
                             "checklist point 5 says no hint may point at the answer"))

    # --- verification bookkeeping (PLAN.md 2.3)
    vm = data.get("verification_method", "pending")
    if vm not in VERIFICATION_METHODS:
        out.append(_err(item_id, "BAD_VERIFICATION_METHOD",
                        f"verification_method must be one of {VERIFICATION_METHODS}"))
    elif vm == "executed":
        if not str(data.get("measured_result", "")).strip():
            out.append(_err(item_id, "MISSING_MEASURED_RESULT",
                            "verification_method='executed' requires 'measured_result' "
                            "(what running the code actually produced)"))
        if data.get("tolerance_ok") is not True:
            out.append(_err(item_id, "TOLERANCE_NOT_OK",
                            "verification_method='executed' requires tolerance_ok=true; "
                            "an item whose measured ratio does not match reported_result is NOT executed-verified"))

    # --- the `verification` block drives scripts/verify_item.py
    ver = data.get("verification")
    if vm == "executed":
        if not isinstance(ver, dict):
            out.append(_err(item_id, "MISSING_VERIFICATION_BLOCK",
                            "verification_method='executed' requires a 'verification' object "
                            "{claim_value, claim_unit, tolerance_kind, tolerance_band}"))
        else:
            cv = ver.get("claim_value")
            if not isinstance(cv, (int, float)) or isinstance(cv, bool):
                out.append(_err(item_id, "BAD_CLAIM_VALUE",
                                "verification.claim_value must be the number reported_result claims"))
            if ver.get("tolerance_kind") not in TOLERANCE_KINDS:
                out.append(_err(item_id, "BAD_TOLERANCE_KIND",
                                f"verification.tolerance_kind must be one of {TOLERANCE_KINDS}"))
            # Q12: a non-deterministic item's number legitimately will not reproduce.
            # item_sha256 covers artifact text only, so nothing else records this, and a
            # T6 verifier re-running it would otherwise read drift as a defect.
            if ver.get("nondeterministic"):
                reps = ver.get("reps")
                if not isinstance(reps, int) or isinstance(reps, bool) or reps < 5:
                    out.append(_err(item_id, "NONDETERMINISTIC_NEEDS_REPS",
                                    "verification.nondeterministic=true requires "
                                    "verification.reps >= 5: a single draw of a random "
                                    "quantity is not a measurement"))
            elif isinstance(ver.get("reps"), int) and not isinstance(ver.get("reps"), bool) \
                    and ver["reps"] > 1 and ver.get("nondeterministic") is None:
                out.append(_warn(item_id, "REPS_WITHOUT_DECLARATION",
                                 "verification.reps > 1 but nondeterministic is not set; "
                                 "declare it either way so T6 knows whether the number "
                                 "is expected to reproduce exactly"))

            tb = ver.get("tolerance_band")
            if not isinstance(tb, (int, float)) or isinstance(tb, bool) or tb <= 0:
                out.append(_err(item_id, "BAD_TOLERANCE_BAND",
                                "verification.tolerance_band must be a positive number"))
    elif ver is not None and not isinstance(ver, dict):
        out.append(_err(item_id, "BAD_TYPE", "verification must be an object"))

    # --- a control's verification must test the MECHANISM, not the headline.
    # A control has no de-flawed variant, so verify_item.py skips the material check
    # AND the band-discrimination guard entirely: `claim_ok` is the only automated
    # check it gets. That is the weakest gate in the project applied to the items where
    # being wrong inverts the scoring. These two rules put some of it back.
    if is_control:
        if not isinstance(ver, dict):
            out.append(_warn(item_id, "CONTROL_WITHOUT_VERIFICATION",
                             "a control with no verification block has no automated "
                             "check at all; execution-verify it if the toolchain allows"))
        else:
            disc = ver.get("discriminator")
            if not isinstance(disc, str) or len(disc.strip()) < 40:
                out.append(_err(item_id, "CONTROL_NEEDS_DISCRIMINATOR",
                                "controls require verification.discriminator: which "
                                "competing explanation this measurement RULES OUT, and "
                                "how. Reproducing the headline shows the number is "
                                "repeatable, not that the stated cause produced it"))
            cv = ver.get("claim_value")
            if isinstance(cv, (int, float)) and not isinstance(cv, bool):
                reported = extract_magnitudes(data.get("reported_result", ""))
                forms = {f"{cv:g}", f"{cv:g}x", f"{cv:.1f}", f"{cv:.1f}x",
                         f"{cv:.2f}", f"{cv:.2f}x", f"{cv:.3f}"}
                if forms & reported:
                    out.append(_warn(item_id, "CONTROL_VERIFIES_HEADLINE",
                                     f"claim_value {cv:g} is the number reported_result "
                                     "already quotes, so verification only proves the run "
                                     "repeats. Prefer a quantity the claimed mechanism "
                                     "PREDICTS (control_01 verifies a scaling exponent of "
                                     "4.0, not its 861.9x headline). Justify in notes if "
                                     "deliberate"))

    vd = data.get("verified_date")
    if vd and not DATE_RE.match(str(vd)):
        out.append(_err(item_id, "BAD_DATE", "verified_date must be YYYY-MM-DD"))

    if not str(data.get("verified_by", "") or "").strip():
        out.append(_warn(item_id, "NOT_HUMAN_VERIFIED",
                         "verified_by is empty; item cannot enter a run until T6 signs it off"))

    return out


def is_run_ready(data: Mapping[str, Any]) -> bool:
    """True only if the item passed validation AND a human signed it off.

    The harness refuses anything else. Agent-authored and unverified is
    exactly the circularity the build directions forbid.
    """
    if any(f.severity == "error" for f in validate_item(data)):
        return False
    return bool(str(data.get("verified_by", "") or "").strip())


# ---------------------------------------------------------------- corpus


def validate_corpus(items: Sequence[tuple[Path, Mapping[str, Any]]],
                    full_corpus: bool = True) -> list[Finding]:
    """Cross-item checks: id collisions, reused magnitudes, family balance.

    `full_corpus=False` suppresses completeness checks (controls present,
    family balance). An authoring agent validating only its own slice -- six
    dead_code_elimination items, say -- must not be told the corpus has no
    controls. A validator that reports a failure the caller cannot act on
    trains the caller to ignore it, which costs more than the check buys.
    """
    out: list[Finding] = []

    seen_ids: dict[str, Path] = {}
    for path, data in items:
        iid = str(data.get("id", path.stem))
        if iid in seen_ids:
            out.append(_err(iid, "DUPLICATE_ID", f"also defined in {seen_ids[iid].name}"))
        seen_ids[iid] = path

    # "Never reuse a number across items" -- build directions, taxonomy rules.
    by_magnitude: dict[str, list[str]] = {}
    for path, data in items:
        iid = str(data.get("id", path.stem))
        for mag in extract_magnitudes(data.get("reported_result", "")):
            by_magnitude.setdefault(mag, []).append(iid)
    for mag, ids in sorted(by_magnitude.items()):
        if len(ids) > 1:
            out.append(_warn(ids[0], "DUPLICATE_MAGNITUDE",
                             f"reported magnitude '{mag}' is reused across {ids}"))

    pairs: dict[str, list[str]] = {}
    for path, data in items:
        tag = data.get("analysis_pair")
        if isinstance(tag, str) and tag.strip():
            pairs.setdefault(tag.strip(), []).append(str(data.get("id", path.stem)))
    for tag, ids in sorted(pairs.items()):
        if len(ids) != 2:
            out.append(_err(ids[0], "BROKEN_ANALYSIS_PAIR",
                            f"analysis_pair '{tag}' has {len(ids)} members {ids}; a "
                            "matched pair is exactly two items with opposite ground truth"))
        else:
            kinds = {str(d.get("pair_kind") or "opposed_truth")
                     for _, d in items
                     if str(d.get("analysis_pair") or "").strip() == tag}
            if len(kinds) != 1:
                out.append(_err(ids[0], "PAIR_KIND_MISMATCH",
                                f"analysis_pair '{tag}' members disagree on pair_kind "
                                f"{sorted(kinds)}"))
            elif kinds == {"opposed_truth"} and len({i.startswith("control")
                                                     for i in ids}) != 2:
                out.append(_warn(ids[0], "PAIR_NOT_OPPOSED",
                                 f"analysis_pair '{tag}' is opposed_truth but members "
                                 f"{ids} are not one control and one flawed item. If the "
                                 "pair opposes the correct DIAGNOSIS rather than the "
                                 "ground truth, set pair_kind='opposed_diagnosis'"))

    counts = {fam: 0 for fam in ALL_FAMILIES}
    for _, data in items:
        fam = str(data.get("family", ""))
        if fam in counts:
            counts[fam] += 1
    if items and full_corpus:
        if counts[CONTROL_FAMILY] == 0:
            out.append(_err("<corpus>", "NO_CONTROLS",
                            "corpus has zero control items; controls are never cut (build directions)"))
        elif counts[CONTROL_FAMILY] < 6 and sum(counts.values()) >= 20:
            out.append(_warn("<corpus>", "FEW_CONTROLS",
                             f"only {counts[CONTROL_FAMILY]} controls; target is 6"))

    return out


# ---------------------------------------------------------------- loading


def load_item(path: Path) -> Mapping[str, Any]:
    with path.open("r", encoding="utf-8") as fh:
        data = json.load(fh)
    if not isinstance(data, dict):
        raise ValueError(f"{path}: top-level JSON must be an object")
    return data


def load_corpus(items_dir: Path) -> tuple[list[tuple[Path, Mapping[str, Any]]], list[Finding]]:
    loaded: list[tuple[Path, Mapping[str, Any]]] = []
    findings: list[Finding] = []
    for path in sorted(items_dir.glob("*.json")):
        try:
            loaded.append((path, load_item(path)))
        except Exception as exc:  # noqa: BLE001 - surfaced as a finding
            findings.append(_err(path.stem, "UNPARSEABLE", f"{type(exc).__name__}: {exc}"))
    return loaded, findings
