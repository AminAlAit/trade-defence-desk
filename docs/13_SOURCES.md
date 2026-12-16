# 13 Sources, and where to research on your own

## Where our data comes from

| Source | What we take | Does it work? |
|---|---|---|
| **Cellar**, the EU Publications Office's catalogue. Query endpoint: `https://publications.europa.eu/webapi/rdf/sparql`. Its query language is called SPARQL. The query itself is written in issue B-01. | the list of acts and notices, by title and date | yes: answered in 0.29 s; 14 regulations in 30 days, 103 in 12 months, 9 notices in 30 days `[MEASURED 2026-11-13]` |
| **Act text**: `http://publications.europa.eu/resource/celex/{CELEX}` with the headers `Accept: application/xhtml+xml` and `Accept-Language: eng` | the full text of one act | yes: `32026R2393` gave 232,083 bytes `[MEASURED 2026-11-13]`, and again on 2026-11-23 |
| EUR-Lex website | links for people to click | scripts are blocked, so we use it only for human links `[MEASURED 2026-11-13]` |
| TARIC consultation and bulk files | (nothing) | no free structured feed in three attempts `[MEASURED 2026-11-13]`. Not used. |
| List of CN product codes: "Combined Nomenclature, 2026 (CN 2026)" by Eurostat on EU Vocabularies, `http://publications.europa.eu/resource/dataset/combined-nomenclature-2026`. See "The list of product codes" below. | valid 8-digit codes, one list per year | yes: RDF only, 9,791 eight-digit codes in CN 2026 `[MEASURED 2026-12-15]`. Licence: reuse allowed, Commission Decision 2011/833/EU `[MEASURED 2026-12-15]` |
| OpenSanctions entity pairs | training pairs for the name matcher | free for non-commercial use (CC BY-NC 4.0), 409 MB. **Never commit it to this repository.** Download on demand, and read it as a stream, never whole. |
| German act text (`Accept-Language: deu`) | (later, maybe) | `[VERIFY]` |

Try it yourself. This one line downloads the fleece act:

```
curl -L -H "Accept: application/xhtml+xml" -H "Accept-Language: eng" -o act.xhtml http://publications.europa.eu/resource/celex/32026R2393
```

## The list of product codes (B-08)

Researched on 2026-12-15 from the Commission's news pages and the EU Vocabularies site.
We have not opened the legal acts themselves, so the dates below are `[VERIFY]`.

| Year | Legal act | Applies from |
|---|---|---|
| CN 2026 | Commission Implementing Regulation (EU) 2025/1926 of 22 September 2025, published in the Official Journal on 31 October 2025 | 1 January 2026 |
| CN 2027 | Commission Implementing Regulation (EU) 2026/2163, published on 30 October 2026 | 1 January 2027 |

Each act amends Annex I to Council Regulation (EEC) No 2658/87, the list of codes itself.

- **The file to use:** "Combined Nomenclature, 2026 (CN 2026)" on EU Vocabularies, made by
  Eurostat and published by the Publications Office. Listing:
  https://op.europa.eu/web/eu-vocabularies/eurostat. The same listing has CN 2025 back to
  CN 2017. The classifications are published as linked open data (XKOS).
- **Format: RDF only** `[MEASURED 2026-12-15]`. The Publications Office offers CN 2026 in
  two forms, `SKOS_AP_EU` and `SKOS_CORE`, both RDF/XML. There is no CSV or XLSX.
- **The licence: Commission Decision 2011/833/EU, on the reuse of Commission documents.**
  The Publications Office metadata names none, but the record of each year (CN 2024, CN 2025,
  CN 2026) on the EU open data portal, `data.europa.eu`, names this decision
  `[MEASURED 2026-12-15]`. It allows reuse for commercial or non-commercial purposes. The
  conditions it allows are to name the source, not to distort the meaning, and that the
  Commission is not liable `[LAW Decision 2011/833/EU, Articles 3 and 6]`. So the code lists
  are committed in `data/cn_codes/`, and each file names its source in its first lines.
- **Fallback:** national statistics offices publish the same list as spreadsheets, for
  example Hungary's KSH (`CN8_2026_EN`, citing 2025/1926) and Denmark's DST. These are
  copies. Use them only if the EU Vocabularies download fails.
- **One list per year.** The codes change every 1 January. Our acts run from 2024 to 2026,
  so an act should be checked against the list of the year it was published in, not the
  newest one. Otherwise a code that was valid when the act was written looks unknown.

### How to download it

All measured on 2026-12-15 `[MEASURED 2026-12-15]`.

1. Ask the dataset for its description, with the header `Accept: application/rdf+xml`:
   `http://publications.europa.eu/resource/dataset/combined-nomenclature-2026`. It names the
   current version, `20261118-0`, stored under the cellar id
   `a1c455be-e330-11f1-aefc-01aa75ed71a1`.
2. The description does not link the files. Ask the public SPARQL endpoint
   `https://publications.europa.eu/webapi/rdf/sparql` for the manifestations of that
   cellar id. It returns one file per form.
3. The `SKOS_CORE` file is
   `http://publications.europa.eu/resource/cellar/a1c455be-e330-11f1-aefc-01aa75ed71a1.0001.02/DOC_1`.
   It is 178,713,088 bytes, with labels in many languages. **Never commit it.** Read it as
   a stream and keep only the codes.

The command `tdd cn-codes 2026` does all three steps and writes only the codes, with their
source and version, to `data/cn_codes/cn2026.txt` (`src/trade_defence_desk/cn_codes.py`).

The same first step works for CN 2024 (version `20250212-0`), CN 2025 and CN 2027 (both
version `20261118-0`). The version can change, so read it from step 1 each time.

### What is in the file

