# B-15 Three ways to find the act type

Lane B. Issue #44. A Should item: a study, not a part of the desk. The desk keeps the
title rules (B-05) whatever this study finds, unless the team decides otherwise.

## The question

From an act's title alone, which method gives the act type best?

1. **The title rules** (B-05, `src/trade_defence_desk/triage.py`).
2. **A small trained model:** TF-IDF plus logistic regression (scikit-learn).
3. **A language model without examples:** `openai/gpt-oss-120b` on Groq.

## The written promise

Written on 2026-12-15, before any of the three methods is scored on the exam acts.
`docs/10_EVALUATION.md`, "The written promise (pre-registration)", asks for this. Nothing
below changes after the exam result is seen. A change before it is a new commit that
says why.

### The acts and their types

- **Input, the same for all three:** the act's title, as stored in `data/acts/index.csv`.
  Nothing else: no act text, no date, no CELEX number.
- **Types:** the 14 `ACT_TYPES` of `triage.py`: registration, initiation, provisional,
  definitive, definitive_expiry_review, extension, amendment, correction, repeal,
  termination, undertaking, exemption, safeguard, other. Regulations and decisions only;
  notices are not part of this study.
- **Training set:** the 40 acts of the practice set and their types in
  `data/evaluation/practice/practice_set.csv`. Only the trained model learns, and only
  from these. The title rules' output in `data/acts/triage.csv` is **never** used to
  train: it would teach the model to copy the rules, and it holds the exam acts too.
- **Test set:** the 25 acts of the sealed exam, their types labelled by the owner of
  lane C. The labels stay outside the repository; the command reads them from a path.
  **Changed on 2026-12-16 to 15 acts; see "Changes before the exam result" below.**

### The three methods, fixed now

| Method | Settings |
|---|---|
| Title rules | `triage.triage`, rules version `b05-2026-11-26`, frozen on Fri 27 Nov, unchanged |
| Trained model | `TfidfVectorizer(lowercase=True, ngram_range=(1, 2), token_pattern=r"(?u)\b[a-z][a-z-]+\b", sublinear_tf=True)` then `LogisticRegression(C=10, class_weight="balanced", max_iter=5000, random_state=0)`. Not tuned: 40 acts are too few to tune on and still score honestly. |
| Language model | `openai/gpt-oss-120b` on Groq, temperature 0, no examples. One prompt with the 14 types and a one-line meaning for each, the same for every title. The answer must be one of the 14 types. A call that fails three times counts as a wrong answer. Answers are cached, so a second run asks nothing again. |

### The score

- **The main number: macro-F1.** F1 per act type, averaged with equal weight, over the
  types that appear in the exam labels (`sklearn.metrics.f1_score`, `average="macro"`,
  `labels` = those types, `zero_division=0`). Rare types count as much as common ones.
- **Interval:** 95 % percentile bootstrap over the 25 acts, 2,000 resamples, seed 0.
  Each resample is scored as above, over the types in its own labels.
  With 25 acts the interval will be wide; we report it as it is. (Now 15 acts; see
  "Changes before the exam result" below.)
- **For information:** accuracy; **duty acts read as "other"** (a true provisional,
  definitive or definitive_expiry_review typed "other"), the error that hurts most
  (`docs/10_EVALUATION.md`, "The other two model pieces"); and the confusion table.
- **Before the exam, for information only:** the trained model and the language model
  on the practice set (leave-one-out for the trained model). The title rules were
  written on all stored titles, so their practice score says little.

### Run once

- The exam scoring runs once. The command refuses to run when this report already has
  results, and writes its run id next to them. A second run is allowed only after a
  technical failure, and is logged here.
- **No exam act is named in the repository** (`docs/10_EVALUATION.md`, rule 3). The
  report shows counts and types only. The per-act answers go to a file outside the
  repository, for the failure analysis by lanes B and C.

### Honest limits, known now

- **The rules had a head start.** They were written on Thu 26 Nov while reading all
  stored titles, which include the exam acts, drawn a day later. The two other methods
  never see an exam title before the run.
- **The trained model has very little to learn from:** 40 titles, 10 of the 14 types,
  several with one example only. A type it never saw, it cannot answer.
- **Late:** B-15 was due at M3 (Fri 11 Dec). It runs after the exam, so the exam
  labellers already know the act types well. That does not change the labels.

