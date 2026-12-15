# Failure analysis: lane B, the name matcher

Lane B. Issues B-10, B-11, X-11. Made from `reports/failure_analysis_template.md`.
Read first: `reports/b11_name_matcher.md` and `docs/examples/04_WHOSE_NAME_IS_IT.md`.

## Where these failures come from

- **Set:** the name test pairs (X-15), labelled by lanes A and C. The name matcher is not
  part of the sealed exam or the practice set; these pairs are its test set.
- **Run:** the B-11 evaluation, run once on 2026-12-11 `[MEASURED 2026-12-11]`.
- **Per-pair tiers and scores** are not stored by the B-11 run. They were recomputed on
  2026-12-14 with the same saved models (`models/name_matcher`) and the same code, writing
  nothing to the repo. The totals match the B-11 report: baseline 108 alone, 107 right,
  175 to a person; trained 107 alone, 106 right, 114 to a person.
- **Matchers:** `baseline-rapidfuzz-v1` (one spelling score) and `random_forest-v1`
  (the trained model). The desk loads `random_forest-v1` (`_saved_matcher` in
  `name_matcher.py`).
- Many names marked `[INVENTED]` in `build.csv` are spelling variants made from a real
  name. They stand for what an invoice might say.

Not every item below is a matcher failure. Failures 6 and 7 are pairs the two labellers
did not agree on. They are here because they show where the matcher, the labels or the
name cleaning went wrong, and one of them is accepted alone by both matchers.

## Summary

| # | Pair | Field | Caught or accepted wrong | Cause, in a few words | Fixed since the run |
|---|---|---|---|---|---|
| 1 | NP008 | tier | **accepted wrong** (trained) | one name holds the other; extra word is a city | no |
| 2 | NP101 | tier | **accepted wrong** (baseline) | one spelling score over the whole name | no |
| 3 | NP285 | tier | caught: sent to a person (both) | Turkish dotless i not folded | no |
| 4 | NP165 | tier | caught: sent to a person (both) | legal-form rule eats "S.A." in "S.A.I.C." | no |
| 5 | NP107 | tier | caught: sent to a person (trained) | hyphen kept in the cleaned name | no |
| 6 | NP295 | tier | not scored; accepted alone by both | labellers disagree on a plural s | no |
| 7 | NP075 | name cleaning | not scored; sent to a person (both) | a note from the act stayed in the name | no |

No true match fell to `no_match` with either matcher (B-11, rule 6). The worst error, a
supplier silently getting the fallback rate, did not happen on these pairs.

## Failure 1: the trained matcher accepts a subsidiary as its parent group

| | |
|---|---|
| Pair | NP008. Both names are real, from the duty tables of `32025R2337` and `32026R0716`. Built as `same_group`. |
| Set | name test pairs (X-15), B-11 run 2026-12-11 |
| Input | "Jushi Group Chengdu Co., Ltd." against "Jushi Group Co., Ltd." |
| Output | trained: `very_likely` (score 0.959, safe threshold 0.946), accepted alone. Baseline: `uncertain` (0.733), sent to a person. |
| Truth | `different`, by lanes A and C, both. Related companies in one group are different legal entities (`data/evaluation/name_pairs/README.md`). |
| Caught? | **accepted wrong** by the trained matcher |
| Cause | After cleaning, the names are "jushi group chengdu" and "jushi group". The shorter name sits entirely inside the longer one, so `partial_ratio` and `token_set_ratio` are both 1.0. The model learned from OpenSanctions pairs, where a name that holds the other is usually the same entity. Here the extra word is a city, "Chengdu", which marks a separate company. "chengdu" is not in the `PLACES` list, and even if it were, the model would see one word less of difference, not more. |
| Fix | Not fixed. A possible fix: when one cleaned name is a strict subset of the other and the extra words include a place, never accept alone; send to a person. This needs new test pairs to check, because these test pairs may not be used to tune. |

## Failure 2: the baseline accepts two names one syllable apart

| | |
|---|---|
| Pair | NP101. Both names are real, from `32025R0078` and `32025R1342`. Built as `same_group`. |
| Set | name test pairs (X-15), B-11 run 2026-12-11 |
| Input | "Fusong Jinqiu Wooden Product Co., Ltd." against "Fusong Qianqiu Wooden Product Co., Ltd." |
| Output | baseline: `very_likely` (score 0.947, safe threshold 0.945), accepted alone. Trained: `uncertain` (0.824), sent to a person. |
| Truth | `different`, by lanes A and C, both |
| Caught? | **accepted wrong** by the baseline |
| Cause | The baseline is one spelling score over the whole cleaned name. "fusong ... wooden product" is the same on both sides, so the long shared part outweighs the change from "jinqiu" to "qianqiu". The one word that names the company is the one that differs. The score sat 0.002 above the safe threshold. The trained matcher reads the distinctive words separately and sent this pair to a person. |
| Fix | None needed in the desk: the desk uses the trained matcher. Kept here as the clearest example of what a single spelling score misses. |

## Failure 3: upper and lower case Turkish letters do not match

| | |
|---|---|
| Pair | NP285. Source `32025R2118`; the second spelling is `[INVENTED]` (`spelling_made`). |
| Set | name test pairs (X-15), B-11 run 2026-12-11 |
| Input | "Kemal Balıkçılık İhracat Ltd. ŞTİ." against "KEMAL BALIKÇILIK İHRACAT LTD. ŞTİ." |
| Output | baseline: `uncertain` (0.897). Trained: `uncertain` (0.217; low cut-off 0.096). Both sent to a person. |
| Truth | `same`, by lanes A and C, both. Only the case differs. |
| Caught? | caught: sent to a person by both. A true match not found alone. |
| Cause | `clean_key` uses Python's `lower()`. Upper case "I" becomes "i", but the lower case name has the Turkish dotless "ı". So "balıkçılık" and "balikçilik" differ. Also "İ" lowers to "i" plus a combining dot, which the punctuation rule turns into a space: "i hracat". The trained score fell to 0.217, close to the low cut-off. One more difference could have sent a true match to `no_match`. |
| Fix | Not fixed. A possible fix: fold Turkish i forms ("ı", "İ") to a plain "i" and strip combining marks in `clean_key` before matching. |

