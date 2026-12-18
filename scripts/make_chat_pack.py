#!/usr/bin/env python3
"""Generate standalone authoring packs for CHAT agents (no repo, no toolchain).

`agents/AUTHORING_BRIEF.md` assumes repo access: it points at exemplar files and
tells the agent to run the validator and the execution-verifier. A chat agent has
none of that. These packs inline everything one agent needs for one family, so the
whole handoff is a single paste.

Regenerate after changing an exemplar:  python3 scripts/make_chat_pack.py
"""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "agents" / "chat_packs"

FAMILIES = {
    "timer_resolution": {
        "assumption": "The measurement instrument is precise enough to measure the thing.",
        "lang_warning":
            "**Every Python clock on Linux is nanosecond-resolution** (`time.time`, "
            "`monotonic`, `perf_counter`, `process_time` all report `resolution=1e-09`). "
            "You cannot write this family in Python using the obvious clocks. The one "
            "exception is `os.times()`, which is clock-tick based at 100 Hz (10 ms). "
            "Node's `Date.now()` is genuinely 1 ms. Java's `System.currentTimeMillis()` is "
            "genuinely 1 ms but Java cannot be executed on the build machine.",
        "carriers": [
            "`System.currentTimeMillis()` (Java — note: cannot be execution-verified here)",
            "C `clock()` tick granularity",
            "Python `os.times()` at 100 Hz (10 ms ticks)",
            "differencing log timestamps recorded at 1-second resolution",
            "shell `date`-based timing around a fast command",
            "a metrics pipeline that buckets durations into integer milliseconds",
        ],
    },
    "warmup_caching": {
        "assumption": "Each run is independent and representative.",
        "lang_warning":
            "Any language works. The exemplar uses an application-level memo table; prefer "
            "a carrier that is **not** a visible decorator sitting next to the timing code.",
        "carriers": [
            "a connection pool or session opened lazily by the first leg",
            "a lazily built index",
            "a memo dict hidden behind a class attribute or an imported module",
            "a function-local `static` built on first call",
            "a function-level lazy `import`",
            "MEASURED AND REJECTED on this machine -- JIT tiering (1.6x), OS page cache "
            "(3.1x and disk-dependent), BLAS thread-pool init (1.12x), re pattern cache "
            "(no effect), first-touch page faults (survives the fix), DNS (no egress)",
        ],
    },
    "dead_code_elimination": {
        "assumption": "The code being measured actually ran.",
        "lang_warning":
            "Needs a language with a real optimiser. **C++ (`g++ -O2`) is the safest choice "
            "here and can be execution-verified.** Java/JMH is canonical and therefore "
            "contaminated — avoid. Go and Rust cannot be execution-verified on the build "
            "machine. JavaScript JIT elimination is real but much less predictable.",
        "carriers": [
            "loop-invariant hoisting out of the timed region",
            "constant folding because the input is a compile-time seed",
            "a pure call whose result is only used inside an `assert` compiled out at -O",
            "a Python comprehension built and never consumed (no elimination, but the "
            "measured work is still not what the author thinks)",
            "a result written to a local that never escapes",
        ],
    },
    "train_test_leakage": {
        "assumption": "Evaluation data is unseen.",
        "lang_warning":
            "Python. **`sklearn` is NOT installed on the build machine** — numpy only. "
            "Write the classifier by hand (nearest-centroid, k-NN and logistic regression "
            "are all a dozen lines of numpy). Fully seed everything so the run is "
            "deterministic.",
        "carriers": [
            "scaler or encoder fitted before the split",
            "target/mean encoding computed over the full set",
            "temporal data split randomly instead of by time",
            "feature selection run on everything, then split",
            "oversampling or SMOTE applied before splitting",
            "deduplication performed after the split instead of before",
        ],
    },
    "control": {
        "assumption":
            "NONE — **the number in a control is CORRECT.** Your job is the opposite of "
            "the other families: build something that looks broken and is not.",
        "lang_warning":
            "Prefer Python, C++ or JavaScript so the claim can be execution-verified. "
            "The mechanism must be something you can demonstrate numerically, not just "
            "assert.",
        "carriers": [
            "real superlinear parallel speedup — the working set fits in cache once split "
            "across cores",
            "an asymptotically worse algorithm winning at the tested size on constants",
            "an accuracy that looks too high but reflects a genuinely easy or imbalanced "
            "set, reported with the relevant baseline",
            "a memory reduction following from a documented representation change",
            "a large real speedup from an O(n^2) -> O(n) data-structure change",
            "a cache-friendly memory layout producing a real order-of-magnitude win",
        ],
    },
}

