# Failure analysis: template

Each lane copies this file to `reports/<lane>_failures.md`, for example `a_failures.md`, and
fills it after the sealed exam (`docs/10_EVALUATION.md`, "After the exam").

## The rules

- 5 to 10 **real** failures, from the exam run or the practice set. Say which.
- Each one shows input, output, truth, cause, and the fix or why there is none.
- Take at least one failure that was **accepted wrong**, if there is one. Those matter most.
- A fix made after the run is marked "after the exam" and is not scored again.
- Never change a label to make a failure go away. If the label was wrong, say so here.

## Summary

| # | Act | Field | Caught or accepted wrong | Cause, in a few words | Fixed after the exam |
|---|---|---|---|---|---|
| 1 | | | | | |

## Failure 1: one line on what went wrong

| | |
|---|---|
| Act | CELEX and the paragraph id, like `32026R2393`, `art_1.2` |
| Set | exam or practice |
| Input | the words of the act, quoted |
| Output | what the system gave: parser, model, combined |
| Truth | what the label says, and which lane labelled it |
| Caught? | sent to a person (with which reason), or accepted wrong |
| Cause | why it happened |
| Fix | the fix, marked "after the exam", or why there is none |