- The collection `http://data.europa.eu/xsp/cn2026/cn_subheadings` is "Level 5: CN
  subheadings identified by eight-digit numerical codes". Each member is a URI ending in 12
  digits: the 8-digit code, then `0080`. Every one of them ends in `0080`.
- CN 2026 has **9,791** eight-digit codes `[MEASURED 2026-12-15]`.

### A check against our four sample acts

We took every code written like `5603 13 90` from the four acts in `data/sample_acts/` and
looked it up in the CN 2026 list `[MEASURED 2026-12-15]`.

- Every code in Article 1 was found, for example `5603 13 90`, `5603 14 20`, `5603 14 80`
  and `ex 4809 90 00`.
- Six codes elsewhere in the acts were not found. None of them is a CN code of the measure:

| Code in the act | Act | What it is |
|---|---|---|
| `3907 69 10`, `3906 90 99` | 32026R1063 | Thai tariff and Global Trade Atlas codes, used to price raw materials |
| `3906 90 99` | 32026R2393 | the code the Commission first used for a benchmark, then replaced |
| `2901 12 10`, `2901 12 90` | 32026R2393 | Indonesian HS codes |
| `5603 14 90` | 32026R1063 | an old CN code: the act says the product was classified under it "until 31 December 2023" |

Two rules follow for the verifier and the matching:

1. Check only the codes of Article 1. Other codes in an act can be foreign or out of date.
2. Check an act against the list of its own year, as said above. `5603 14 90` shows why.

## Three traps in the act text

All measured on real acts `[MEASURED 2026-11-13]`.

1. **Decimal commas and invisible spaces.** A rate is written "39,8". A code is written
   "ex 5603 14 80", with special non-breaking spaces between the groups.
2. **Grouped cells.** The duty table is built from tables inside tables. A simple row
   reader gives a rate to the wrong company.
3. **Noise, and different kinds of act.** Act 2026/2393 has 196 `<table>` elements. Most
   are just layout for the reasons. A review act such as 2026/2311 has no company table at
   all. So each kind of act needs its own reading.

## How many acts of each kind

The only measured sample is the 14 regulations of the 30 days to 13 Nov 2026:

| Kind | Count |
|---|---|
| provisional duties | 2 |
| definitive duties | 3 (one of them an expiry review with no company table) |
| registrations | 5 |
| repeals | 2 |
| amendments | 2 |

Only about a third of the acts set duties. That is why we download 24 months, about 200
acts `[EST]`. Issue B-03 reports the real counts, in `reports/b03_counts.md`.

The first query missed every act whose title never names the instrument: 34 acts in the
24 months. 31 titles say "making imports of ... subject to registration"
`[MEASURED 2026-12-15]`. The triage types 29 of them as registrations; the other two are
a correction (2025/1538) and an amendment (2025/2581) of a registration. The query now also asks for those words (issue #131,
`TITLE_WORDS` in `src/trade_defence_desk/ingest.py`).

## The four sample acts in this repository

[data/sample_acts/](../data/sample_acts/README.md) holds four real acts: the three
regulations of one case (PET spunbond from China) and one very different act (thermal
paper from Korea). Open them and read Article 1 of each.

## Read the law yourself

Links for people. Open them in a browser:

| Act | Link |
|---|---|
| The fleece act, definitive duty | http://data.europa.eu/eli/reg_impl/2026/2393/oj |
| The same case, provisional duty | http://data.europa.eu/eli/reg_impl/2026/1063/oj |
| The same case, registration | http://data.europa.eu/eli/reg_impl/2025/2409/oj |
| The same case, notice of initiation | http://data.europa.eu/eli/C/2025/5010/oj |
| Thermal paper from Korea, expiry review | http://data.europa.eu/eli/reg_impl/2026/2311/oj |
| The basic anti-dumping regulation | http://data.europa.eu/eli/reg/2016/1036/oj |

The articles of the basic regulation worth reading first: Article 7 (provisional duties),
Article 9 (definitive duties), Article 10 (collecting backwards), Article 11 (how long,
and reviews), Article 13 (circumvention), Article 14 (registration).

## Good places to look around

| Place | What you find |
|---|---|
| https://policy.trade.ec.europa.eu/enforcement-and-protection/trade-defence_en | the Commission's plain explanation of trade defence |
| https://tron.trade.ec.europa.eu/investigations/ongoing | the Commission's list of running investigations, case by case |
| https://trade.ec.europa.eu/access-to-markets/en/home | Access2Markets: duties and rules per product and country, for traders |
| https://ec.europa.eu/taxation_customs/dds2/taric/taric_consultation.jsp?Lang=en | TARIC for people: type a product code and an origin, see the measures |

A good first exercise: look up code `5603 14 80 70` with origin China in the TARIC
consultation, and compare what you see with Article 1 of act 2026/2393.

## Questions worth researching

- What does a customs declaration look like, and where does the TARIC additional code go?
- How does an importer learn about a new act today? (Newsletters of forwarders, chambers
  of commerce, law firms.)
- What is the difference between a producer, an exporter and a trader in these acts?
- How do the UK and the US do the same thing? (The UK Trade Remedies Authority; the US
  Federal Register for anti-dumping orders.)

Write what you find into an issue or bring it to the standup. If it changes a fact in
these docs, change the doc in a pull request.

## Reuse and attribution

Act texts: © European Union, source: Publications Office of the European Union, EUR-Lex.
We expect that EU legal texts may be reused with attribution, under Commission Decision
2011/833/EU. We have not read that decision or the EUR-Lex legal notice ourselves yet, so
this stays `[VERIFY]` until someone on the team has. Only the Official Journal itself is
authentic.

This repository has no licence file yet. Choosing one is a team decision.
