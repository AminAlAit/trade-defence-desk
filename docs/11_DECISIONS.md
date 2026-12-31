# 11 Decisions

A short log, so nobody has to argue the same point twice.

- To change a decision, add a new row. Never edit an old one.
- "Proposed" means: the plan says so, and the team has not confirmed it yet.
- "Open" means the team still has to settle it.

| ID | Decision | Why | Status |
|---|---|---|---|
| D-01 | EU first. UK and US only as extras. | An EU regulation applies in all 27 countries at once, so "27 countries" would be a trick. The honest unit is the authority that issues the duties. | proposed |
| D-02 | Acts come from the EU's catalogue (Cellar), never from scraping the EUR-Lex website. | EUR-Lex blocks scripts; Cellar answered in 0.3 s `[MEASURED 2026-11-13]`. | proposed |
| D-03 | We never claim "checked against TARIC". | No free structured feed in three attempts `[MEASURED 2026-11-13]`. | proposed |
| D-04 | Python reads tables and the model cross-checks them. Disagreements go to a person. | A naive reading of a grouped cell gives the wrong company the wrong rate `[MEASURED 2026-11-13]`. | proposed |
| D-05 | No number the user sees comes from free model text. | Trust. A wrong but fluent number is the worst output we could produce. | proposed |
| D-06 | The demo is a replay of stored runs, marked "replay", plus the newest act live. | Only about one act every second day arrives, so a purely live demo would often show nothing. | proposed |
| D-07 | One model provider and model for all reported numbers. | One declared setup makes the numbers comparable. | closed by D-24 |
| D-08 | Evaluation: 24 months of acts, 40 practice acts, a sealed exam of 25 acts split by case and run once. Nobody grades their own homework. | 12 months hold too few acts with company tables. | proposed |
| D-09 | One Postgres database for everything, including the model cache. | One path is simpler than three services. | proposed |
| D-10 | Docker Compose and Render. The daily run is a scheduled GitHub Actions job. | Free hosting has no free background workers `[VERIFY]`. | Render part closed by D-26 |
| D-11 | Screens: reuse the prototype's HTML and JS by default. React only if the owner of lane C names what it costs and what is dropped for it. | The prototype is the finished, tested design. | **open**, lane C decides |
| D-12 | Real public acts, synthetic importers. No real customer data, ever. | Privacy, and nothing to leak. | proposed |
| D-13 | The screens are in English. | The cohort and the coaches work in English. | proposed |
| D-14 | The name is "Trade Defence Desk", without "EU". No EU emblem. | It must not look official. | agreed |
| D-15 | Model budget: free tiers, or a small shared budget with a hard cap. The exam runs on one team key. | Cost risk. | closed by D-25 |
| D-16 | PydanticAI, not LangChain or LangGraph. No RAG claim. | We only claim what the project really uses. | proposed |
| D-17 | Every lane owns one model piece that is a Must, with a test set labelled by someone else. | All three want hands-on model work. | agreed |
| D-18 | dbt, Prefect, DVC, Redis, Prometheus, Grafana and Evidently are not on the Must path. | The Must list was about 1.4 times what three people can do. | proposed |
| D-19 | The platform work (repo, Compose, checks, deploy) sits in lane A. The daily job sits in lane B. The exam answers never enter the automatic checks. | Decided on 2026-11-22. | agreed |
| D-20 | We cover anti-dumping and anti-subsidy measures. Safeguards, amendments, corrections, suspensions, undertakings and rates that are not a percentage are shown and sent to a person. No end date is ever computed. | These are the legal states that move money, and the ones we can get right in four weeks. | proposed |
| D-21 | We match the producer named on the invoice, with the invoice declaration, not only the supplier. | The rate follows the producer `[LAW 2026/2393, Art 1(2), 1(3)]`. | proposed |
| D-22 | The story is told through one invented importer, Bergmann Outdoor GmbH, and its head of customs, Thomas. | One company makes every slide and every example concrete. Decided 2026-11-23. | agreed |
| D-23 | The replay runs at a pace we set for the presentation. Not "about a minute". | Decided 2026-11-23. | agreed |
| D-24 | Closes D-07. Every reported number uses `openai/gpt-oss-120b` on Groq, reasoning effort "low", temperature 0, through PydanticAI. The second model for C-16 is `ministral-14b-latest` on Mistral. | On three real acts it got every company row and both grouped cells right, 19 of 20 quotes were found in the act, about 2 seconds per act `[MEASURED 2026-11-24]`. See [07_TECH_STACK.md](07_TECH_STACK.md). | agreed |
| D-25 | Closes D-15. Free tiers during development, each person with their own key. The exam runs once on one team key. A small paid budget only for the whole-act runs of A-13. | The part we send is about 1,000 tokens per act, far below the free limits `[MEASURED 2026-11-24]`. | proposed |
| D-26 | Closes the Render part of D-10. The online desk is the demo page on Streamlit Community Cloud, https://trade-defence-desk.streamlit.app. The API and Postgres run with Docker Compose. After every deploy, `scripts/check_online.py` checks the online page. | It has run online at no cost since 3 Dec and passes the check `[MEASURED 2026-12-06]`. Moving to Render before the freeze would cost about half a day and change nothing in the demo. Decided 2026-12-07. | proposed |
| D-27 | B-08, the product code list, is postponed until after the sealed exam on Fri 11 Dec. Until then the desk does not check product codes against the official list of 8-digit codes. | The feature freeze started on Thu 10 Dec, and the exam runs from the commit tagged `holdout-freeze`. B-08 is about half a day of work, and its "done when" has the verifier use the list. Asked by lane A, decided 2026-12-10. | agreed |
| D-28 | Replaces D-24 for lane A: the extraction agent and the sealed exam use `glm-5.3` through the team's AI Router, temperature 0. | On the four sample acts it read 4 of 4 duty tables like the parser, `openai/gpt-oss-120b` read 3 of 4 `[MEASURED 2026-12-03]`. | in use since 3 Dec |
| D-29 | The sealed exam's second run is the reported one, with the first run next to it. | The first run had 5 technical failures, and `docs/18_WRITTEN_PROMISE.md` allows one more run after that. Decided 2026-12-11. | agreed |
| D-30 | Changes D-06, D-12, D-22 and D-23 for the last presentation: the stage page reads five real acts fresh, with no replay, for Lidl, BASF, Jack Wolfskin and BMW. Their purchases are invented. | Names people know make the cases easy to follow. | shown on 18 Dec |
| D-31 | The page on Streamlit Community Cloud can reach the AI Router over Tailscale, with keys kept in the app's secrets. If the router does not answer, the older demo page shows. | So the audience sees fresh reads on the public page. Decided 2026-12-17. | replaced by D-32 |
| D-32 | Replaces D-31: the public page asks free AI models (`tdd-combo`) with a key and a daily limit of its own, and no longer the team's AI Router. Saved reads with their date show when no new read is possible. | Anyone with the link could use the private router. Decided 2026-12-27. | in use |
| D-33 | A new first page shows every daily check and the new acts it found, each read twice. Its importers are made up. The two older pages stay at `?page=stage` and `?page=classic`. | So visitors see what the app does each day, not only five fixed acts. Decided 2026-12-29. | in use |
| D-34 | The reading window shows what each step of a read found, with the AI model's own answer next to Python's. An exception to AI rule 1. | So visitors can see that a read is real and check it. Decided 2026-12-30. | in use |
| D-34 | `qa/` checks the running app in a real browser, on the laptop and online, before a merge and after a deploy. | The other tests don't open a page, so they miss what a visitor sees. Decided 2026-12-30. | in use |
| D-35 | A page "How it's built" shows the two daily jobs, how failures are handled, the data model, the tests and what we would change. The first page keeps its plain words. | Technical readers found one line on the engineering. Decided 2026-12-31. | in use |
| D-36 | Each new act shows from when it is in force, the customs codes and Python's rates with their codes. The dates come from the EU's catalogue and are asked for again every day. | An importer looks for exactly these, and a later act can end an older one. Decided 2026-12-31. | in use |
| D-37 | One visit can start 5 new reads. The browser checks show saved results online. | All visitors share the 25 new reads of a day. Decided 2026-12-31. | in use |
| D-38 | The reading window keeps the last read of an act for the whole visit. Only "Read it again" starts a new one. A read without an answer stays in the list, and the newest answer shows instead. | Visitors lost their own result when they closed the window, and used up new reads by opening it. Decided 2026-12-31. | in use |

"Proposed" rows were put to the team at the kickoff on Mon 23 Nov. Once the team has
confirmed a row, change its status to "agreed" in a pull request.

## Open questions

### For the coaches

1. The exact dates, length and format of the final presentation.
2. The grading rubric: individual parts, or team only?
3. Are some tools required?
4. The rules on AI coding assistants for the capstone.
5. Is there a model budget or a course key for capstone teams?

### For a real customs person (issue X-07)

1. What matters most: euros on purchase lines, or the days of warning?
2. How do you hear about new acts today, and how late?
3. Would you act on a name match that a person confirmed in a tool, if there is a log?

## Later

Ideas the scope guard parked. Add the date and who asked.

| Date | Idea | Asked by |
|---|---|---|
| | | |