### Changes before the exam result

- **2026-12-16: the test set is 15 acts, not 25.** The owner of lane C gave act types for
  15 of the 25 exam acts, taken from the exam labels made by reading the acts. The other
  10 could only have been typed from their titles in the time left. All three methods
  read only the title, so labels made from titles would test them against a person
  reading the same titles, and would favour the title rules. We do not use the act types
  in the labelling plan either: they were written when the labelling was planned, not
  by lane C reading the acts. So the test set is the 15 acts with a lane C act type.
  Everything else in the promise stays as written. With 15 acts the intervals will be
  wider still. No exam result had been seen when this was written.

## Before the exam: the practice set

For information only. Run on 2026-12-15 with `tdd study act-type practice`; the language
model was added on 2026-12-16, when the Groq key was there `[MEASURED 2026-12-16]`. Its
answers are cached in `data/model_cache/b15_practice.json`, so the run repeats without a key.

| | title rules | TF-IDF + logistic regression (leave-one-out) | openai/gpt-oss-120b |
|---|---|---|---|
| **macro-F1** | **1.00** | **0.57** | **0.89** |
| 95 % interval | 1.00 to 1.00 | 0.48 to 0.83 | 0.83 to 1.00 |
| acts typed right | 40 of 40 (100 %) | 32 of 40 (80 %) | 37 of 40 (92 %) |
| duty acts read as "other" | 0 of 22 | 0 of 22 | 0 of 22 |

- **The rules are right on all 40**, as expected: they were written while reading these
  titles. This says little about the exam.
- **The trained model's errors** are mostly correction and amendment read as each other
  (3 of 8), and types it saw once or twice (exemption, undertaking, initiation).
- **The language model's three errors are one kind:** a definitive_expiry_review read as
  definitive. The title says both ("imposing a definitive duty ... following an expiry
  review"), and the prompt's one-line meanings do not settle which wins. It saw no
  example, as the promise says. One call failed once and worked on the second try.
- **The interval sits mostly above the number.** Types with one act often drop out of a
  resample, and the score of the rest is higher. With so few acts per type, the
  percentile bootstrap does this. We keep the method we wrote down and say so.

## Results

Run `33f64f7b2434` on 2026-12-16 16:07 UTC, once, on the 15 exam acts. Rules version `b05-2026-11-26`, prompt version `161136426aac`. Act types in the labels: 6.

| | title rules | TF-IDF + logistic regression | openai/gpt-oss-120b |
|---|---|---|---|
| **macro-F1** | **1.00** | **0.78** | **0.61** |
| 95 % interval | 1.00 to 1.00 | 0.56 to 1.00 | 0.38 to 0.78 |
| acts typed right | 15 of 15 (100 %) | 13 of 15 (87 %) | 11 of 15 (73 %) |
| duty acts read as "other" | 0 of 12 | 0 of 12 | 0 of 12 |

### What it says

Written after the run, about the numbers above; the numbers themselves are as the command
wrote them.

- **The title rules typed all 15 right, but they had a head start.** They were written
  while reading all stored titles, the exam titles among them (see "Honest limits"). Their
  score does not show that they are better.
- **The two models swapped places against the practice set** (there: trained model 0.57,
  language model 0.89). With 15 acts their intervals overlap widely (0.56 to 1.00 against
  0.38 to 0.78), so this test cannot say which of the two is better.
- **The language model repeats one error:** definitive_expiry_review read as definitive,
  3 times, as on the practice set. The titles say both ("imposing a definitive duty ...
  following an expiry review"), and the prompt's one-line meanings do not say which wins.
  A next prompt version would say it; this run keeps the prompt that was promised.
- **Both models read one correction as provisional.**
- **No method read a duty act as "other"**, the error that hurts most.
- **The desk keeps the title rules**, as the promise said. B-15 adds no reason to change
  them, and no proof that they would hold on titles they were not written on.

### Wrong answers, as type pairs

**title rules**

No wrong answers.

**TF-IDF + logistic regression**

| true type | answered | acts |
|---|---|---|
| correction | provisional | 1 |
| definitive_expiry_review | amendment | 1 |

**openai/gpt-oss-120b**

| true type | answered | acts |
|---|---|---|
| correction | provisional | 1 |
| definitive_expiry_review | definitive | 3 |
