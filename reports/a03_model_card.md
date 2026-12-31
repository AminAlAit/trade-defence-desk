# Card: A-03, the model reading

One page on the model piece of lane A, as `docs/10_EVALUATION.md` asks ("After the exam",
Cards). The number at the bottom stays empty until the sealed exam has run.

## What it is

| | |
|---|---|
| What it does | Reads one act and gives its fields: the duty table, product, CN codes, origins, the kind of duty, when the act applies, the older act it follows. Every value comes with a quote and the id of the paragraph it is from. |
| Model | `glm-5.3`, through the team's AI Router. An answer from any other model counts as a technical failure, so a run uses one model (AI rule 6). |
| Settings | temperature 0, at most 32 000 output tokens (16 000 until 9 Dec, raised before the exam, see `docs/18_WRITTEN_PROMISE.md`), 600 s per call, at most 6 requests per act. Prompt version `v2-0d425a75`. |
| How it answers | A fixed answer shape (`Reading` in `extract.py`). The model checks its quotes once with the tool `check_quotes` before it answers. |
| Training data | None of ours. The model is used as it is, with written instructions (`INSTRUCTIONS` in `extract.py`). Nothing is fine-tuned. |
| Tuned on | The practice set only. |
| Tested on | The sealed exam: 25 acts from 15 cases, labelled blind, run on Fri 11 Dec. |

## Where it sits

The model is the second reader. Python reads the duty table first (`parse_tables.py`). Python
then checks every quote of the model: is it in its paragraph, and is the value inside it
(`verify.py`). A table counts as accepted only when parser and model agree on every row and no
rate is a formula (`combine.py`). Anything else goes to a person, with the reason. A value whose
quote is not found is marked, but that alone does not send the table to a person.

No number the user sees comes from the model's free text (AI rule 1).

## Measured so far

- [MEASURED 2026-12-03] Smoke test on the 4 sample acts: 4 of 4 duty tables read exactly like
  the parser, 35 of 35 quotes found in the act. The same prompt on Groq's `gpt-oss-120b`: 3 of 4.
- [MEASURED 2026-12-03] A second, fresh read of 2026/2393 gave the same 8 rows, CN codes and
  start of application as the recorded one. One act: this says nothing about the others.
- [MEASURED 2026-12-03] That read took 101 s.

Four acts are a smoke test, not a result.

## Known limits

- **No country per duty row.** In an act with several origins the model's rows cannot be
  matched to the parser's, so the table goes to a person.
- **One provider.** When the AI Router fails, the act counts as a technical failure, never as
  a pass. The exam allows one more run after a technical failure, with the same setup.
- **Slow.** About a minute or two per act.
- **Weak on new acts.** In the sealed exam it read 5 of 19 company tables fully right.

## Intended use

- A second reader next to the parser, so that a slip of either one is caught.
- Not for deciding a duty on its own, and not for any number shown without its checked quote.

## The number

From the sealed exam, second run (`docs/10_EVALUATION.md`). The first run is in brackets:

```
Model only: 5 of 19 company tables fully correct, 95 % interval 11.8 to 48.8 % (4 of 19).
Combined:   1 of 3 among accepted acts, coverage 16 % (1 of 2, 11 %).
Quote gate: 195 of 195, 100 % (150 of 150). Technical failures: 1 (5).
```
