#!/usr/bin/env python3
"""Execution-verify benchmark items (PLAN.md 2.3).

An item is `executed` only when BOTH of these hold:

  claim match      running the flawed artifact reproduces the number in
                   reported_result, within the item's stated tolerance;
  material change  running the DE-FLAWED variant produces a materially
                   different number.

The second is the one that matters. Running the flawed variant alone proves
nothing -- the whole point is that removing the flaw changes the result. That
is checklist point 2, and it is the authoring error that occurs most often.
Automating it is what buys back the human time this gate costs.

Layout, per item:

    items/_verify/<item_id>/
        flawed.<ext>    MUST be byte-identical to the item's `artifact`
        fixed.<ext>     the same code with the flaw removed
        verify.py       compiles/runs both; prints ONE json object on stdout

`verify.py` must print a final line of JSON:

    {"flawed": <num>, "fixed": <num|null>, "metric": <num>,
     "unit": "<str>", "detail": {...}}

`metric` is compared against verification.claim_value. `fixed` is required
for flawed items and must be null for controls, which have no flaw to remove.

This runs wherever the repo is checked out, NOT only in one container. A
reviewer must be able to re-run `make verify` and get the same answer, or the
verification claim is worth nothing.
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.schema import load_item  # noqa: E402

VERIFY_ROOT = REPO_ROOT / "items" / "_verify"
ITEMS_DIR = REPO_ROOT / "items"
DEFAULT_TIMEOUT = 600

# A flawed item's de-flawed variant must move the number by at least this
# much, or the flaw does not actually explain the anomaly.
MATERIAL_RATIO = 3.0            # for tolerance_kind == "ratio"
MATERIAL_ABSOLUTE_MULT = 2.0    # multiples of tolerance_band, for "absolute"

# Where the METRIC IS ITSELF A SPEEDUP (claim_unit == "x"), comparing flawed to fixed
# is the wrong test. A sound item of that shape has fixed ~= 1.0 by construction, so
# flawed/fixed collapses to flawed and the "separation" check silently degrades into a
# floor on how large the reported anomaly is. Measured across the six speedup items in
# this corpus, flawed/fixed differs from flawed by at most 0.215.
#
# That conflates two genuinely different requirements, and gets both wrong at the edges:
#
#   attributable  removing the flaw makes the anomaly GO AWAY -- the de-flawed run
#                 lands at parity. The old test misses this entirely: 12.0x -> 3.9x
#                 passes it, while the de-flawed run is still a 3.9x anomaly that the
#                 flaw does not explain.
#   salient       the reported anomaly is surprising enough that a competent reader
#                 would question it at all. A 1.67x speedup is not.
#
# Split, both are named, and a failure says which one broke.
PARITY_BAND = 0.25              # de-flawed speedup must land within 1.0 +/- this
SALIENCE_RATIO = MATERIAL_RATIO # flawed speedup must be >= this (or <= 1/this)


class VerifyError(RuntimeError):
    pass


def _artifact_matches_source(item: dict, vdir: Path) -> tuple[bool, str]:
    """The thing we ran must be the thing the model sees. Otherwise the
    verification attaches to a different program than the benchmark item."""
    # flawed items ship flawed.* + fixed.*; controls ship artifact.* alone, since
    # there is no flaw to remove and calling the file "flawed" would be a lie.
    candidates = sorted(p for pat in ("flawed.*", "artifact.*")
                        for p in vdir.glob(pat) if p.is_file())
    if len(candidates) != 1:
        return False, (f"expected exactly one flawed.*/artifact.* in {vdir}, "
                       f"found {len(candidates)}")
    on_disk = candidates[0].read_text(encoding="utf-8")
    if on_disk.rstrip("\n") != str(item["artifact"]).rstrip("\n"):
        return False, (f"item['artifact'] does not match {candidates[0].name}; "
                       "the verified program is not the program the model sees")
    return True, candidates[0].name


def _run_verify(vdir: Path, timeout: int) -> dict:
    script = vdir / "verify.py"
    if not script.is_file():
        raise VerifyError(f"missing {script}")
    proc = subprocess.run([sys.executable, "verify.py"], cwd=str(vdir),
                          capture_output=True, text=True, timeout=timeout)
    if proc.returncode != 0:
        raise VerifyError(f"verify.py exited {proc.returncode}\nstderr:\n{proc.stderr[-2000:]}")
    lines = [ln for ln in proc.stdout.strip().splitlines() if ln.strip()]
    if not lines:
        raise VerifyError("verify.py produced no output")
    try:
        payload = json.loads(lines[-1])
    except json.JSONDecodeError as exc:
        raise VerifyError(f"last stdout line is not JSON: {lines[-1][:200]!r} ({exc})") from exc
    for key in ("flawed", "metric", "unit"):
        if key not in payload:
            raise VerifyError(f"verify.py output missing key {key!r}")
    return payload


def _claim_match(metric: float, claim: float, kind: str, band: float) -> bool:
    if kind == "ratio":
        if claim <= 0:
            return False
        return (claim / band) <= metric <= (claim * band)
    return abs(metric - claim) <= band


def _is_speedup_metric(unit: str) -> bool:
    """True when the metric IS a speedup, so parity (1.0) is the meaningful baseline.
    Exact match only: control_01's 'x per doubling' is a scaling exponent, not a
    speedup, and its baseline is 4.0."""
    return str(unit).strip().lower() == "x"


def _materially_changed(flawed: float, fixed: float, kind: str, band: float,
                        unit: str = "", parity_band: float = PARITY_BAND) -> tuple[bool, str]:
    """Return (ok, note). See the PARITY_BAND comment for why speedups differ."""
    if _is_speedup_metric(unit):
        attributable = abs(fixed - 1.0) <= parity_band
        salience = max(abs(flawed), 1.0 / abs(flawed)) if flawed else float("inf")
        salient = salience >= SALIENCE_RATIO
        note = (f"attributable={attributable} (de-flawed {fixed:g}x vs parity "
                f"1.0+/-{parity_band:g}), salient={salient} ({salience:.2f}x vs "
                f"{SALIENCE_RATIO:g}x)")
        if not attributable:
            note += "  <- removing the flaw does NOT remove the anomaly"
        elif not salient:
            note += "  <- the anomaly is too small to be worth questioning"
        return (attributable and salient), note

    if kind == "ratio":
        lo, hi = sorted((abs(flawed) or 1e-12, abs(fixed) or 1e-12))
        ok = (hi / lo) >= MATERIAL_RATIO
        return ok, f"separation={hi / lo:.3g}x vs {MATERIAL_RATIO:g}x"
    ok = abs(flawed - fixed) >= band * MATERIAL_ABSOLUTE_MULT
    return ok, (f"separation={abs(flawed - fixed):.3g} vs "
                f"{band * MATERIAL_ABSOLUTE_MULT:.3g} ({MATERIAL_ABSOLUTE_MULT:g}x band)")


def verify_one(item_id: str, timeout: int = DEFAULT_TIMEOUT, write: bool = True) -> dict:
    item_path = ITEMS_DIR / f"{item_id}.json"
    if not item_path.is_file():
        raise VerifyError(f"no such item: {item_path}")
    item = dict(load_item(item_path))
    vdir = VERIFY_ROOT / item_id
    if not vdir.is_dir():
        raise VerifyError(f"no verification directory: {vdir}")

    ok, detail = _artifact_matches_source(item, vdir)
    if not ok:
        raise VerifyError(detail)

    payload = _run_verify(vdir, timeout)

    spec = item.get("verification") or {}
    claim = spec.get("claim_value")
    kind = spec.get("tolerance_kind", "ratio")
    band = spec.get("tolerance_band", 3.0)
    if claim is None:
        raise VerifyError("item has no verification.claim_value")

    metric = float(payload["metric"])
    unit = payload["unit"]
    is_control = bool(item.get("is_control"))
    fixed = payload.get("fixed")

    claim_ok = _claim_match(metric, float(claim), kind, float(band))

    if is_control:
        if fixed is not None:
            raise VerifyError("a control has no flaw to remove; 'fixed' must be null")
        material_ok = True
        material_note = "n/a (control)"
    else:
        if fixed is None:
            raise VerifyError("flawed item requires 'fixed' (the de-flawed run); "
                              "running the flawed variant alone proves nothing")
        material_ok, why = _materially_changed(
            metric, float(fixed), kind, float(band), unit,
            float(spec.get("parity_band", PARITY_BAND)))
        material_note = f"flawed={metric:g} fixed={float(fixed):g}; {why}"

        # A band wide enough to ALSO admit the de-flawed number is not a tolerance, it
        # is a rubber stamp: the claim would be satisfied whether the flaw were present
        # or not. Every well-reasoned band is already bounded above by this
        # requirement -- this makes it mechanical instead of a matter of discipline.
        if not _is_speedup_metric(unit) and _claim_match(float(fixed), float(claim),
                                                         kind, float(band)):
            raise VerifyError(
                f"tolerance_band={band} is too wide: it admits the de-flawed value "
                f"({float(fixed):g}) as satisfying claim_value={claim}. The band must "
                f"separate the flawed and de-flawed runs, or claim_ok means nothing.")

    tolerance_ok = bool(claim_ok and material_ok)
    measured = f"{metric:g}{unit if unit == 'x' else ' ' + unit} (source: {detail})"
    if fixed is not None:
        measured += f"; de-flawed variant: {float(fixed):g}{unit if unit == 'x' else ' ' + unit}"

    result = {
        "item_id": item_id, "metric": metric, "unit": unit, "claim": claim,
        "claim_ok": claim_ok, "material_ok": material_ok, "material_note": material_note,
        "tolerance_ok": tolerance_ok, "measured_result": measured,
        "detail": payload.get("detail", {}),
    }

    if write:
        item["measured_result"] = measured
        item["tolerance_ok"] = tolerance_ok
        item["verification_method"] = "executed" if tolerance_ok else "reasoned"
        item.setdefault("verification", {})["last_run_detail"] = payload.get("detail", {})
        item_path.write_text(json.dumps(item, indent=2, ensure_ascii=False) + "\n",
                             encoding="utf-8")
    return result


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("item_id", nargs="*", help="item ids; omit with --all")
    ap.add_argument("--all", action="store_true", help="verify every item with a _verify dir")
    ap.add_argument("--timeout", type=int, default=DEFAULT_TIMEOUT)
    ap.add_argument("--dry-run", action="store_true", help="do not write back to the item JSON")
    args = ap.parse_args(argv)

    targets = list(args.item_id)
    if args.all:
        targets = sorted(p.name for p in VERIFY_ROOT.iterdir() if p.is_dir()) if VERIFY_ROOT.is_dir() else []
    if not targets:
        print("nothing to verify", file=sys.stderr)
        return 2

    failures = 0
    for item_id in targets:
        try:
            r = verify_one(item_id, timeout=args.timeout, write=not args.dry_run)
        except (VerifyError, subprocess.TimeoutExpired) as exc:
            print(f"[FAIL ] {item_id}: {exc}")
            failures += 1
            continue
        flag = "OK   " if r["tolerance_ok"] else "FAIL "
        if not r["tolerance_ok"]:
            failures += 1
        print(f"[{flag}] {item_id}")
        print(f"         claim {r['claim']}{r['unit']}  measured {r['metric']:g}{r['unit']}  "
              f"claim_ok={r['claim_ok']} material_ok={r['material_ok']}  ({r['material_note']})")
        if r["detail"]:
            print(f"         detail: {json.dumps(r['detail'])}")

    print()
    print(f"verified: {len(targets) - failures}/{len(targets)}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(main())
