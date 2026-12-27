# 18 The written promise (pre-registration)

**Status: used for the sealed exam on Fri 11 Dec 2026**, at the tag `holdout-freeze`. The result
is in [10_EVALUATION.md](10_EVALUATION.md). The promise below is as it was before the run; anything
added since has a line in "Changes after the commit".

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
- Names are compared as written, after the same cleaning as the quote gate: upper and
  lower case, spaces (also a space before a comma or a full stop), curly or straight quote
  marks, a decimal comma, full stops at the end and "the" at the start.
- The act counts only if its label has at least one row with a TARIC additional code.
  This count is **n**, and every number says its n.
- An act the parser cannot read, or that makes it crash in any way, counts as **wrong**,
  not as missing. An act the model gives no answer for, or an answer that does not fit the
  answer's shape, counts as wrong for the model and goes to a person in the combined system.
- A rate above 100 % is a rate like any other: real duties go above it (2025/1151 has
  131,1 %, 2026/1045 has 210,4 %).
- When the provider fails on an act (a rate limit, an outage), that is a **technical
  failure**, counted apart from wrong answers. It is the only reason for a second run.
- An act with no duty rows on either side (a registration, say) is accepted: there is no
  table to check. Such an act never counts for n, because its label has no coded row.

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

The sealed exam is labelled by lanes B and C, from the act text only. Where an act has two
labels, lane B's label is scored and the two labels are compared per field (same or
different, counted per field). If lane B has no label for it, lane C's is used. The exam
command refuses to start if any exam label is by lane A or says `labelled_from: parser
draft`.

### For information only

These are reported, but none of them is the result:

- company rows: the share found, and the share of found rows that are right, for the parser
  and for the model;
- the "all other imports" rate: right or wrong, for the parser and for the model;
- the model's product codes, origins and "when the act applies", as exact matches;
- the quote gate: the share of the model's quoted fields whose quote is found and holds
  the value;
- cost per act in euros, and the time above which the slowest 5 % of acts lie;
- acts with no model answer, and how many of those were technical failures;
- where two people labelled one act, how often they agree, per field.

Counted elsewhere and reported next to these: the planted errors (A-07, how many of 20 the
verifier catches), model-written numbers outside quotes (the number guard, C-17, must be 0),
the name matcher and the scope judge (lanes B and C).

### How the exam is run

```
uv run tdd eval exam --acts <file with the 25 act ids> --labels <exam label folder>
```

- It refuses to run unless the commit is tagged `holdout-freeze` and no tracked file is
  changed.
- It refuses if the act list, the labels or the model's answers would sit inside the
  repository.
- Before it counts as the one run, it checks the act list, the labels (every act has one,
  every file passes `tdd labels check`, none is by lane A or from a parser draft), the act
  files and the model key. A broken setup stops it without using up the run. Its messages
  give counts, never exam act ids.
- Then it writes its run id, the commit and the prompt version to
  `data/evaluation/exam_run_id.txt` in the repository, from whichever folder it is started.
  When the run ends it adds a line with the number of technical failures. No line is ever
  overwritten.
- A second run is allowed only when the last run did not finish or had a technical
  failure, only on the same commit with the same prompt version, and only with
  `--after-failure "what failed"`. That reason goes to `data/evaluation/exam_reruns.txt`,
  with anything that looks like an act id removed. The cached answers of the first run are
  reused, so a second run asks the model only for the acts that failed.
- The act list, the labels and the model's exam answers stay outside the repository.
- Langfuse traces are off for the exam run.

Practice-set numbers (`tdd eval run`) are always marked "practice set, tuned on". They are
never reported as a result.

## Step 2, Thu 10 Dec: the setup, then the tag

### The model setup (written Wed 9 Dec)

| What | Value |
|---|---|
| Provider | the team's AI Router, asked for the tier `hetzner-pro` |
| Model | `glm-5.3` only. When another model answers, the act is asked again, up to three tries a minute apart; if another model still answers, the act counts as a technical failure. So the run uses one model |
| Settings | temperature 0, at most 32000 output tokens, 600 s per call |
| Calls per act | at most 6 per try: quote checks, an answer and one retry, so at most 18 over the three tries. In each try a busy router (HTTP 429) is waited out once, for 60 s |
| Prompt version | `v2-0d425a75` (`extract.PROMPT_VERSION`) |

The token ceiling was 16000 until 9 Dec. A first dry run on 8 Dec (5 practice acts) showed the
model using all 16000 on one act without writing an answer, and 15297 on another. The ceiling
was raised to 32000, on practice acts only. The saved answers for the four sample acts were
kept: each fitted inside the old ceiling.

### The dry run (Thu 10 Dec)

One run of the exact exam command on the practice set, with `--dry-run`, on commit `89bd958`
of main: 21 practice acts, 10 of them with a company table, 45 minutes. Practice acts were
tuned on, so this shows that the run works, not how good the system is.

| System | Correct | Coverage |
|---|---|---|
| Parser only | 8 of 10 | 100 % |
| Model only | 7 of 10 | 100 % |
| Combined | 5 of 6 | 60 % |

- Every answer came from `glm-5.3`; no act was a technical failure, and the code crashed on none.
- 2 acts have no model answer, both counted as wrong.
- The quote gate passed 210 of 210 quotes.
- The day before, the same 21 acts gave 6 technical failures; the retry when another model
  answers (see "Changes after the commit") came in between.

Then the commit is tagged `holdout-freeze`.

## Step 3, Fri 11 Dec

The exam runs once. The result is reported as it comes out. A missed bar is a finding, not
a failure.

## Changes after the commit

- **Thu 10 Dec, before the tag:** rows for all other companies are matched by their kind,
  not by their code (8999). Found while checking lane B's practice labels: an act with
  several countries has one 8999 row per country, a label can hold that code only once, so
  even a perfect reading was scored wrong. No exam result had been seen.
- **Thu 10 Dec, before the tag:** a rate above 100 % is now read as a rate, by the parser and
  the model. Until then the parser refused such an act and the model's rows went to a
  person. Found in the practice set, which has four acts with such rates. No exam result
  had been seen.
- **Thu 10 Dec, before the tag:** when another model answers, the act is asked again, up to
  three tries a minute apart, before it counts as a technical failure. In a dry run on 21
  practice acts, 6 were technical failures, at least one because the router answered with
  another model while `glm-5.3` was busy. No exam result had been seen.
- **Fri 11 Dec, the exam:** it ran twice. The first run (`59a802c1d661`) had 5 technical failures,
  so the one second run was used (`968ad051fcb9`, same commit and prompt version, 1 technical
  failure). The second run is the reported one, with the first next to it. The 90 % bar was not
  reached.
- **Sun 27 Dec:** the status line at the top and the line about the exam above were
  written. The promise itself did not change.
