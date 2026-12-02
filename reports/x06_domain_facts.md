# X-06: recheck the domain facts against the current law

Issue #6. Led by lane C, with lane A. Status: **legal recheck complete; lane A review pending**.

The eight facts in `docs/01_PRODUCT.md` ("Domain facts we rely on") were read on
2026-11-21 in an older version of the basic regulation. Each one must end up
**confirmed** (with article and paragraph), **corrected**, or **removed from the screens**.

## Where to read

| Text | What it is | Where |
|---|---|---|
| (EU) 2016/1036 | basic anti-dumping regulation | EUR-Lex, "Current consolidated version" of `eli/reg/2016/1036/oj` |
| (EU) 2016/1037 | basic anti-subsidy regulation | EUR-Lex, `eli/reg/2016/1037/oj` |
| (EU) No 952/2013 | Union Customs Code (who owes the duty) | EUR-Lex, `eli/reg/2013/952/oj` |
| (EU) 2026/2393 | our main example act | `data/sample_acts/32026R2393.xhtml.gz` |

Always read the **consolidated** version and write down its date: the amendments of
2018 (Regulation (EU) 2018/825) and later changed several paragraphs, which is how the
old text came to miss Article 10(4a).

## What act 2026/2393 itself tells us

Found in the act's own text (`label_viewer` output, 2026-12-01), so these are certain:

- It cites **Article 10(4a)** of the basic regulation: retroactive collection concerns
  only imports registered under **Article 14(5)**. The registration covered only some of
  the codes. This is the paragraph our old text did not have.
- It analyses the conditions of **Article 10(4)**, including point **(d)** ("no further
  substantial rise in imports"), and found them not met.
- **Article 2** of the act: the amounts **secured** by the provisional duty under
  Regulation (EU) 2026/1063 are definitively collected; amounts secured above the
  definitive rates are released.
- The individual rates apply only on a valid commercial invoice meeting **Article 1(3)**.

## The eight facts

The "Likely source" column is a starting point from memory, **not checked against the
current text**. Fill in the last two columns from EUR-Lex.

| # | Fact as written today | Cited | Likely source, to confirm | Result | Article and paragraph found |
|---|---|---|---|---|---|
| 1 | Provisional duties last six months, can be extended to nine. | 2016/1036 Art 7(6) | The duration may sit in **Art 7(7)**, not 7(6). Check the paragraph number. | corrected | 2016/1036 Art 7(6): six months; further three months or nine months only if exporters representing a significant percentage request or do not object. |
| 2 | A definitive duty can reach back at most 90 days before the provisional duty, only for registered goods, and only if the act orders it. | Art 10(4), 14(5) | Add **Art 10(4a)**: act 2393 cites it for "only registered goods". Check whether 90 days is still the limit. | corrected | 2016/1036 Art 10(4), (4a), and (5); registration under Art 14(5). The 90-day route requires all Art 10(4) conditions and is subject to the specified registration rules; Art 10(4a) separately permits collection on registered imports where its conditions apply. |
| 3 | Definitive measures end after five years unless an expiry review is opened; they stay in force during the review. | Art 11(2) | Art 11(2). | confirmed | 2016/1036 Art 11(2) |
| 4 | The company rate depends on an invoice declaration that each act words itself. | 2026/2393 Art 1(3) | **Confirmed in the act** (see above). Keep the act as the source. | confirmed | 2026/2393 Art 1(3) |
| 5 | Provisional duties are secured by a guarantee, not paid for good. | Art 7(3) | The guarantee may sit in **Art 7(4)**. Act 2393 Art 2 confirms the effect ("amounts secured"). | corrected | 2016/1036 Art 7(3): the provisional duty is secured by guarantee; final collection or release is determined under Art 10(2)-(3). |
| 6 | When a definitive duty follows a provisional one, the lower rate counts for goods already released. The act says so in its own words. | Art 10(3) | Art 10(3). Act 2393 Art 2 says it for this case: collected up to the definitive rate, the rest released. | corrected | 2016/1036 Art 10(2)-(3): the Commission decides what proportion of provisional duty is definitively collected; where definitive duty is lower, amounts secured are recalculated and any excess is released. Act 2026/2393 Art 2 states the outcome in that case. |
| 7 | One product can carry anti-dumping and anti-subsidy duty at the same time, but not both for the same situation. | Art 14(1) | Art 14(1); the anti-subsidy regulation 2016/1037 has the mirror rule (its Art 24(1)). | confirmed | 2016/1036 Art 14(1); 2016/1037 Art 24(1) |
| 8 | Who owes the duty at the border is not in these regulations but in the Union Customs Code. | [VERIFY] | **UCC Art 77(3)**: the declarant is the debtor; with indirect representation, the person on whose behalf the declaration is made is also a debtor. | corrected | UCC (EU) No 952/2013 Art 77(3): declarant; also indirectly represented person; and a knowing/culpable provider of false declaration information may also be a debtor. |

## Done when

- [ ] Every row has a result: confirmed, corrected, or removed from the screens.
- [ ] Every confirmed row names article and paragraph of the **current** consolidated text,
      with the consolidation date written below this table.
- [ ] `docs/01_PRODUCT.md` is updated to match, and the `[VERIFY]` tag on fact 8 is gone.
- [ ] Lane A has read the result (the screens and the model prompts quote these facts).

Consolidated versions checked on EUR-Lex: 2016/1036 and 2016/1037, 11 August 2020; UCC 952/2013, current text linked from its EUR-Lex legislation page (consolidation date not exposed in the accessible page). Checked 2026-12-02.
