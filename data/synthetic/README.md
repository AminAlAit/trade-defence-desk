# Synthetic importers (B-09)

Two invented importers, to run the desk on. Everything about the importers is `[INVENTED]`.

Made by `uv run python -m trade_defence_desk.synthetic_importer` on 2026-12-02. The seeds
are fixed, so a rerun on the same acts gives the same files. The run needs the exam key,
because it skips the acts of the sealed exam.

| Folder | Lines | Seed | Notes |
|---|---|---|---|
| `bergmann/` | 30 | 20261202 | L01 to L09 are the lines of `docs/examples/`, unchanged. L10 to L30 are made. |
| `muster_import/` | 25 | 20261203 | all made |

## The files

| File | What it holds | Who reads it |
|---|---|---|
| `purchase_lines.csv` | the upload shape of `docs/examples/bergmann_purchase_lines.csv`, plus `quantity`, `quantity_unit`, `net_weight_kg` | the desk (CSV upload) |
| `answers.csv` | why each line is there, which act it comes from, and whether it falls under that act (`yes`, `no`, `unsure`) | people checking the desk; the desk never reads it |

`under_act = no` means: no matching measure found in the acts we read, for that product
code and origin. The desk does not read TARIC or every act, so it says nothing beyond that.

## The kinds of line

About a third of the made lines fall under a real act:

| Kind | What it tests |
|---|---|
| `hit` | the producer's name exactly as the act writes it |
| `hit_spelling` | an invoice-style spelling of that name `[INVENTED]` |
| `trader` | bought from a trading company `[INVENTED]`; the invoice names the real producer |
| `dispatched_elsewhere` | made in the act's country, sent from another: origin decides |
| `lookalike` | a made sister company `[INVENTED]`: a different legal entity, so not the company's rate |

The rest are decoys:

| Kind | What it tests |
|---|---|
| `other_origin` | a product code of an act, made in a country no act we read names for that code |
| `ex_code_no_taric` | an "ex" code with no TARIC code on file: a person must look |
| `unrelated` | invented goods with no product code |

## What is real

- Real: the acts, their product codes, origin countries and the producer names in their
  duty tables.
- Invented: the importers, every purchase, amount and quantity, every trader, every decoy
  maker, every spelling variant and sister company. A check in the generator makes sure no
  invented name equals a real name in the acts.
- Bergmann buying from a real producer is invented. Nothing here says anything about a real
  company beyond what the public act says.
- Only acts with one origin country give named lines. A duty table does not say which
  producer sits in which country, so a made line could otherwise put a real producer in the
  wrong country.
