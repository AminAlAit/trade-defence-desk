# The demo page: how to run it

There are two pages:

- **The stage page** (since 17 Dec) is what we showed on 18 Dec. It is the one that opens by default.
- **The M2 page** (since 3 Dec) is the older one, with Bergmann Outdoor. It needs no AI Router.

## The stage page

It reads five real acts, all at once, for four importers. **Read the five acts** starts the reads.
They take between one and four minutes, and the page shows them landing.

| Act | Importer | What the page shows |
|---|---|---|
| 2026/2656 | Lidl | an anti-subsidy duty on goods from China |
| 2026/2311 | Lidl | an anti-dumping duty on goods from Korea |
| 2026/2647 | BASF | a registration: duty may be collected later |
| 2026/2393 | Jack Wolfskin | an anti-dumping duty |
| 2026/2650 | BMW | two duties on the same producers, so it goes to a person |

**The companies are real, their purchases and every euro amount are invented.** None of them took
part in this project.

On a laptop, with Tailscale on and the `.env` file in place:

```
uv sync
uv run --env-file .env tdd demo
```

Online: https://trade-defence-desk.streamlit.app. The reads are shared, so **Start over** clears them
for everyone who has the page open. Add `?page=classic` to the address to see the M2 page.

The public page does not use the team's AI Router. It asks free AI models through a list called
`tdd-combo`: when one does not answer, the next one is asked. The page names the model that answered.
It reads two acts at a time, because free models refuse more at once. When all are busy, it asks again
after 8 seconds. An act without a new read 90 seconds after the click shows its saved read.
It allows five new reads of all acts a day, and the key has a daily limit of its own, because a restart
of the app starts the first count again. After that the page shows only saved reads.
**Saved reads** are marked with their date. To save new ones, with `OMNIROUTE_URL` and `OMNIROUTE_KEY` set:

```
uv run python -m trade_defence_desk.free_reads
```

These free models are not the one in the sealed exam (`glm-5.3`), so the exam results say nothing
about them.

If an act shows an error, click **Fetch it again**. On the public page, BMW's tab **The act's words**
can stay empty until all five reads are done.

## The M2 page: the older demo of 4 Dec

Five minutes in all:

1. **The video, 3 minutes.** `Trade_Defence_Desk_M2_demo.mp4`, 3:05, with a narrator and quiet
   music. Short captions carry the key words and numbers, so it also works without sound. The
   file is not in the repository (too big): ask Amin for it.
2. **Up to 2 minutes, optional.** Suma and Shiar show their own technical work.
3. **Questions.** Give the audience the link to the hosted page, so they can click through it
   themselves.

## The hosted page

https://trade-defence-desk.streamlit.app (the name is picked when the page is deployed).

Anyone with the link can use it. This part is about the M2 page, at
https://trade-defence-desk.streamlit.app/?page=classic. Without the AI Router the sidebar
says **AI Router offline** and the live button is off. Everything else works: the page shows
the answer the model gave earlier, and every check runs on it.

A page nobody opened for a while goes to sleep. Then it shows a button to wake it up, and it
needs about a minute. Open it once before the talk.

### Put it online (Streamlit Community Cloud)

Only the owner of the GitHub repository can do this.

1. Go to share.streamlit.io and sign in with GitHub.
2. **Create app**, then deploy a public app from GitHub.
3. Repository `AminAlAit/trade-defence-desk`, branch `a/demo-app`, main file `streamlit_app.py`. The app
   follows this branch, not `main`, so after a merge bring the branch level with `main`.
4. App URL: `trade-defence-desk`.
5. **Advanced settings:** Python **3.13** (the project needs it; the default is older). With
   no secrets the app shows saved reads. New reads need `OMNIROUTE_URL`, `OMNIROUTE_KEY` and
   `TS_AUTHKEY` there. Never write their values in this repository.
6. **Deploy.** The first build takes a few minutes.
7. Press **Read the five acts** once. All five rows fill in. With no secrets, each one is marked **saved**.
8. Check the M2 page once, at `?page=classic`: the sidebar says **AI Router offline**, the first tab says **8 of 8** and
   **Accepted**, the third tab reads **30** purchase lines, and the fourth tab shows
   **215,720 to 250,120 euros**.

