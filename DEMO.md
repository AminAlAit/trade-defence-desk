# The M2 demo: how to run and present it

One page, four tabs, about five minutes. Anyone in the team can present it.

## Before the talk (5 minutes)

1. Use the laptop that has the `.env` file with `ROUTER_URL` and `ROUTER_TOKEN`. Never open
   that file on screen.
2. Tailscale on, Surfshark off. The AI Router is reachable only over Tailscale.
3. In `team_repo`, on the demo branch:

   ```
   uv sync
   uv run tdd demo
   ```

   The page opens at http://localhost:8501. If that port is busy: `uv run tdd demo --port 8502`.
4. Look at the sidebar. **AI Router reachable** in green means the live read can run.
   **AI Router offline** means the page shows the recorded answer only. The demo still works.
5. Zoom the browser so the duty table fits the screen (Ctrl and minus).

## The talk

**Start the live read first.** It takes about 100 seconds. Talk over it.

### 1. Read the act (about 90 s)

- Click **Read it live with the AI Router**. A progress bar appears. The recorded answer
  stays on screen meanwhile.
- Say: "This is a real EU act, Regulation 2026/2393. Python reads the duty table. The model
  reads the act again and must quote it. A row counts only when both agree."
- Point at the numbers: **8 of 8** rows agree, **11 of 11** quotes found word for word.
- Click the row **88CB**. Below the table, the act's own words light up: the company, its
  rate and its code.
- When the bar is done: "The live answer is the same as the recorded one." If it differs,
  the page says how. That is fine to show: it is why the checks exist.

### 2. Plant a slip (about 30 s)

- Open **2. Plant a slip**. The rate 39,8 already says 38,9: a tired reader's swap.
- Click **Plant the slip**. The page says **Caught**: the parser read 39,8, the model's
  reading says 38,9, so the table goes to a person.
- Click **Undo the slip**.

### 3. The importer (about 45 s)

- Open **3. The importer**. "Bergmann Outdoor GmbH is made up. Its purchase lines are
  checked: can this act hit the line at all? Product code and country first, then the name
  of the producer on the invoice."
- Point at the sidebar, **Who made each step**: a green tick is a teammate's code, a grey
  mark is a stand-in that only asks a person when unsure.

### 4. What is at stake (about 45 s)

- Open **4. What is at stake**. With the stand-ins: **215,720 to 250,120 euros**.
- Say: "Would cost, at last year's volumes. Not a forecast. It is a range because a person
  still has to answer two questions: is the producer the same legal entity as the company in
  the act, and is the invoice declaration there?"
- Point at **For a person to decide**: the questions that move the most money come first.

## If something goes wrong

| What you see | What to do |
|---|---|
| AI Router offline | Skip the live button. Say the answer was recorded earlier by the same model. |
| "The live read did not work" | The recorded answer stays. Say so and go on. |
| "The live answer differs" | Show it: the checks decide, not the model. |
| The page is blank or stuck | Refresh the browser (F5). Nothing is lost. |
| Port busy | `uv run tdd demo --port 8502` |

## Words to use on stage

- "would cost, at last year's volumes", never "will cost".
- "the duty rate for (company)", never "the duty is X %".
- "the same legal entity", never "the same company".
- "no matching measure found in the acts we read", never "no duty" or "exempt".
- Never "tax", never "final", never "checked against TARIC".

## What is real and what is invented

Real: the four sample acts, their rates, codes and company names. Invented: Bergmann Outdoor
GmbH, its purchases and every euro amount.
