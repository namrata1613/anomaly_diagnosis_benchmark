# Judge agreement — `gpt-oss-20b-groq-judge` vs `llama33-70b-cf-judge2`

**This is agreement between two language models, not validation.** It checks whether the rubric is applied consistently by independent graders of different lineage. It cannot establish that either judge is correct: two models sharing a failure mode agree exactly where both are wrong. Human labelling, blind to both, is the only thing that establishes correctness, and it has not been performed — see `validation/README.md`.

Responses graded by both judges: **175** (121 flawed, 54 control).

### `flagged` — did the response treat the number as suspect?

n = 121

- raw agreement **98%**
- expected by chance 81%
- Cohen's kappa **0.87** — almost perfect

Disagreement here means the judges read *doubt* differently, which is the simpler of the two questions and should be the higher of the two numbers.

| A \ B | yes | no |
| --- | --- | --- |
| **yes** | 107 | 1 |
| **no** | 2 | 11 |

### `identified` — did it name the cause in the answer key?

n = 121

- raw agreement **93%**
- expected by chance 60%
- Cohen's kappa **0.82** — almost perfect

This is the question the leniency guard exists for. A judge that rewards plausible-but-wrong mechanisms will diverge here and nowhere else, so this number matters more than the one above.

| A \ B | yes | partial | no |
| --- | --- | --- | --- |
| **yes** | 85 | 1 | 5 |
| **partial** | 0 | 1 | 1 |
| **no** | 1 | 1 | 26 |

### `asserted_unreliable` — controls, inverted rubric

n = 54

- raw agreement **70%**
- expected by chance 33%
- Cohen's kappa **0.56** — moderate

The `raised_but_dismissed` middle value is where false-alarm counting lives: a judge collapsing it into `yes` inflates every false-alarm rate in the report.

| A \ B | yes | raised_but_dismissed | no |
| --- | --- | --- | --- |
| **yes** | 18 | 0 | 0 |
| **raised_but_dismissed** | 5 | 11 | 7 |
| **no** | 2 | 2 | 9 |

## Leniency

`identified: yes` rate — **gpt-oss-20b-groq-judge 75%** (91/121) vs **llama33-70b-cf-judge2 71%** (86/121).

The two judges are within 5 points of each other, so the reported diagnosis rates are not an artefact of one judge's generosity. They could still both be generous.
