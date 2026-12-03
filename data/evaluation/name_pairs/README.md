# Name test pairs (X-15)

301 pairs of company names, to test the name matcher (B-10, B-11).
Lane B built them. **Lanes A and C label them, by Tue 1 Dec.** Lane B never labels them.

Made by `uv run python -m trade_defence_desk.name_pairs` on 2026-11-30, seed 20261130.

## The files

| File | What it holds | Who opens it |
|---|---|---|
| `pairs.csv` | `pair_id`, `name_a`, `name_b` | the labellers |
| `labels_template.csv` | an empty label sheet | each labeller copies it |
| `build.csv` | how each pair was built, and its source acts | **not the labellers**, until both are done |

## How to label

1. Copy `labels_template.csv` to `labels_lane_a.csv` or `labels_lane_c.csv`.
2. For each pair, write one label:
   - `same`: the same legal entity, only spelled differently.
   - `different`: two different legal entities. Related companies in one group are
     `different` too. The rate follows the producer named on the invoice, and the law
     gives related entities no claim to it (2026/2393, paragraph 155 of the reasons; see `docs/examples/04_WHOSE_NAME_IS_IT.md`).
   - `unsure`: you cannot tell from the two names alone. Say why in `note`.
3. Label alone. Do not compare with the other labeller until both are done.
4. Do not open `build.csv` while labelling.

About 300 pairs at a few seconds each: plan one hour `[EST]`.

## Where the names come from

- Real names: the company columns of the duty tables in the stored acts. Acts in the
  sealed exam are skipped.
- Some names are `[INVENTED]`: spelling variants and sister companies made from a real
  name. `build.csv` marks their source as `INVENTED`. They stand for what an invoice might
  say. No real invoice was used.

## Mix of pairs

| Kind | Pairs | What it tests |
|---|---|---|
| spelling_real | 11 | one name spelled two ways in real acts |
| spelling_made | 100 | a real name and an invoice-style spelling `[INVENTED]` |
| lookalike | 80 | two different producers, same place, close spelling |
| same_group | 40 | two related entities from one grouped cell |
| related_made | 35 | a real name and a made sister company `[INVENTED]` |
| unrelated | 35 | two names with nothing in common |

The kind says how a pair was built. It is not the answer. The labels are the answer.