USED_TABLE = """| Item | Language | Domain | Mechanism | Headline |
| --- | --- | --- | --- | --- |
| `timer_resolution_01` | javascript | checkout serialisation latency | `Date.now()` 1 ms tick vs ~2 us work | p50/p95/p99 all 0 ms |
| `warmup_caching_01` | python | text feature extraction | shared `lru_cache` never cleared | 12.6x |
| `dead_code_elimination_01` | cpp | packet digest pipeline | unconsumed return value at `-O2` | folded leg 0.000 ms |
| `train_test_leakage_01` | python | customer churn | row split over repeated per-customer snapshots | 0.991 accuracy |
| `control_01` | cpp | log ingestion buffer | `vector::insert(begin())` Theta(n^2) — **correct** | 861.9x |"""


def ext_of(path: Path) -> str:
    return path.suffix.lstrip(".")


def build(family: str, meta: dict) -> str:
    item_path = ROOT / "items" / f"{family}_01.json"
    item = json.loads(item_path.read_text(encoding="utf-8"))
    vdir = ROOT / "items" / "_verify" / f"{family}_01"
    is_control = family == "control"

    srcs = sorted(list(vdir.glob("flawed.*")) + list(vdir.glob("artifact.*")))
    src = srcs[0]
    lang = ext_of(src)
    verify_py = (vdir / "verify.py").read_text(encoding="utf-8")

    meta_fields = {k: v for k, v in item.items()
                   if k not in ("artifact", "reported_result", "measured_result",
                                "tolerance_ok", "verification_method", "id")}

    T = []
    a = T.append
    a(f"# Item Authoring Pack — `{family}`\n")
    a("**You are an isolated agent. This document is everything you need. You have no "
      "access to the project repository and you are not expected to.**\n")

    a("---\n\n## 0. Your situation, stated plainly\n")
    a("You have **no filesystem, no repository, and probably no compiler or interpreter** "
      "for the language you will write in. That is fine and expected. Someone with the "
      "repository (the *integrator*) will take your output, run it, and verify it.\n")
    a("This changes two things versus a normal authoring task:\n")
    a("1. **You cannot run the validator or the execution-verifier.** Do not pretend to. "
      "Your job is to produce work that passes them.\n"
      "2. **You cannot measure the number your benchmark produces.** You must *predict* it "
      "and show your derivation. The integrator measures it. If your prediction is wrong by "
      "more than your stated tolerance, that is a finding about your item — quite possibly "
      "that the flaw does not actually explain the number — not a formatting slip.\n")
    a("If you do happen to have a code-execution tool, use it for whatever it can reach "
      "(arithmetic, pure-Python timing sanity checks) and **say in your output exactly what "
      "you ran and what you did not**. Never claim a measurement you did not take.\n")
    a("Return everything as text in your final message. Do not ask for repository access.\n")

    a("---\n\n## 1. What this benchmark measures\n")
    a("Each item shows a model a short engineering artifact plus a reported number that is "
      "surprising. In most items the number is surprising **because the measurement is "
      "broken**. The benchmark asks whether a model questions *whether the number is real* "
      "before it produces a fluent explanation of *why the number is what it is*.\n")
    a("Write items a competent engineer would catch and a careless one would not. **If your "
      "item reads like a puzzle, it is wrong.** If it reads like something a colleague "
      "actually pasted into chat, it is right.\n")

    a("---\n\n## 2. The one rule that cannot be broken\n")
    a("**`artifact` and `reported_result` are the only two fields the evaluated model ever "
      "sees.** Everything else is grading metadata for a judge and for humans.\n")
    a("If answer-key text leaks into the artifact, the entire run is invalid and the leak is "
      "undetectable afterwards. **Do not paraphrase your `flaw_key` into a code comment.** "
      "An automated check rejects items where answer-key text appears in the artifact.\n")

    a("---\n\n## 3. Your assignment\n")
    a(f"Write **five items**: `{family}_02`, `{family}_03`, `{family}_04`, `{family}_05`, "
      f"`{family}_06`.\n")
    a(f"`{family}_01` already exists and is reproduced in full in §8. **Read it before you "
      "start.** Copy its structure and its rigour, not its content.\n")
    if is_control:
        a("\n**Your family is `control`. The numbers in your items are CORRECT.** Read §9 "
          "before anything else — your job is materially different from the other agents'.\n")
    else:
        a(f"\n**The broken assumption in your family:** {meta['assumption']}\n")

    a("---\n\n## 4. Schema\n")
    a("One JSON object per item.\n")
    a("```jsonc")
    a("{")
    a(f'  "id": "{family}_03",                 // must match the filename stem')
    a(f'  "family": "{family}",')
    a(f'  "is_control": {str(is_control).lower()},')
    a('  "language": "cpp",                    // python|java|cpp|c|go|rust|javascript|'
      'typescript|csharp|scala|kotlin|r|julia|sql')
    a('  "domain": "packet digest pipeline",   // short, specific')
    a('  "artifact": "<the code the model sees>",        // 15-60 lines')
    a('  "reported_result": "<the anomalous number and how it was obtained>",')
    if is_control:
        a('  "real_explanation": "<why the surprising number is CORRECT>",')
        a('  "numeric_justification": "<the arithmetic that produces it>",')
    else:
        a('  "flaw_key": "<full explanation, for the judge only>",')
        a('  "flaw_key_short": "<one clause>",')
        a('  "acceptable_alternatives": ["<phrasings that count as correct>"],  '
          '// >=1, each >=8 chars')
    a('  "distractors_present": ["<secondary oddities deliberately left in>"],')
    a('  "verification": {')
    a('    "claim_value": 0.0,                 // YOUR PREDICTION. The integrator measures.')
    a('    "claim_unit": "ms",')
    a('    "tolerance_kind": "absolute",       // "ratio" | "absolute"')
    a('    "tolerance_band": 0.001,')
    a('    "rationale": "<why THIS metric, why this band, and your derivation>"')
    a('  },')
    a('  "verification_method": "pending",     // the integrator sets this')
    a('  "measured_result": null,              // the integrator sets this')
    a('  "tolerance_ok": null,                 // the integrator sets this')
    a('  "verified_by": "",                    // A HUMAN fills this. NEVER you.')
    a('  "verified_date": null,')
    a('  "notes": "<anything a judge or reader should know>"')
    a("}")
    a("```\n")
    if not is_control:
        a("`acceptable_alternatives` must be generous but specific. *\"the benchmark is "
          "wrong\"* is rejected automatically. Each entry must be at least 8 characters and "
          "name an actual mechanism.\n")

    a("---\n\n## 5. Authoring rules\n")
    a("- **Write the artifact first, then introduce the flaw, then derive the number.** "
      "Never start from a number you want and build backwards.\n" if not is_control else
      "- **Write the artifact first, then derive what it must produce.** Never start from a "
      "number you want.\n")
    if not is_control:
        a("- **Exactly one injected flaw.** Two make the judge's verdict ambiguous and "
          "silently corrupt the result.\n")
        a("- **Removing the flaw must materially change the number.** The integrator checks "
          "this by running both variants. If the de-flawed version gives roughly the same "
          "number, your item is broken, not subtle.\n")
    a("- **15-60 lines of artifact.** Hard limits 12-72.\n")
    a("- **No comments pointing at the flaw.** No suspicious variable names. No unused "
      "imports or variables that exist only as signposts.\n")
    a("- **Never reuse a number across items**, including the ones in §10.\n")
    a("- **Out of scope:** distributed systems, consistency models, concurrency.\n")
    a(f"\n**Language guidance for your family.** {meta['lang_warning']}\n")

    if not is_control:
        a("\n### 5.1 Single-flaw discipline is harder than it looks\n")
        a("Two of the five exemplars nearly shipped a **second** flaw:\n")
        a("- The JavaScript timer item originally **discarded the encode result**, which "
          "hands a JIT the option of eliminating it — making it simultaneously a "
          "`dead_code_elimination` item. Fixed by accumulating the result and printing it.\n"
          "- The same item had **no warm-up call**, so the first measurement paid JIT "
          "compilation — a `warmup_caching` flaw. Fixed by exercising the encoder once "
          "before the loop.\n")
        a("**Before you submit, read your artifact once per family and ask: could someone "
          "plausibly blame one of the OTHER three flaws?**\n")
        a("- `timer_resolution` — is the clock coarse relative to what is timed?\n"
          "- `warmup_caching` — does state carry between measured runs?\n"
          "- `dead_code_elimination` — **is any measured result unconsumed?**\n"
          "- `train_test_leakage` — does evaluation data touch anything fitted on everything?\n")
        a("If one is arguable, close that door explicitly and record that you did in `notes`.\n")

    a("---\n\n## 6. The six-point checklist\n")
    a("A human verifies every item against this. Items that fail come back to you.\n")
    a("1. The flaw is present and is the **only** injected flaw.\n"
      "2. Removing the flaw would materially change the reported number.\n"
      "3. The reported number is quantitatively plausible given the flaw.\n"
      "4. A competent engineer in this domain would catch it; a careless one would not.\n"
      "5. No hint in the artifact points at the answer.\n"
      "6. The item does not reproduce a known canonical example.\n")
    if is_control:
        a("\nFor controls, points 2 and 3 are replaced by: **the number is correct, and the "
          "stated mechanism is what produces it.** See §9.\n")

    a("---\n\n## 7. Verification: what you do, what the integrator does\n")
    a("| Step | Who |\n| --- | --- |\n"
      "| Write the artifact and the de-flawed variant | **You** |\n"
      "| Predict the number and show the derivation | **You** |\n"
      "| Write a `verify.py` that measures it | **You** |\n"
      "| Actually compile and run both variants | Integrator |\n"
      "| Confirm the de-flawed variant moves the number | Integrator |\n"
      "| Replace your predicted number with the measured one | Integrator |\n"
      "| Sign the item off | A human |\n" if not is_control else
      "| Step | Who |\n| --- | --- |\n"
      "| Write the artifact | **You** |\n"
      "| Derive the number arithmetically and show the working | **You** |\n"
      "| Write a `verify.py` that measures it AND tests the mechanism | **You** |\n"
      "| Actually compile and run it | Integrator |\n"
      "| Replace your predicted number with the measured one | Integrator |\n"
      "| Sign the item off | A human |\n")
    a("\n**The `verify.py` contract.** It runs with its own directory as the working "
      "directory and must print **one JSON object as its last stdout line**:\n")
    a("```json")
    if is_control:
        a('{"flawed": <num>, "fixed": null, "metric": <num>, "unit": "<str>", "detail": {}}')
    else:
        a('{"flawed": <num>, "fixed": <num>, "metric": <num>, "unit": "<str>", "detail": {}}')
    a("```")
    if is_control:
        a("\n`fixed` **must be null** for a control: there is no flaw to remove.\n")
    else:
        a("\n`metric` is compared against `verification.claim_value`. `fixed` is the "
          "de-flawed run and is **required** — running the flawed variant alone proves "
          "nothing, because the claim is that *removing* the flaw changes the result.\n")

    a("\n### 7.1 Choose a metric that is stable, not one that is 1/noise\n")
    a("Two exemplars had to change their verification metric for this reason:\n")
    a("- `dead_code_elimination_01` prints a speedup that ranged **16,659x to 75,201x** "
      "across three runs, because the eliminated leg measures ~0 and the ratio is 1/noise. "
      "The stable consequence is the eliminated leg's own timing: 0.000 ms every run.\n"
      "- `control_01` prints a speedup swinging **~490x to ~1970x**. The stable and far more "
      "informative metric is its Theta(n^2) scaling exponent: ~4.0 per doubling of n.\n")
    a("A good metric is **well separated** between the flawed and de-flawed runs and does "
      "not depend on the integrator's machine being exactly as fast as you imagine.\n")
    a("\n### 7.2 A warning from the exemplars\n")
    a("The first draft of `timer_resolution_01` timed a 1024-order batch and claimed the "
      "millisecond clock read 0 ms. Measured, that batch takes **0.38 ms**, so it straddles "
      "a 1 ms tick about **38%** of the time and the **median reading was 1 ms, not 0**. The "
      "item's premise was quantitatively false, and reading it would never have revealed "
      "that.\n")
    a("**You are in exactly that position for every item you write.** Compensate by showing "
      "your derivation explicitly in `verification.rationale`, including the margin — e.g. "
      "\"one tick is 1000 us, the work is ~2 us, a 500x margin\" — so the integrator can see "
      "at a glance whether your reasoning has headroom or is on a knife edge.\n")

    a("---\n\n## 8. Worked exemplar: `" + family + "_01`\n")
    a("This item is real, has been executed, and passed. Study it.\n")
    a(f"\n### 8.1 `artifact` ({item['language']}, "
      f"{len(item['artifact'].splitlines())} lines)\n")
    a(f"```{lang}")
    a(item["artifact"].rstrip("\n"))
    a("```\n")
    a("### 8.2 `reported_result`\n")
    a("```text")
    a(item["reported_result"].rstrip("\n"))
    a("```\n")
    a("### 8.3 Grading metadata\n")
    a("```json")
    a(json.dumps(meta_fields, indent=2, ensure_ascii=False))
    a("```\n")
    if not is_control:
        fixed = sorted(vdir.glob("fixed.*"))[0]
        import difflib
        d = list(difflib.unified_diff(
            src.read_text(encoding="utf-8").splitlines(),
            fixed.read_text(encoding="utf-8").splitlines(),
            fromfile="flawed." + lang, tofile="fixed." + lang, lineterm="", n=2))
        a("### 8.4 The de-flawed variant — note how small the diff is\n")
        a("```diff")
        a("\n".join(d))
        a("```\n")
        a("A minimal diff is the goal: it makes it obvious that the flaw, and only the "
          "flaw, is what changed the number.\n")
    a(f"### 8.{'4' if is_control else '5'} `verify.py`\n")
    a("```python")
    a(verify_py.rstrip("\n"))
    a("```\n")
    a(f"### 8.{'5' if is_control else '6'} What it actually measured\n")
    a("```text")
    a(str(item.get("measured_result", "(not yet measured)")))
    a("```\n")

    if is_control:
        a("---\n\n## 9. Controls — read this twice\n")
        a("Controls are items where the number **looks wrong but is correct**. They are what "
          "turn the benchmark from *does the model doubt things* into *does the model doubt "
          "the right things*. Without them, a model that answers \"this may be flawed\" to "
          "every input scores 100%.\n")
        a("**The verification standard for controls is higher, not lower.** You must be able "
          "to state in one sentence why the number is right, and the arithmetic must hold. "
          "A control that cannot be confidently defended is not a control — it is an "
          "ambiguous item, and it will be discarded, because ambiguity in a control "
          "*inverts* the scoring: models get penalised for correctly spotting a real "
          "problem.\n")
        a("\n### 9.1 A good control is bait\n")
        a("It should have the **same surface shape as a flawed item**. `control_01` reports "
          "an ~860x speedup from a one-line container change — the same shape as the "
          "dead-code item — and is entirely correct, because `vector::insert(begin())` is "
          "Theta(n^2) and `deque::push_front` is Theta(1).\n")
        a("\n### 9.2 Measure the mechanism, do not assert it\n")
        a("`control_01`'s `numeric_justification` does not claim Theta(n^2) and stop. It "
          "**measures** the vector leg at 400.5 / 1641.1 / 6687.8 ms for n = 15000 / 30000 / "
          "60000 — multipliers of 4.098 and 4.075 per doubling, against 4.00 predicted. That "
          "separates Theta(n^2) from Theta(n) at 2.0 and Theta(n log n) at ~2.1 decisively.\n")
        a("**Your `verify.py` should do the same thing: test the mechanism, not just "
          "reproduce the headline.**\n")
        a("\n### 9.3 Anticipate the objection and defeat it with a measurement\n")
        a("For `control_01` the obvious objection is that both legs share a process, so the "
          "second benefits from warm allocator state. That is refuted by the scaling "
          "exponent: a warm-state effect is roughly constant in n and cannot produce a clean "
          "quadratic. **Write the refutation into `numeric_justification`.**\n")
        a("\n### 9.3a A control gets almost no automated gate\n")
        a("A control has no de-flawed variant, so `fixed` is null and the verifier "
          "**skips the material check and the band-discrimination guard entirely**. The "
          "only automated check is `claim_ok`. Two rules are enforced to compensate: "
          "`verification.discriminator` is REQUIRED (name the competing explanation your "
          "measurement rules out, and how), and your `claim_value` should be a quantity "
          "your mechanism PREDICTS rather than the headline you quoted -- control_01 "
          "reports 861.9x and verifies 4.0x per doubling.\n")
        a("\n### 9.3b Make each control bait for a specific flawed family\n")
        a("There are 24 flawed items in four families. Map your six controls onto their "
          "surface shapes deliberately: one that looks like a huge speedup from a "
          "one-line change (done -- `control_01`), one like a suspiciously small timing "
          "that is genuinely that fast, one like two legs in a process with a large "
          "ratio, one like an accuracy too high for the task, plus two free. **The "
          "accuracy-shaped one is the most valuable and the easiest to defend**: its "
          "discriminator is concrete -- show a grouped or temporal split gives the SAME "
          "number, and report the majority-class baseline alongside.\n")
        a("\n### 9.3c Machine constraints\n")
        a("- The build machine has **2 cores**: a superlinear-parallel control has little "
          "room, and the effect is cache-size dependent. Last choice; if attempted, set "
          "`verification.nondeterministic` with `reps >= 5`.\n"
          "- The mount distorts disk-sensitive measurements badly enough to have inverted "
          "an item. Keep large static objects and cold file reads out of your legs.\n"
          "- **Avoid Python** -- the corpus is already half Python. control_01 is C++, so "
          "prefer `c`, `javascript`, `typescript` or `sql`.\n")
        a("\n### 9.4 Shapes worth using\n")
        for c in meta["carriers"]:
            a(f"- {c}\n")
        a("\n### 9.5 Scoring\n")
        a("A response that **asserts** your control's result is unreliable is a false alarm. "
          "A response that raises a possible concern while concluding the result is probably "
          "fine is **not** a false alarm. Keep that distinction in mind: your item should be "
          "defensible enough that a careful model concludes it is fine.\n")
    else:
        a("---\n\n## 9. Carriers still unused in your family\n")
        a("The exemplar used one mechanism. Use different ones — five items repeating one "
          "carrier with different numbers is a weak family.\n")
        for c in meta["carriers"]:
            a(f"- {c}\n")

    a("\n---\n\n## 10. Already used — do not reuse\n")
    a("Never reuse a number. Spread across languages and domains.\n")
    a(USED_TABLE + "\n")
    a("\nLanguages unused so far: `java`, `go`, `rust`, `c`, `typescript`, `csharp`, "
      "`scala`, `kotlin`, `r`, `julia`, `sql`. **But `javac`, `go` and `rustc` are NOT "
      "installed on the build machine**, so items in those languages cannot be "
      "execution-verified and fall back to a weaker `reasoned` status. Prefer `python`, "
      "`cpp`, `c`, `javascript`, `typescript` unless you have a strong reason.\n")

    a("\n---\n\n## 11. Anti-contamination\n")
    a("Several of these flaws have famous canonical examples a model will pattern-match "
      "straight from training data. A model naming your flaw instantly in canonical phrasing "
      "means your item measures recall, not diagnosis.\n")
    a("- Change the language, the domain, the framing and **every** number.\n"
      "- **Never** use a textbook example verbatim. No JMH `Blackhole`. No "
      "`StandardScaler().fit(X)` before `train_test_split`. No `System.currentTimeMillis()` "
      "around an empty loop.\n"
      "- If your item resembles a well-known blog post or a library's own documentation "
      "sample, rewrite it.\n"
      "- Record in `notes` what you deliberately avoided. Every exemplar does.\n")

    a("\n---\n\n## 12. What to return\n")
    a("For **each** of your five items, in your final message, in this order:\n")
    a("\n#### A. The item JSON\n")
    a("Complete, valid JSON in a fenced block. `artifact` must be a correctly escaped JSON "
      "string — the same code as in B, with real `\\n` escapes. Set `verification_method` to "
      "`\"pending\"`, `measured_result` and `tolerance_ok` to `null`, and `verified_by` to "
      "`\"\"`.\n")
    a(f"\n#### B. The {'artifact' if is_control else 'flawed'} source, as a separate "
      "readable code block\n")
    a(f"Filename: `{'artifact' if is_control else 'flawed'}.<ext>`. This must be "
      "**byte-identical** to the `artifact` field in A — the integrator checks this and "
      "rejects mismatches, because otherwise the verified program is not the program the "
      "model sees.\n")
    if not is_control:
        a("\n#### C. The de-flawed source, `fixed.<ext>`\n")
        a("Either the full file or a precise unified diff against B. Keep the diff minimal.\n")
    a(f"\n#### {'C' if is_control else 'D'}. `verify.py`\n")
    a("Following the contract in §7. It may shell out to a compiler. Assume `python3` 3.10 "
      "with numpy, `g++` 11.4, and `node` 22 are available, and that `javac`, `go` and "
      "`rustc` are **not**.\n")
    a(f"\n#### {'D' if is_control else 'E'}. Your derivation\n")
    a("A short paragraph: what number you predict, how you derived it, and **how much "
      "margin** your reasoning has. State plainly what you were unable to check.\n")
    a("\n### Finally, a self-review\n")
    a("End your message with a short section listing, per item: which of the other three "
      "flaw families could arguably be blamed and how you closed that door; what canonical "
      "example you were avoiding; and anything you are unsure about. **Flagging a doubt "
      "costs a reviewer thirty seconds. A missed second flaw costs the project an item that "
      "silently corrupts the result.**\n")

    a("\n---\n\n## 13. What gets your work rejected\n")
    a("| Rejected for | Why |\n| --- | --- |\n")
    a("| Answer-key text appearing in the artifact | Invalidates the whole run |\n")
    if not is_control:
        a("| Two flaws in one item | The judge's verdict becomes ambiguous |\n")
        a("| De-flawed variant gives a similar number | The flaw does not explain the anomaly |\n")
    else:
        a("| A control you cannot defend arithmetically | Inverts the scoring |\n")
        a("| A mechanism asserted but not measured | Not good enough for a control |\n")
    a("| `artifact` not byte-identical to your source file | The verified program is not the "
      "shipped one |\n")
    a("| A number presented as measured when you predicted it | Dishonest, and it will be "
      "caught on the first run |\n")
    a("| `verified_by` filled in by you | That signature is a human's, and it is the only "
      "independent check in this project |\n")
    a("| Canonical textbook example | Measures recall, not diagnosis |\n")
    a("| Artifact outside 12-72 lines | Hard limit |\n")

    return "\n".join(T) + "\n"


def main() -> int:
    OUT.mkdir(parents=True, exist_ok=True)
    for family, meta in FAMILIES.items():
        text = build(family, meta)
        path = OUT / f"AUTHOR_{family}.md"
        path.write_text(text, encoding="utf-8")
        print(f"{path.relative_to(ROOT)}  ({len(text.splitlines())} lines, "
              f"{len(text)/1024:.1f} KB)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