### After every deploy

Streamlit Cloud does not always pick up a push. In **Manage app**, click **Reboot**, wait about
two minutes, then run the check from the repository root:

```
uv run --with playwright python scripts/check_online.py "https://trade-defence-desk.streamlit.app/?page=classic"
```

The script knows only the M2 page, so the address ends in `?page=classic`. It opens the page (and wakes it if it sleeps), then checks the first tab's numbers, that the
sidebar names who made each step, that no part failed to load, and the euro range. It prints
one line per check and ends with **all checks passed**, or exits with an error.

## What the video says

The video was recorded on 3 Dec, with the made-up importer's first 9 purchase lines and simple
stand-ins for the teammates' parts. Since 4 Dec the page uses Suma's importer (30 lines, 8 the
act may cover) and her trained name matcher, and Shiar's row check. The euro range is the same.

**The story first, before any screen of the app.** Thomas is head of customs at Bergmann
Outdoor, a garden and camping importer in Erfurt (both invented). Bergmann buys from factories
in China. Dumping is selling abroad for less than at home; when it harms producers in the EU,
the EU adds an extra duty, a charge the importer pays at customs. Each producer gets its own
rate, written in a long legal act. So when a new act comes out, Thomas has two questions: does
it cover what we import, and what would it cost? The desk answers in four steps, one tab each.

**Then the four steps:**

1. **Read the act.** A real EU act: Regulation (EU) 2026/2393. Python reads its duty table. An
   AI model reads the act again, through the AI Router, and must quote it. **8 of 8** duty rows
   agree, **11 of 11** quotes are found word for word, so the table is accepted. Click a row and
   the act's own words light up: the company, its duty rate and its TARIC code.
2. **Plant a slip.** On purpose, the model's 39,8 becomes 38,9, the way a tired reader swaps two
   digits. **Caught**: Python read 39,8 in the act itself, so the table goes to a person, with
   the reason.
3. **The importer.** Bergmann Outdoor GmbH is made up, with 9 purchase lines. Which ones can
   this act hit at all? Product code and country first, then the producer named on the invoice.
   Whenever the desk is unsure, a person decides. The sidebar, **Who made each step**, shows a
   green tick for the team's own code and a grey mark for a simple stand-in.
4. **What is at stake.** Would cost, at last year's volumes: **215,720 to 250,120 euros**.
   Python's sums, not a forecast. It is a range because a person still has to confirm that the
   producer is the same legal entity as the company in the act, and that the invoice
   declaration is there. **For a person to decide** puts the questions that move the most money
   first.

## Run it on the laptop

Needed only for the live read; the hosted page does everything else.

1. Use the laptop that has the `.env` file with `ROUTER_URL` and `ROUTER_TOKEN`. Never open
   that file on screen.
2. Tailscale on, Surfshark off. The AI Router is reachable only over Tailscale.
3. In the repository:

   ```
   uv sync
   uv run tdd demo --page m2
   ```

   The page opens at http://localhost:8501. If that port is busy, add `--port 8502`.
4. **AI Router reachable** in green means **Read it live with the AI Router** works. A live read
   takes about 100 seconds; the recorded answer stays on screen meanwhile. When it is done, the
   page says whether the live answer agrees with the recorded one.

## If something goes wrong

| What you see | What to do |
|---|---|
| The video does not play | Open the hosted page and click through the four steps above. |
| The hosted page sleeps | Click the button to wake it up and wait about a minute. |
| AI Router offline on the laptop | Skip the live button. The answer was recorded earlier by the same model. |
| "The live read did not work" | The recorded answer stays. Say so and go on. |
| "The live answer differs" | Show it: the checks decide, not the model. |
| The page is blank or stuck | Refresh the browser (F5). Nothing is lost. |

## Words to use

- "would cost, at last year's volumes", never "will cost".
- "the duty rate for (company)", never "the duty is X %".
- "the same legal entity", never "the same company".
- "no matching measure found in the acts we read", never "no duty" or "exempt".
- Never "tax", never "final", never "checked against TARIC".

## What is real and what is invented

Real: the four sample acts, their rates, codes and company names. Invented: Bergmann Outdoor
GmbH, its purchases and every euro amount.
