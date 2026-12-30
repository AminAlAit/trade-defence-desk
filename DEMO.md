# How to run the app

Online: https://trade-defence-desk.streamlit.app. A page nobody opened for a while goes to sleep. It
then shows a button to wake it up, and needs about a minute.

On a laptop:

```
uv sync
uv run tdd demo
```

The page opens at http://localhost:8501. If that port is busy, add `--port 8502`.
It works without any key: it then shows saved reads. For new reads, put `OMNIROUTE_URL` and
`OMNIROUTE_KEY` in `.env` and run `uv run --env-file .env tdd demo`.

## The three pages

| Page | Online | On a laptop | What it shows |
|---|---|---|---|
| First page | the plain address | `tdd demo` | the new acts of the EU, and five examples from start to finish |
| Presentation page, 18 Dec 2026 | `?page=stage` | `tdd demo --page stage` | five acts read at the same time, for four importers |
| Older demo, 4 Dec 2026 | `?page=classic` | `tdd demo --page m2` | one act in four steps, for the made-up company Bergmann Outdoor |

The importers' purchases and all euro amounts are made up on every page. The presentation page uses
the names of four real companies: Lidl, BASF, Jack Wolfskin and BMW. None of them took part.

On a laptop, the two older pages read acts through `ROUTER_URL` and `ROUTER_TOKEN` instead. Without
them, the older demo shows a saved answer.

## New reads and saved reads

The public page asks free AI models through a list called `tdd-combo`. When one does not answer, the
list asks the next one. The page names the model that answered.

- The page reads two acts at a time, because free models refuse more at once. When all are busy, it
  asks again after 8 seconds.
- If there is no answer 90 seconds after the click, the page shows the saved read of that act, with
  its date.
- All visitors together can start 25 new reads a day. The key has a daily limit of its own, because a
  restart of the app starts the first count again.

To save new reads for the repository, with `OMNIROUTE_URL` and `OMNIROUTE_KEY` set:

```
uv run python -m trade_defence_desk.free_reads
uv run python -m trade_defence_desk.desk_runs    # what the page shows behind each step
```

These free models are not the one in our test (`glm-5.3`), so the test results say nothing about them.

## The list of new acts

`.github/workflows/daily.yaml` looks for new acts once a day. After each run,
`.github/workflows/feed.yaml` reads the new acts twice, with Python and with the AI model, and writes
the result to `feed.json` on the branch `desk-data`. The first page takes the list from there. If it
can't, it uses the copy in `src/trade_defence_desk/desk_page/feed.json`.

For the AI model, the workflow needs three secrets: `TS_AUTHKEY`, `OMNIROUTE_URL` and
`OMNIROUTE_KEY`. Put them in the environment `feed` of the GitHub repository (Settings, Environments),
and allow only the branch `main` to use it. As plain repository secrets, everyone who can push a
branch could read them. Use other keys than the app does, so visitors can't use up the workflow's
reads. Without the secrets, the workflow still records the daily checks and what Python read.

## Put it online

Only the owner of the GitHub repository can do this, on share.streamlit.io.

1. **Create app**, then deploy a public app from GitHub.
2. Repository `AminAlAit/trade-defence-desk`, branch `a/demo-app`, main file `streamlit_app.py`. The
   app follows this branch, not `main`, so after a merge bring the branch level with `main`.
3. **Advanced settings:** Python **3.13**. For new reads, add `OMNIROUTE_URL`, `OMNIROUTE_KEY` and
   `TS_AUTHKEY` as secrets. Never write their values in this repository.
4. **Deploy.** The first build takes a few minutes.

Streamlit Cloud does not always pick up a push. If the page looks old, open **Manage app** and click
**Reboot**.

## Check the app in a browser

`qa/` holds the browser checks: every number and quote against the EU's own text, every button, all
screen sizes, the keyboard, loading time, and what happens when a service is missing. It needs Chrome
or Edge.

```
uv run --group qa python -m qa.sweep
uv run --group qa python -m qa.sweep https://trade-defence-desk.streamlit.app
```

The first line starts the app and checks it on the laptop, in about 7 minutes. The second one checks
the app online and uses up to 8 of the 25 AI reads a day.

- `--only facts,words` runs some groups: words, facts, clicks, reading, sizes, access, load, trouble.
- `--new-read` also waits for one new read by the AI models.

Each check prints one line. `qa/report/index.html` has the result with a picture of each fault, until
the next run replaces it. The command ends with exit code 1 when a check failed.
