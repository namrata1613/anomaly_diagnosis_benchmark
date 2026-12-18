# Reproducibility

Everything in `report/` is generated from committed evidence. Nothing in it was
typed by hand, and every number can be rebuilt from this repository with no API
keys at all.

## 1. Rebuild the report from committed evidence — no keys, ~5 seconds

All 464 raw model responses and all 392 judge verdicts are committed under
`runs/`, along with a second judge's 175 verdicts for the agreement pass.
They are the primary evidence, and the report is a pure function of them.

```bash
python -m pip install -r requirements.txt
python tasks.py report
```

This regenerates `report/findings.md`, `report/examples.md` and both figures. If
your rebuild differs from the committed copies, the analysis code and the evidence
disagree — that is a bug worth reporting, and it is the check this layout exists to
make possible.

Two judges have verdicts, so the scripts require `--judge` and refuse to pool them
(`tasks.py report` passes the primary). Pooling would count every double-graded
response twice and silently inflate n; the second judge's verdicts are a
cross-check, not extra data. `python scripts/agreement.py --a <judge> --b <judge>`
rebuilds `validation/agreement.md` from the same evidence.

`python tasks.py` lists every target. A `Makefile` with the same targets is included;
`tasks.py` exists because the build machine is Windows and the targets should not
depend on which shell a reviewer has.

## 2. Verify the benchmark items actually behave as claimed — no keys, ~3 minutes

Every item carries a claim: the artifact, run, produces the anomalous number, and a
de-flawed variant of it does not. That claim is checkable.

```bash
python tasks.py verify          # compiles and runs all 30 items
python tasks.py validate        # schema + the authoring gate
python tasks.py check           # validator + 230 tests
```

`verify` compiles and executes each item's `_verify/flawed.*` and `_verify/fixed.*`,
compares the measured value against the `verification` block in the item JSON, and
reports a pass or fail per item.

**Expect some tolerance failures on a machine materially different from the build
machine, and read them as information rather than breakage.** A timing claim measured
on one CPU is not a universal constant; each item records its tolerance and the
reasoning behind it in `verification.rationale`. One flaw family (`timer_resolution`)
is explicitly about clock granularity, so a machine with a different clock is exactly
the case where a legitimate disagreement should surface.

Requires `gcc`/`g++`, `node`, `python3` and `sqlite3` on PATH. Items whose toolchain
is missing are skipped and reported as skipped, not as passes.

## 3. Run the whole pipeline end to end without touching a provider

```bash
python tasks.py run-stub
```

Runs the full harness — prompt rendering, leak guard, rate limiting, caching, record
writing — against a deterministic stub adapter, into `runs-dev/` so stub output can
never be confused with real model output. This exercises every code path except the
HTTP call.

## 4. Reproduce the model calls

```bash
cp .env.example .env     # three values, never committed
python scripts/probe_provider.py       # one call per configured model, confirms wiring
python tasks.py run                    # the subject matrix
python tasks.py judge                  # judging
python tasks.py report
```

Keys live only in `.env`, which is gitignored. `config/models.yaml` is committed and
refers to `${CLOUDFLARE_ACCOUNT_ID}` by name; no credential is ever written into it.

| variable | where it comes from |
| --- | --- |
| `GROQ_API_KEY` | console.groq.com → API Keys |
| `CLOUDFLARE_API_TOKEN` | Cloudflare dashboard → AI → Workers AI → API token |
| `CLOUDFLARE_ACCOUNT_ID` | the hex id in the dashboard URL; part of the API path, not a secret header |

### Both runs are resumable and cached

A cell is complete only when its record says `status: "ok"` **and** its
`prompt_sha256` matches the prompt that would be sent today. So:

- Interrupt either run and re-run it; it continues where it stopped.
- Edit a prompt template or an item's model-visible fields and exactly the affected
  cells are invalidated — nothing else is re-spent.
- Edit grading metadata (an answer key, a distractor list) and **no** subject cell is
  invalidated, because the model never saw those fields. The hash covers only what
  was actually sent.

### Budgets

Free-tier allowances are the binding constraint, and both runs respect caps declared
in `config/models.yaml` rather than discovering them by failing:

```bash
python scripts/run_judge.py --max-calls 100      # hard ceiling on API requests, retries counted
python scripts/run_judge.py --spread             # round-robin over model x condition x family
python scripts/run_judge.py --model <key> --family <name> --condition bare
```

`--spread` matters on a capped budget: judging in file order spends the whole
allowance on whichever model sorts first. Round-robin makes an exhausted budget
degrade into balanced partial coverage instead.

Adding a model — including a paid frontier model — is an entry in
`config/models.yaml`, not a code change. The adapter speaks the OpenAI wire format
and is shared by every provider configured here.

## 5. Determinism, and what is not deterministic

| Deterministic | Not deterministic |
| --- | --- |
| Prompt rendering (hash-pinned) | Model responses — temperature is fixed at 0.7, but providers do not guarantee reproducibility |
| Item validation and the leak guard | Execution-verification timings, which are machine-dependent by nature |
| Metric computation and figures | Judge verdicts, for the same reason as model responses |
| Example selection in `extract_examples.py` — by a printed rule, re-runnable | |

The committed `runs/` tree is what makes the reported numbers reproducible despite
the middle column: anyone can recompute every figure from the exact responses that
produced it.

## 6. Inspecting a single item

```bash
python scripts/show_item.py dead_code_elimination_01          # what the model sees
python scripts/show_item.py dead_code_elimination_01 --key    # + the answer key it never sees
python scripts/show_item.py control_03 --key
```

The separation between those two outputs is enforced three ways: a `PromptInput` type
that structurally cannot carry grading fields, a runtime assertion on the rendered
string, and `tests/test_leak_guard_corpus.py`, which renders all 60 prompts and scans
them for answer-key terms before any run begins.

## 7. Environment

Python 3.10+. Dependencies are in `requirements.txt` and are deliberately few:
`PyYAML` for config, `matplotlib` for the two figures, `pytest` for the suite. No
eval framework, no API SDK — the HTTP calls are `urllib`, so there is no vendor
library version to reconcile.
