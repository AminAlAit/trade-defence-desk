# B-11 Name matcher evaluation

Run on 2026-12-11 by `trade_defence_desk.name_matcher_eval`, once.
The scoring rule is in the module text, written before the run.

## The test pairs

- 301 pairs, labelled by lanes A and C (X-15).
- The two labellers wrote the same word on 97.0 % of the pairs.
- Scored: 291 pairs where both agree (109 same, 182 different).
- Not scored: 9 pairs where they disagree, 1 pairs both marked unsure.

## Results

| | baseline-rapidfuzz-v1 | random_forest-v1 |
|---|---|---|
| right when deciding alone | 107 of 108 (99.1 %) | 106 of 107 (99.1 %) |
| 95 % interval | 94.9 % to 99.8 % | 94.9 % to 99.8 % |
| worst case: left-out pairs accepted alone count as wrong | 107 of 109 (98.2 %), 93.6 % to 99.5 % | 106 of 108 (98.1 %), 93.5 % to 99.5 % |
| decides alone | 108 of 291 (37.1 %) | 107 of 291 (36.8 %) |
| sent to a person | 175 of 291 (60.1 %) | 114 of 291 (39.2 %) |
| true matches found alone | 107 of 109 (98.2 %) | 106 of 109 (97.2 %) |
| true matches found, with a person | 109 of 109 (100.0 %) | 109 of 109 (100.0 %) |
| **true matches lost to no match** | 0 of 109 (0.0 %) | 0 of 109 (0.0 %) |
| different entities accepted alone | 1 | 1 |

## Tiers

| tier | baseline-rapidfuzz-v1 | random_forest-v1 |
|---|---|---|
| identical | 98 | 98 |
| very_likely | 10 | 9 |
| uncertain | 175 | 114 |
| no_match | 8 | 70 |

## The errors, for the failure analysis

### baseline-rapidfuzz-v1: true matches lost to no match (0)


### baseline-rapidfuzz-v1: different entities accepted alone (1)

By how the pair was built: same_group 1

- NP101 (very_likely): Fusong Jinqiu Wooden Product Co., Ltd. / Fusong Qianqiu Wooden Product Co., Ltd.

### random_forest-v1: true matches lost to no match (0)


### random_forest-v1: different entities accepted alone (1)

By how the pair was built: same_group 1

- NP008 (very_likely): Jushi Group Chengdu Co., Ltd. / Jushi Group Co., Ltd.

