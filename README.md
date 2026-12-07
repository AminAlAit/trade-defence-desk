# Trade Defence Desk

A capstone project by three students of an AI and ML engineering bootcamp, from Mon 23 Nov
to Fri 18 Dec 2026.

The desk reads new EU anti-dumping and anti-subsidy acts, checks every fact against the act's
own text, and shows an importer what a new duty would cost, at last year's volumes.

**Try it online:** https://trade-defence-desk.streamlit.app (if it sleeps, click the button to
wake it and wait about a minute).

## Results

Empty until the sealed exam runs once, on Fri 11 Dec. How it is scored is written down
before the run, in `docs/10_EVALUATION.md` and `docs/18_WRITTEN_PROMISE.md`.

```
Sealed exam: 25 acts (n = .. with company tables), labelled blind, split by case,
run once at tag holdout-freeze (2026-12-11), provider and model: .. .

Main number: company tables fully correct among accepted acts
| System      | Correct  | Coverage | 95 % interval |
| Parser only | .. of .. | 100 %    |               |
| Model only  | .. of .. | 100 %    |               |
| Combined    | .. of .. | .. %     |               |

For information: product codes .., dates .., origins .., quote gate .. %,
planted errors caught .. of 20. Model-written numbers outside quotes: 0.
Cost per act .. EUR, slowest 5 % of acts above .. s.
Name matcher: .. right when deciding alone (baseline ..), .. % sent to a person, n = .. pairs.
Scope judge: .. of .. correct, .. missed, .. not sure, n = .. pairs from .. acts.
```

Every ".." is empty on purpose: there are no results yet.

## The idea in five sentences

1. The EU sometimes puts an extra duty on a product from one country, for example a polyester fleece from China.
2. The rate is different for each producer, and it is written in a legal text called an act.
3. An importer in Germany often learns about a new act late, and then searches a long text by hand for its supplier's name.
4. Our desk reads every new act on the day it is published and turns it into checked facts.
5. It compares those facts with the importer's own purchases and shows what is at stake in euros, with the sentence behind every number.

We tell it through one invented importer: **Bergmann Outdoor GmbH** in Erfurt, and **Thomas**,
its head of customs. Bergmann and Thomas are invented. The acts they meet are real and public.

## Run it on your laptop

You need `git` and [`uv`](https://docs.astral.sh/uv/). Four commands:

```
git clone https://github.com/AminAlAit/trade-defence-desk.git
cd trade-defence-desk
uv sync
uv run tdd demo
```

The page opens at http://localhost:8501. It replays the stored runs, so it needs no keys.
Reading an act live needs the AI Router, which only the team can reach.

The API with its database runs in Docker: `docker compose up`, then http://localhost:8000/health.

## How it works

One act goes through five steps. Each step is owned by one lane.

| Step | What happens | Lane |
|---|---|---|
| Reading and checks | Python reads the act's tables, a language model reads them too and must quote the act. A fact is accepted only when both agree; anything else goes to a person. | A |
| Purchase lines | The importer's purchases are read in: producer, product code, value, quantity and country of dispatch. The importer is synthetic. | B |
| Name matcher | A trained model decides whether a producer on an invoice is the same legal entity as a company in the act, or hands the pair to a person. | B |
| Row check | Every uploaded row is checked, and wrong rows are listed with a reason. | C |
| Product check | Each purchase line is matched to the measure by product code and origin. Unsure lines go to a person. | C |

No number on the screen comes from free model text. More in [docs/06_AI_RULES.md](docs/06_AI_RULES.md).

## Who built what

| Lane | Owner | Area |
|---|---|---|
| A | Amin | extraction and platform: reading the acts, the checks, the evaluation |
| B | Suma | data and matching: the ledger of measures, the importer, the name matcher |
| C | Shiar | product and decisions: the screens, the row and product checks |

## Read more

| File | What it holds |
|---|---|
| [docs/01_PRODUCT.md](docs/01_PRODUCT.md) | what the desk does, for whom, and what it is not |
| [docs/02_GLOSSARY.md](docs/02_GLOSSARY.md) | the trade words, in plain language |
| [docs/04_ARCHITECTURE.md](docs/04_ARCHITECTURE.md) | the diagram, coloured by lane |
| [docs/10_EVALUATION.md](docs/10_EVALUATION.md) | how we know it works: the sealed exam and the numbers |
| [docs/11_DECISIONS.md](docs/11_DECISIONS.md) | what we decided, with one line of why |
| [docs/16_BACKLOG.md](docs/16_BACKLOG.md) | every work item; each one is also a GitHub issue |
| [docs/18_WRITTEN_PROMISE.md](docs/18_WRITTEN_PROMISE.md) | how the exam is scored, written down before the run |
| [reports/](reports/) | model cards, counts and failure analyses |
| [data/sample_acts/](data/sample_acts/README.md) | four real acts to open and read |

## Three things this project never claims

- **It is not legal advice.** The Official Journal of the EU is the only authentic text.
- **It is not checked against TARIC.** We found no free, structured TARIC feed. The desk checks each fact against the act's own text.
- **The euro figures are not a forecast.** They always mean "what this would cost at last year's volumes".

## Sources and reuse

The act texts come from the Publications Office of the European Union, with attribution.
The exact reuse terms are still marked `[VERIFY]` in [docs/13_SOURCES.md](docs/13_SOURCES.md).
