# 18 The written promise (pre-registration)

**Status: draft, not agreed yet.** Lane A wrote it. Lanes B and C read it and agree before
it is committed, at the latest with the tag `holdout-freeze` on Thu 10 Dec. After that,
nothing below changes without a line in "Changes after the commit".

This page says how the sealed exam will be scored, before anyone sees an exam result. The
rules come from [10_EVALUATION.md](10_EVALUATION.md). The scoring code is
`src/trade_defence_desk/evaluate.py`; the commit that holds this page holds that code.

## Step 1: the numbers and the code (written Fri 4 Dec)

### The main number

**Table accuracy.** An act counts as correct when the rows the system accepted on its own
are exactly the hand-written table: no row missing, no row extra, every row right.

- A row is the TARIC additional code, the rate and the company names together; the names
  of a grouped cell count as a set, in any order. A row without a code (a rate for the
  whole country) is matched by its kind, its rate and its names. So is a row for
  all other companies: an act with several countries gives each country its own 8999 row,
  and a label can hold a code only once.
- Rates are compared as numbers: "39,8" and "39.8" are the same. A rate that is not a plain
  percentage is compared as text.
- Names are compared as written, except for upper and lower case, spaces, curly or
  straight quote marks, a full stop at the end and "the" at the start.
- The act counts only if its label has at least one row with a TARIC additional code.
  This count is **n**, and every number says its n.
- An act the parser cannot read counts as **wrong**, not as missing. An act the model gives
  no answer for counts as wrong for the model, and goes to a person in the combined system.

**The bar:** at least 90 % for the combined system, among the acts it accepted. That count
is **n accepted**; it is never more than n, and both are reported.

**Coverage** is always reported next to it: the share of the n acts whose table the
combined system accepted without a person. Other fields that need a person (an origin
whose quote failed, say) go on the decisions list, but they do not count against coverage.

### The three systems, and their exact inputs

| System | Input | Rows |
|---|---|---|
| Parser only | the act's XHTML | the parser's rows, all accepted |
| Model only | the act's title, articles and annexes, never the recitals | the model's rows, all accepted |
| Combined | both of the above | the parser's rows, accepted only when the model reads the same rate and the same names for every code, reads no extra row, and no rate is a formula; otherwise a person looks |

The model setup (provider, model, settings, prompt version) is added in step 2.

### The interval and the comparison

- 95 % interval for each system: the **Wilson** method; at exactly 0 % or 100 %, the exact
  (Clopper-Pearson) end.
- Row-level numbers: a bootstrap that redraws whole acts, 2,000 draws, seed 20261204.
- **Parser against model:** the acts on which only one of them is right, and an exact
  two-sided McNemar test on those.
- **What the safety net did:** four counts. Parser right and accepted; parser wrong and
  sent to a person; parser right but still sent to a person; parser wrong but accepted.

### Whose label is the truth

The sealed exam is labelled by lanes B and C. Where an act has two labels, lane B's label
is scored and the two labels are compared per field. If lane B has no label for it, lane
C's is used. Lane A's labels are never the truth for the exam.

### For information only

These are reported, but none of them is the result:

- company rows: the share found, and the share of found rows that are right, for the parser
  and for the model;
- the "all other imports" rate: right or wrong, for the parser and for the model;
- the model's product codes, origins and "when the act applies", as exact matches;
- the quote gate: the share of the model's quoted fields whose quote is found and holds
  the value;
- cost per act in euros, and the time above which the slowest 5 % of acts lie;
- acts with no model answer.

Counted elsewhere and reported next to these: the planted errors (A-07, how many of 20 the
verifier catches), model-written numbers outside quotes (the number guard, C-17, must be 0),
the name matcher and the scope judge (lanes B and C).

### How the exam is run

```
uv run tdd eval exam --acts <file with the 25 act ids> --labels <exam label folder>
```

- It refuses to run unless the commit is tagged `holdout-freeze` and no tracked file is
  changed.
- It writes its run id to `data/evaluation/exam_run_id.txt` and never overwrites it. A
  second run is allowed only after a technical failure, with
  `--after-failure "what failed"`, and that line goes to `data/evaluation/exam_reruns.txt`.
- The act list, the labels and the model's exam answers stay outside the repository.
- Langfuse traces are off for the exam run.

Practice-set numbers (`tdd eval run`) are always marked "practice set, tuned on". They are
never reported as a result.

## Step 2, Thu 10 Dec: the setup, then the tag

To add here before the tag:

- provider, model, settings and prompt version (today: Groq, `openai/gpt-oss-120b`,
  temperature 0, reasoning effort low, prompt version from `extract.PROMPT_VERSION`);
- one dry run of the exact exam command on the practice set;
- then the commit is tagged `holdout-freeze`.

## Step 3, Fri 11 Dec

The exam runs once. The result is reported as it comes out. A missed bar is a finding, not
a failure.

## Changes after the commit

- **Thu 10 Dec, before the tag:** rows for all other companies are matched by their kind,
  not by their code (8999). Found while checking lane B's practice labels: an act with
  several countries has one 8999 row per country, a label can hold that code only once, so
  even a perfect reading was scored wrong. No exam result had been seen.
