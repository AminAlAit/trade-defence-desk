# Card: B-10, the name matcher

One page on the model piece of lane B, as `docs/10_EVALUATION.md` asks ("After the exam",
Cards). The number at the bottom comes from the one B-11 run (#124).

## What it is

| | |
|---|---|
| What it does | Answers one question: is the producer named on the invoice the same legal entity as a company named in the act? It sorts each pair of names into one of four tiers. |
| Model | A random forest (scikit-learn), version `random_forest-v1`, in `models/name_matcher/`. It holds only tree splits over 14 similarity signals, no names. |
| Compared with | A baseline: one `rapidfuzz` spelling score with a threshold, `baseline-rapidfuzz-v1`. |
| Signals | The 14 signals of `docs/examples/04_WHOSE_NAME_IS_IT.md`: spelling scores, the compact name, distinctive and business words, the first word, length. Listed in `models/name_matcher/meta.json`. |
| Training data | OpenSanctions entity pairs (`docs/13_SOURCES.md`), file `pairs-20251209.json.gz`, CC BY-NC 4.0, non-commercial use only. Companies and organisations with Latin-script names only. Read as a stream, never committed. OpenSanctions has few negative pairs, so the stream also makes negatives: random pairs and look-alikes that share the first word. These are labelled by construction, not by a person. |
| How it was chosen | Split by entity, about 80 % train and 20 % validation, so one entity never sits in both. A logistic regression and a random forest were each tuned with Optuna (20 trials, 3-fold average precision). The forest scored higher on validation and was kept. Every run is logged in MLflow. Seed `20261202`. |
| Cut-offs | Set on the validation split, never guessed. Safe threshold: the lowest score where at least 99 % of what the matcher accepts alone is a true match. Low cut-off: keeps 98 % of true matches above it. |
| Tested on | The 301 name test pairs of X-15 (`data/evaluation/name_pairs/`), labelled by lanes A and C. Lane B never labels them. Training never touched them. |

## The four tiers

| Tier | When | What the desk does |
|---|---|---|
| `identical` | the same after cleaning | accepts |
| `very_likely` | score at or above the safe threshold | accepts |
| `uncertain` | between the two cut-offs | asks a person |
| `no_match` | below the low cut-off | finds no company of the act for this name, and says so; if one name in the act looks related, it says that too |

"When in doubt, the matcher asks" (example 04). Related companies in one group count as
different entities: the rate follows the producer named on the invoice.

## Measured so far

- [MEASURED 2026-12-02] On the validation split (47,964 train and 11,903 validation pairs,
  from OpenSanctions plus made negatives):

  | | Baseline | Random forest (kept) |
  |---|---|---|
  | Average precision | 0.937 | 0.977 |
  | Right when deciding alone | 0.991 | 0.990 |
  | Decides alone | 27 % | 32 % |
  | Sent to a person | 57 % | 19 % |
  | True matches lost to `no_match` | 2 % | 2 % |

- [MEASURED 2026-12-02] On the eight pairs of example 04, neither matcher accepts a wrong pair
  alone. The forest scores the look-alike (pair 6) 0.41 and the related entity (pair 7) 0.32;
  the baseline 0.79 and 0.71. Both go to a person.

These are validation numbers on OpenSanctions names, not results. The cut-offs were set on
the same split, so these numbers are better than a fresh test would give.

## Known limits

- **Domain shift.** OpenSanctions names are companies on sanctions lists, not the Chinese
  producers in our acts. B-11 shows how much that costs.
- **Made negatives.** Many "different" pairs in training were made by a rule, not judged by
  a person. Real look-alikes can be harder.
- **Latin script only.** Names in other scripts were left out of training.
- **Names only.** The matcher sees two names, nothing else: no address, no customs number.
  Two related companies with close names can look like one. The related pair of example 04
  goes to a person, but one pair is no guarantee: B-11's `same_group` pairs test this.
- **Non-commercial licence.** The training data is CC BY-NC 4.0. The model may not be used
  commercially as it is.

## Intended use

- Sorting the producer names of the synthetic importer's purchase lines against the company
  names in an act, so a person checks only the unclear ones.
- Not for deciding alone who is the same legal entity as the producer named on the invoice
  when the tier is `uncertain` or `no_match`.
- Not for any real customer data (hard rule 3).

## The number

Filled in after the B-11 run, from the results table (`docs/10_EVALUATION.md`) and
`reports/b11_name_matcher.md`:

```
Name matcher: 99.1 % right when deciding alone, 106 of 107 (baseline 99.1 %, 107 of 108),
95 % interval 94.9 to 99.8 % (baseline the same).
Worst case, left-out pairs accepted alone counted as wrong: 98.1 %, 93.5 to 99.5 %
(baseline 98.2 %, 93.6 to 99.5 %).
Sent to a person: 39.2 % (baseline 60.1 %). True matches found alone: 97.2 % (baseline
98.2 %); with a person: 100 % (baseline 100 %). True matches lost to no_match: 0 of 109
(95 % upper bound 3.3 %; baseline the same).
n = 291 pairs scored, of 301 (A and C agree on 292 pairs; 1 of them both marked unsure).
```

`[MEASURED 2026-12-11]`, the one B-11 run (#124). These are test results, not validation
numbers: the test pairs were not used to set the cut-offs.
