# Trade Defence Desk

Trade Defence Desk reads the legal texts in which the EU puts extra duties on imports, such as
anti-dumping duties. These texts are called acts. The app looks up the rate for each producer and
shows the words in the act where it found it. Duties like these are part of what the EU calls trade
defence.

See it here: https://trade-defence-desk.streamlit.app (it may need a minute to wake up).
To run it on a laptop, see [DEMO.md](DEMO.md). The database and the tests are in
[docs/07_TECH_STACK.md](docs/07_TECH_STACK.md#setup). The page "How it's built" in the app says what
happens when something fails.

[Amin](https://github.com/AminAlAit), [Suma](https://github.com/sumalatha0808) and
[Shiar](https://github.com/ShiarOs) built it as their final project in an AI and machine learning
bootcamp, from 23 November to 18 December 2026. The website as it is now was added after that.

## How it works

1. Once a day, the app looks for new acts in the EU's public catalogue.
2. A Python program reads the rates in each new act.
3. An AI model reads the same act. It does not see what Python found.
4. The app compares the two. If they match, it accepts the rates. If not, a person has to read the act.

For an importer, the app can also compare the act with a list of purchases and work out what the
duty would cost.

## Results of the test

We tested it on Friday, 11 December 2026, on acts it had never seen. How it is scored was written
down before the test, in `docs/10_EVALUATION.md` and `docs/18_WRITTEN_PROMISE.md`.

**We did not reach our goal.** We wanted at least 90 % of the accepted acts to be right. The app
accepted 3 of 19 acts, and 2 of those 3 were wrong. The other 16 went to a person.
Every quote it checked was in the act, word for word. But a quote can come from the wrong row of a
table, and two matching results can both be wrong.

```
Sealed exam: 25 acts (n = 19 with company tables), labelled blind, split by case,
run at tag holdout-freeze (2026-12-11), second run, model: glm-5.3 through the team's AI Router.

Main number: company tables fully correct among accepted acts
| System      | Correct | Coverage | 95 % interval  |
| Parser only | 2 of 19 | 100 %    | 2.9 to 31.4 %  |
| Model only  | 5 of 19 | 100 %    | 11.8 to 48.8 % |
| Combined    | 1 of 3  | 16 %     | 6.1 to 79.2 %  |

For information: quote gate 195 of 195 (100 %), technical failures: 1.
Name matcher: 106 of 107 (99.1 %) right when deciding alone (baseline 107 of 108), 39.2 % sent to a person, n = 291 pairs.
Planted errors, scope judge, cost per act and slowest acts: not measured.
```

These numbers are from the second run. The first run the same day had 5 technical failures
(`glm-5.3` gave no answer), so the one extra run our rules allow was used, on the same commit
and prompt. The first run gave: parser 2 of 19, model 4 of 19, combined 1 of 2 at 11 % coverage,
quote gate 150 of 150.

The name matcher line is from `reports/b11_name_matcher.md`, run once on 2026-12-11, for the random
forest we kept. The baseline is the plain spelling score.

Alone, Python read 2 of the 19 tables right and the AI model 5. We have not reported yet why the 2
accepted acts were wrong. The public page takes whichever free AI model answers, sometimes `glm-5.3`.
The results say nothing about the others.

## What is real and what is made up

The acts, the rates and the producers are real. The importers and what they bought are made up. The
euro amounts are worked out from that. One older page (`?page=stage`) uses the names of four real
companies: Lidl, BASF, Jack Wolfskin and BMW. Their purchases are made up too, and none of them took
part in this project.

## What it can't do

- It is not legal advice. Only the Official Journal of the EU is authentic.
- It does not check the rates against TARIC, the EU's customs database.
- The euro amounts are not a forecast. They say what a duty would cost if the purchases stay the same.

## Where to find things

| File | What it holds |
|---|---|
| [docs/01_PRODUCT.md](docs/01_PRODUCT.md) | what the app does, for whom, and what it is not |
| [docs/02_GLOSSARY.md](docs/02_GLOSSARY.md) | the trade words in plain language |
| [How it's built](https://trade-defence-desk.streamlit.app/?show=built) | the two daily jobs as they run today |
| [docs/04_ARCHITECTURE.md](docs/04_ARCHITECTURE.md) | the plan for the parts, from November |
| [docs/05_DATA_SCHEMA.md](docs/05_DATA_SCHEMA.md) | the tables of the database |
| [docs/06_AI_RULES.md](docs/06_AI_RULES.md) | what the AI model may do, and what only Python or a person may do |
| [docs/07_TECH_STACK.md](docs/07_TECH_STACK.md) | the tools and why we chose them |
| [docs/10_EVALUATION.md](docs/10_EVALUATION.md) | how we tested it |
| [docs/11_DECISIONS.md](docs/11_DECISIONS.md) | what we decided, with one line of why |
| [docs/13_SOURCES.md](docs/13_SOURCES.md) | where the acts come from |
| [docs/examples/](docs/examples/README.md) | ten worked examples with real acts |

The other files in `docs/` are the plan and the work items of the four weeks.

## Sources

The act texts come from the Publications Office of the European Union. Commission Decision 2011/833/EU
allows their reuse when the source is named. More in [docs/13_SOURCES.md](docs/13_SOURCES.md).
The font of the first page is Archivo, under the SIL Open Font License
([licence](src/trade_defence_desk/desk_page/archivo-licence.txt)).
