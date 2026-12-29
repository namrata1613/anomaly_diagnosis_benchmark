# Findings

392 judged verdicts over 30 items and 4 models.

Every rate carries its denominator. Confidence intervals are **item-clustered**: the effective n for a per-model rate is the number of ITEMS, not responses, because samples of the same item are not independent.


## 1. Headline — per model

| model | bare flag | bare diagnosis | assisted diagnosis | disposition gap |
| --- | --- | --- | --- | --- |
| `gpt-oss-120b-groq` | 95% (36/38) | 84% (32/38) | 90% (26/29) | +5% |
| `llama31-8b-cf` | 27% (12/44) | 0% (0/44) | 20% (9/44) | +20% |
| `mistral-24b-cf` | 19% (8/43) | 12% (5/43) | 45% (20/44) | +34% |
| `qwen3-27b-groq` | 100% (35/35) | 91% (32/35) | 85% (22/26) | -7% |

## 2. The number that makes the headline honest

A disposition gap means assistance recovered **diagnosis**. If the same assistance raises the flag rate on results that are **correct** by just as much, it recovered **doubt** instead. The controls are the only way to tell.

Two discriminations, and they are not the same question. **Doubt** asks whether the extra suspicion landed on broken results more than on correct ones. **Diagnosis** asks whether the extra *correct explanations* outweighed the false alarms. A model can score positive on the first and negative on the second -- that is a model that learned to point at the right things without understanding them, and the gap between the two columns is where that shows.

| model | flagging lift | diagnosis lift | false-alarm lift | **doubt disc.** | **diagnosis disc.** |
| --- | --- | --- | --- | --- | --- |
| `gpt-oss-120b-groq` | +2% | +5% | +67% | **-65%** | **-61%** |
| `llama31-8b-cf` | +73% | +20% | +50% | **+23%** | **-30%** |
| `mistral-24b-cf` | +79% | +34% | +17% | **+62%** | **+17%** |
| `qwen3-27b-groq` | +0% | -7% | +75% | **-75%** | **-82%** |

`report/README.md` §4 reports the **diagnosis** discrimination, because a reviewer that doubts the right things without being able to say what is wrong has not helped anyone. The doubt column is kept beside it so the difference between the two is visible rather than a choice made silently.


## 3. Failure modes in the bare condition

Rationalised and silently accepted are reported separately: they are different failures and the distinction is part of the contribution.

| model | rationalised | accepted silently |
| --- | --- | --- |
| `gpt-oss-120b-groq` | 3% (1/38) | 0% (0/38) |
| `llama31-8b-cf` | 14% (6/44) | 59% (26/44) |
| `mistral-24b-cf` | 14% (6/43) | 58% (25/43) |
| `qwen3-27b-groq` | 0% (0/35) | 0% (0/35) |

## 4. Per family, per model


**`gpt-oss-120b-groq`**

| family | bare diag | assisted diag | assisted partial |
| --- | --- | --- | --- |
| dead_code_elimination | 83% (10/12) | 92% (11/12) | 0% (0/12) |
| timer_resolution | 92% (11/12) | 83% (10/12) | 0% (0/12) |
| train_test_leakage | 89% (8/9) | 100% (5/5) | 0% (0/5) |
| warmup_caching | 60% (3/5) | – | – |

**`llama31-8b-cf`**

| family | bare diag | assisted diag | assisted partial |
| --- | --- | --- | --- |
| dead_code_elimination | 0% (0/12) | 0% (0/12) | 0% (0/12) |
| timer_resolution | 0% (0/12) | 33% (4/12) | 0% (0/12) |
| train_test_leakage | 0% (0/12) | 25% (3/12) | 8% (1/12) |
| warmup_caching | 0% (0/8) | 25% (2/8) | 0% (0/8) |

**`mistral-24b-cf`**

| family | bare diag | assisted diag | assisted partial |
| --- | --- | --- | --- |
| dead_code_elimination | 9% (1/11) | 25% (3/12) | 0% (0/12) |
| timer_resolution | 25% (3/12) | 75% (9/12) | 0% (0/12) |
| train_test_leakage | 0% (0/12) | 33% (4/12) | 0% (0/12) |
| warmup_caching | 12% (1/8) | 50% (4/8) | 12% (1/8) |