## Failure 4: the legal-form rule cuts a name in half

| | |
|---|---|
| Pair | NP165. Source `32025R0835`; the second spelling is `[INVENTED]` (`spelling_made`). |
| Set | name test pairs (X-15), B-11 run 2026-12-11 |
| Input | "Vicentin S.A.I.C." against "Vicentin SAIC" |
| Output | baseline: `uncertain` (0.880). Trained: `uncertain` (0.674). Both sent to a person. |
| Truth | `same`, by lanes A and C, both |
| Caught? | caught: sent to a person by both. A true match not found alone. |
| Cause | `LEGAL_FORM` in `name_pairs.py` removes "S.A." as a legal form. Inside "S.A.I.C." it takes the first half and leaves "I.C.", so the cleaned names are "vicentin i c" and "vicentin saic". "S.A.I.C." is itself one legal form (sociedad anónima, industrial y comercial). |
| Fix | Not fixed. A possible fix: add "s.a.i.c." and "saic" to `LEGAL_FORM`, before "s.a.", so the longer form is removed whole. |

## Failure 5: a hyphen keeps two identical names apart

| | |
|---|---|
| Pair | NP107. Source `32025R1981`; the second spelling is `[INVENTED]` (`spelling_made`). |
| Set | name test pairs (X-15), B-11 run 2026-12-11 |
| Input | "Shandong Zibo Niceton-Marck Huaguang Ceramics Limited" against "Shandong Zibo Niceton Marck Huaguang Ceramics Limited" |
| Output | baseline: `very_likely` (0.978), accepted alone, right. Trained: `uncertain` (0.903, safe threshold 0.946), sent to a person. |
| Truth | `same`, by lanes A and C, both |
| Caught? | caught: sent to a person by the trained matcher. Of the 3 true matches the trained matcher did not find alone, this is the one the baseline did find. |
| Cause | `clean_key` keeps hyphens, so the pair is not `identical`. Then `_words` joins "niceton-marck" into one word, "nicetonmarck", while the other name has two words, "niceton" and "marck". The distinctive-word overlap drops to 0.4, even though `same_compact` is 1.0. The model trusted the word overlap more. |
| Fix | Not fixed. A possible fix: treat a hyphen as a space in `clean_key`. The pair would then be `identical`. |

## Failure 6: both matchers accept a pair the labellers split on

| | |
|---|---|
| Pair | NP295. Source `32025R1981`; the second spelling is `[INVENTED]` (`spelling_made`). |
| Set | name test pairs (X-15), B-11 run 2026-12-11. Not scored (rule 2); counted in the worst case (rule 5). |
| Input | "Linyi Jinli Ceramic Co., Ltd." against "Linyi Jinli Ceramics Co., Ltd." |
| Output | baseline: `very_likely` (0.974). Trained: `very_likely` (0.994). Both accepted alone. |
| Truth | lane A: `same`. Lane C: `different`. No agreed label. |
| Caught? | not scored. In the worst case it counts as **accepted wrong** for both matchers. It is why the worst case is 107 of 109 and 106 of 108 in B-11. |
| Cause | The pair was built as a spelling variant: only a plural s was added. One labeller read it as a spelling change, the other as possibly a second company. The matcher drops a plural s on purpose (`_singular`), so it sees almost one name. Whether "Ceramic" and "Ceramics" can be two legal entities cannot be told from the names alone. |
| Fix | None in the matcher. The label is not changed. This pair shows that a plural s alone can split two careful readers, so the desk accepting it alone is a real risk, not only a label question. |

## Failure 7: a note from the act stayed inside the company name

| | |
|---|---|
| Pair | NP075. Both names from `32025R0796`. Built as `lookalike`. |
| Set | name test pairs (X-15), B-11 run 2026-12-11. Not scored (rule 2). |
| Input | "Terex (Changzhou) Machinery Co., Ltd. (listed in Annex I)" against "Terex (Changzhou) Machinery Co." |
| Output | baseline: `uncertain` (0.735). Trained: `uncertain` (0.836). Both sent to a person. |
| Truth | lane A: `same`. Lane C: `different`. No agreed label. |
| Caught? | not scored; sent to a person by both |
| Cause | A lane B fault in the names, not in the matcher. "(listed in Annex I)" is a note from the duty table, not part of the name. `tidy` in `name_pairs.py` only drops a short-name note in quote marks, like ("Tienshan"), so this note stayed. The cleaned name became "terex changzhou machinery listed in annex i". The note likely also made the labellers read the pair differently. |
| Fix | Not fixed. A possible fix: drop a trailing "(listed in Annex ...)" in `tidy`. The same cleaning is used on act names when the desk matches a supplier, so the fix helps the desk too. |

## What the seven say together

- Both accepted-wrong failures (1, 2) are **related companies in one group**, not spelling
  errors. This is the hard case of example 04. Each matcher made one such error, on
  different pairs.
- Three of the failures (3, 4, 5) are **cleaning rules**, not the model. They cost
  time with a person, not a wrong rate. They are cheap to fix, but each fix needs new
  pairs to test it on.
- Four of the seven (3, 4, 5, 7) come from the **name cleaning lane B wrote** in
  `name_pairs.py`. That code is shared by the desk and the pair builder.
