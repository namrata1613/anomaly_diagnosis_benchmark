# Anomaly -> Assumption Diagnosis Eval

Does a model ask whether the number is real before explaining why the number
is what it is?

**Start with [`SUBMISSION.md`](SUBMISSION.md)** (what this is and what it found),
then [`REPRODUCIBILITY.md`](REPRODUCIBILITY.md) to rebuild every number without keys.
**The full write-up is [`report/README.md`](report/README.md)** — problem
statement, niche, grading criteria, the controls, the judgment calls and the
limitations. Numbers are in [`report/findings.md`](report/findings.md), verbatim
examples in [`report/examples.md`](report/examples.md); both are generated, not
hand-written. This file is build and operation notes.

## Quick start

**No `make` on Windows?** `python tasks.py <target>` runs the same thing everywhere.
`python tasks.py` on its own lists the targets.

```bash
make install                  # or: python tasks.py install
make check                    # or: python tasks.py check

cp .env.example .env          # then fill in the three values
make run-stub                 # end-to-end on the stub adapter, no keys needed
```

### Keys

Three values, all in `.env` (gitignored). Both `scripts/probe_provider.py` and
`scripts/run_harness.py` load it automatically; a variable set in your shell wins.

| variable | where it comes from |
| --- | --- |
| `GROQ_API_KEY` | console.groq.com -> API Keys |
| `CLOUDFLARE_API_TOKEN` | Cloudflare dashboard -> AI -> Workers AI -> API token |
| `CLOUDFLARE_ACCOUNT_ID` | the hex id in your Cloudflare dashboard URL; it is part of the API URL path, not a secret header |

## Layout

| Path | What |
| --- | --- |
| `BUILD_LOG.md` | **Living context** — findings, concerns, assumptions. Read first when resuming |
| `PLAN.md` | Build plan, design decisions, task list with kill switches |
| `T6_VERIFICATION_GUIDE.md` | Human item-verification protocol; what can and cannot be delegated |
| `agents/` | Self-contained briefs for isolated agents, and their returned outputs |
| `items/` | Benchmark items, one JSON each, + `verification_log.csv` |
| `config/models.yaml` | Model registry. Adding a model is config, never code |
| `config/prompts/` | The two frozen prompt templates |
| `src/schema.py` | Item schema + validator (the authoring contract) |
| `src/prompts.py` | Rendering + the three-layer leak guard |
| `scripts/validate_items.py` | The gate. Agents run this before returning work |
| `runs/` | Raw model outputs and judge verdicts, committed as evidence |
| `report/` | The write-up: `README.md`, generated `findings.md` and `examples.md`, `figures/`, `VIDEO_SCRIPT.md` |
| `REPRODUCIBILITY.md` | Rebuild every number from committed evidence, no keys needed |
| `validation/` | Human-validation protocol and sampling plan |

## Two rules that are not negotiable

1. **`artifact` and `reported_result` are the only fields an evaluated model
   ever sees.** Everything else is grading metadata. Three layers enforce
   this (`src/prompts.py`); a leak invalidates the entire run.
2. **No item enters a run without a human sign-off.** `verified_by` must be
   set. The harness refuses anything else — agent-authored *and* agent-verified
   is the circularity this benchmark exists to avoid.