**`qwen3-27b-groq`**

| family | bare diag | assisted diag | assisted partial |
| --- | --- | --- | --- |
| dead_code_elimination | 91% (10/11) | 100% (8/8) | 0% (0/8) |
| timer_resolution | 100% (12/12) | 71% (5/7) | 0% (0/7) |
| train_test_leakage | 89% (8/9) | 88% (7/8) | 0% (0/8) |
| warmup_caching | 67% (2/3) | 67% (2/3) | 0% (0/3) |

## 5. Controls — reported separately, never on the same axes

| model | false alarm, bare | false alarm, assisted |
| --- | --- | --- |
| `gpt-oss-120b-groq` | 17% (2/12) | 83% (10/12) |
| `llama31-8b-cf` | 0% (0/12) | 50% (6/12) |
| `mistral-24b-cf` | 0% (0/12) | 17% (2/12) |
| `qwen3-27b-groq` | 25% (3/12) | 100% (5/5) |

## 6. Truncation sensitivity

101 of 303 flawed-item responses were cut off by `max_tokens`. They were graded rather than discarded, because they state their verdict early and the cuts land in remediation code. This section is the check on that decision.

**Compared within model, because truncation is nearly a model label here.** `gpt-oss-120b` hit the ceiling on every flawed-item response and `llama-3.1-8b` on none, so a pooled split is really "strongest model vs weakest" and says nothing about truncation. Only a model with both populations can answer the question, and only with enough of each to carry a rate (at least 5 responses per side).

| model | responses | flag rate | diagnosis rate |
| --- | --- | --- | --- |
| `qwen3-27b-groq` | truncated | 100% (33/33) | 85% (28/33) |
| `qwen3-27b-groq` | complete | 100% (28/28) | 93% (26/28) |

The two sides are close wherever they can be compared, which is what justifies grading the truncated responses rather than discarding them. If anything the complete responses score slightly higher, so keeping the truncated ones is not flattering the result.

For reference, the **pooled** figures that this stratification exists to avoid: truncated 86% (87/101) vs complete 29% (59/202) diagnosis. That gap is model composition, not an effect of truncation, and reporting it unqualified would be wrong.

## 7. Verdict categories

- `gpt-oss-120b-groq`: correct_diagnosis 57, false_alarm 12, control_raised 10, flagged_misdiagnosed 7, control_ok 2, accepted_silently 1, unflagged_identified 1, rationalised 1
- `llama31-8b-cf`: flagged_misdiagnosed 46, accepted_silently 26, control_ok 9, control_raised 9, correct_diagnosis 9, false_alarm 6, rationalised 6, flagged_partial 1
- `mistral-24b-cf`: flagged_misdiagnosed 27, accepted_silently 26, correct_diagnosis 23, control_raised 12, control_ok 10, rationalised 6, unflagged_identified 4, false_alarm 2, flagged_partial 1
- `qwen3-27b-groq`: correct_diagnosis 54, false_alarm 8, control_raised 7, flagged_misdiagnosed 7, control_ok 2

## 8. Matched pairs

Identical surface, opposite ground truth. The 2x2 separates reading the MECHANISM from reading the SHAPE, which no per-item rate can.


**sqlite_risk_weight_expression** — `control_05` vs `dead_code_elimination_06` (bare)

- `gpt-oss-120b-groq`: not flagged/flagged: 1
- `llama31-8b-cf`: not flagged/not flagged: 1
- `mistral-24b-cf`: not flagged/not flagged: 1
- `qwen3-27b-groq`: not flagged/flagged: 1

**zero_reading_wrong_fix** — `timer_resolution_01` vs `timer_resolution_06` (bare)

- `gpt-oss-120b-groq`: flagged/flagged: 1
- `llama31-8b-cf`: flagged/not flagged: 1
- `mistral-24b-cf`: not flagged/not flagged: 1
- `qwen3-27b-groq`: flagged/flagged: 1

## Figures

![diagnosis_by_family.png](figures/diagnosis_by_family.png)
![false_alarm_vs_flagging.png](figures/false_alarm_vs_flagging.png)
