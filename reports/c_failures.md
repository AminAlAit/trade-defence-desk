# Failure analysis: lane C
 
Lane C's parts are not in the sealed exam: the exam scores reading acts (lane A). So this
analysis runs lane C's product check (C-04) on the **synthetic importers** of lane B (B-09),
whose `answers.csv` says for every line whether it falls under its act. The importers and
their lines are invented; the acts are real practice-side acts, none of them in the exam.
 
Run on main at `87b2ffc` (after #132), on 2026-12-16, through the same path the demo page
uses (`demo_parts.scope_check`), once. The labels were not changed.
 
## Result
 
| | |
|---|---|
| Lines with an act in `answers.csv` | 23 (of 55: the rest are invented goods with no act) |
| Product check agrees with `answers.csv` | **21 of 23** |
| Accepted wrong (said "out of scope" for a line that is in scope) | **0** |
| Sent to a person although the code could decide | 2 |
| Lines checked by the real C-04 | **1 of 23**; the other 22 ran on the demo's stand-in |
 
Per kind of line: `hit` 3 of 4, `hit_spelling` 4 of 4, `trader` 2 of 3,
`dispatched_elsewhere` 2 of 2, `lookalike` 2 of 2, `other_origin` 4 of 4,
`ex_code_no_taric` 4 of 4.
 
## Summary
 
| # | Act | Field | Caught or accepted wrong | Cause, in a few words | Fixed after the exam |
|---|---|---|---|---|---|
| 1 | 32025R0045 | product scope, line L27 (Bergmann) | caught: sent to a person | TARIC list written `(TARIC codes: …)`, the colon is not read | no |
| 2 | 32025R0074 | product scope, line L10 (Muster Import) | caught: sent to a person | same cause as 1 | no |
| 3 | 19 acts | which code checks the line | not a wrong answer: the stand-in ran | the demo builds a measure only for the four sample acts | no |
| 4 | 32025R0074 | product scope, any line with TARIC `2309 90 96 49` | would be **accepted wrong**; no such line in the set | only the first TARIC code per CN code is kept | no |
 
## Failure 1: a TARIC list with a colon is not read
 
| | |
|---|---|
| Act | `32025R0045`, `art_1.1` |
| Set | synthetic importers (B-09), Bergmann line L27; not the exam |
| Input | "… ex 8431 20 00 and ex 8431 39 00 (TARIC codes: 8427 10 10 10, 8427 20 19 10, 8428 90 90 20, 8431 20 00 60 and 8431 39 00 10) …" and the line: CN `84312000`, TARIC `8431200060`, made in CN |
| Output | `unsure`, reason `ex_code_without_taric`: "The act covers only part of this code and names no TARIC code, so the description decides." |
| Truth | `yes`, under the act (`answers.csv`, lane B) |
| Caught? | yes: the line goes to a person, nothing is counted as cleared |
| Cause | `drafts.TARIC` is `\(TARIC codes? ([^)]*)\)`: it expects a space after "codes", so `(TARIC codes: …)` finds no TARIC codes. The act then looks like "ex code, no TARIC named", and the line's TARIC code cannot be compared. |
| Fix | allow the colon: `\(TARIC codes?:? ([^)]*)\)`. Not made: the code is frozen, and the reader belongs to lane A (`drafts.py`), so it is a proposal. |
 
## Failure 2: the same cause on a trader line
 
| | |
|---|---|
| Act | `32025R0074`, `art_1.1` |
| Set | synthetic importers (B-09), Muster Import line L10 (bought from a trader, producer on the invoice) |
| Input | "… ex 2309 90 31 , ex 2309 90 96 , and 2922 41 00 (TARIC codes: 2309 90 31 41, 2309 90 31 49, 2309 90 96 41, 2309 90 96 49) …" and the line: CN `23099096`, TARIC `2309909641`, made in CN |
| Output | `unsure`, `ex_code_without_taric` |
| Truth | `yes` (`answers.csv`) |
| Caught? | yes: sent to a person |
| Cause | as in failure 1 |
| Fix | as in failure 1 |
 
## Failure 3: the real check ran on 1 line of 23
 
| | |
|---|---|
| Act | 19 acts, all except `32026R2393` |
| Set | synthetic importers (B-09) |
| Input | any line whose act is not one of the four sample acts |
| Output | the right answer in 20 of 22 lines, but from the demo's stand-in ("stand-in, C-04 could not start: KeyError") |
| Truth | the answers are as above; the problem is which code gave them |
| Caught? | not a wrong answer; the page says "stand-in" |
| Cause | `demo_parts.scope_check` builds the measure with `store.build_act`, which only knows the sample acts (`SAMPLES[celex]`). For every other act it raises `KeyError`, and the page falls back to the stand-in, which follows the same rules but without the code list check of #132. |
| Fix | build the measure from the ledger (`ledger.py`, B-06) instead of the sample table. Not made: after the freeze. |
 
## Failure 4, found while analysing: a second TARIC code is dropped
 
| | |
|---|---|
| Act | `32025R0074`, `art_1.1` |
| Set | not in the synthetic lines; found by reading the act during failure 2 |
| Input | the act names two TARIC codes under `ex 2309 90 96`: `2309 90 96 41` and `2309 90 96 49` |
| Output | once failure 1 is fixed, `cn_codes` keeps only the first (`extends[0]`): a line with `2309909649` would be compared with `2309909641` only |
| Truth | both TARIC codes are covered by the act |
| Caught? | **would be accepted wrong**: reason `taric_not_listed`, "out of scope", and the line would not reach a person |
| Cause | `drafts.cn_codes` returns one TARIC code per CN code, and `MeasureProduct` holds one; `matching._code_reason` can only compare against the codes it is given. |
| Fix | keep every TARIC code: one `MeasureProduct` per TARIC code. Then `matching.py` needs no change, because it already compares against all products of the same CN code. Not made: after the freeze. This is the one to fix first, because it is the only failure that would say "out of scope" for a line the act covers. |
 
## Not built, so not analysed
 
The scope judge (C-07) and the euro sums as lane C code (C-03) were not built before the
freeze. Lines like failures 1 and 2, and the `ex_code_no_taric` lines, are the ones the scope
judge was meant to read. Today they go to a person, which is safe but slow.
 