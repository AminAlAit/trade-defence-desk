"""
The stage page. Start it with: uv run --env-file .env tdd demo

Start, Germany, one page per company, and the hand-over. The logic is in stage.py and the five
reads in stage_reads.py; this file only draws them.
"""

from __future__ import annotations

import html
import re
import time

import streamlit as st

from trade_defence_desk import demo, stage, stage_reads

STATUS = {
    "reading": ("●", "Reading now"),
    "accepted": ("✓", "Accepted"),
    "to_person": ("!", "To a person"),
    "registered": ("i", "Registered: duty may be collected later"),
    "failed": ("✗", "Read failed: try again"),
}
STEP = {
    "waiting": "Fetching the act",
    "fetched": "Fetched",
    "python_read": "Python read the table",
    "ai_reading": "AI reading",
}
TIER = {
    "identical": "✓ same name",
    "very_likely": "✓ very likely the same",
    "uncertain": "? a person decides",
    "no_match": "no name matches: all other imports",
}
NOT_FOUND = "no matching measure found in the acts we read"
PART = "? a person decides: the act covers part of this code"
PRODUCT = {
    "taric_listed": "✓ yes: TARIC code in the act",
    "cn_listed": "✓ yes: product code in the act",
    "ex_code_needs_taric": PART,
    "ex_code_without_taric": PART,
}
PYTHON_HELP = "the duty rate for the producer, on the net, free-at-Union-frontier price"
NUMBERS = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six"}
SHORT = {"registered": "Registered", "failed": "Read failed"}
REGISTERS = "This act registers imports. It sets no duty rate yet."
WAITING = "Euros appear when both reads agree."
AI_STEP = {
    "waiting": "The AI model reads the act",
    "reading": "The AI model is reading the act",
    "landed": "The AI model read the act",
    "failed": "The AI model gave no answer",
}
FRESH = 3  # seconds a landing stays highlighted

# one palette per mode; the CSS below only names these
LIGHT = {
    "paper": "#F6F4EE",
    "ink": "#172033",
    "muted": "#4B5563",
    "faint": "#6B7588",
    "line": "#E2DED3",
    "rule": "#172033",
    "goods": "#3A4458",
    "tag": "#FFFFFF",
    "card": "transparent",
    "card-line": "#17203333",
    "card-hover": "#FFFFFF",
    "card-hover-line": "#172033",
    "shadow": "#17203333",
    "button": "transparent",
    "button-line": "#17203333",
    "hover": "#9C4F0E",
    "primary": "#172033",
    "primary-ink": "#FFFFFF",
    "board": "#172033",
    "board-edge": "#172033",
    "board-line": "#2A3550",
    "board-row": "#22304A",
    "board-mine": "#2A3A5C",
    "board-muted": "#9AA5B8",
    "amber": "#F2A541",
    "green": "#2E7D4F",
    "red": "#B3261E",
    "wash": "#FCE2B0",
    "quote": "#FDFCF9",
    "mark": "#FCE2B0",
    "mark-ink": "#172033",
}
DARK = {
    **LIGHT,
    "paper": "#0D1220",
    "ink": "#E6EAF2",
    "muted": "#A7B1C2",
    "faint": "#66728A",
    "line": "#2C3650",
    "rule": "#8D9AB3",
    "goods": "#C5CEDC",
    "tag": "#151C2C",
    "card": "#121928",
    "card-line": "#2C3650",
    "card-hover": "#18213A",
    "card-hover-line": "#F2A541",
    "shadow": "#00000066",
    "button": "#151C2C",
    "button-line": "#3A4766",
    "hover": "#F2A541",
    "primary": "#F2A541",
    "primary-ink": "#172033",
    "board": "#18233A",
    "board-edge": "#34446A",
    "green": "#3FA36B",
    "red": "#E0574F",
    "wash": "#4A3A1C",
    "quote": "#121A2A",
    "mark": "#5C4520",
    "mark-ink": "#FFF1D6",
}
CSS = """
#MainMenu, footer, header[data-testid="stHeader"], [data-testid="stToolbar"],
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"] {display: none !important;}
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {background: var(--paper);
  color: var(--ink);}
.block-container {padding-top: 1.6rem; max-width: 1560px;}
.stMarkdown p, .stMarkdown div, .stMarkdown td, .stMarkdown th, .stMarkdown span,
.stButton button p, summary p {font-family: Arial, sans-serif;}
.stMarkdown p, .stMarkdown div, .stMarkdown td, .stMarkdown th {font-size: 22px; line-height: 1.4;
  color: var(--ink);}

/* Streamlit's own widgets */
.stButton button {background: var(--button); border: 1px solid var(--button-line);}
.stButton button p {font-size: 22px; font-weight: 700; color: var(--ink);}
.stButton button:hover:not(:disabled) {border-color: var(--hover);}
.stButton button:hover:not(:disabled) p {color: var(--hover);}
.stButton button:disabled {opacity: 0.4; background: var(--button);
  border: 1px solid var(--button-line);}
.stButton button[kind="primary"], .stButton button[kind="primary"]:hover {
  background: var(--primary); border-color: var(--primary) !important;}
.stButton button[kind="primary"] p, .stButton button[kind="primary"]:hover p {
  color: var(--primary-ink);}
[data-testid="stExpander"] details {border-color: var(--line); background: transparent;}
[data-testid="stExpander"] summary, [data-testid="stExpander"] details[open] > summary,
[data-testid="stExpander"] summary:hover {background: var(--card) !important;}
[data-testid="stExpander"] summary p {font-size: 20px; color: var(--ink);}
[data-testid="stExpander"] summary svg {color: var(--ink); fill: var(--ink);}
[data-testid="stExpander"] summary:hover p, [data-testid="stExpander"] summary:hover svg {
  color: var(--hover); fill: var(--hover);}
.stApp label p {color: var(--ink); font-size: 18px; font-family: Arial, sans-serif;}

/* roles: one look per kind of information, on paper and on the dark boards */
.stMarkdown .tdd-title {font-family: Georgia, serif; font-size: 48px; font-weight: 700;
  line-height: 1.15;}
.stMarkdown .tdd-lead {font-size: 26px; color: var(--muted); margin: 4px 0 14px;}
.stMarkdown .tdd-company {font-family: Georgia, serif; font-size: 40px; font-weight: 700;
  line-height: 1.2;}
.stMarkdown .tdd-head {font-family: Georgia, serif; font-size: 28px; margin: 26px 0 8px;}
.stMarkdown .r-goods {font-family: Georgia, serif; font-style: italic; color: var(--goods);}
.stMarkdown .tdd-company .r-goods {font-weight: 400;}
.stMarkdown .tdd-company.page {margin-top: 20px;}
.stMarkdown .r-act {font-family: "Courier New", monospace; font-weight: 700; font-size: 0.9em;
  letter-spacing: 0.02em; color: var(--ink); background: var(--tag); border: 1.5px solid
  var(--rule); border-radius: 4px; padding: 0 0.35em; white-space: nowrap;}
.stMarkdown .r-origin {font-family: Arial, sans-serif; font-weight: 700; font-size: 0.72em;
  letter-spacing: 0.12em; text-transform: uppercase; color: var(--muted);}
.stMarkdown td.r-origin {font-size: 16px; padding-top: 10px;}
.stMarkdown .r-date {font-family: "Courier New", monospace; font-size: 19px; color: var(--muted);}
.stMarkdown .tdd-small {font-size: 18px; color: var(--muted); font-variant-numeric: tabular-nums;}
.stMarkdown .r-money {font-family: Georgia, serif; font-weight: 700;}
.stMarkdown td.code {font-family: "Courier New", monospace; font-weight: 700; white-space: nowrap;}
.stMarkdown .tdd-foot {font-size: 16px; color: var(--muted); border-top: 1px solid var(--line);
  margin-top: 36px; padding-top: 10px;}
.stMarkdown .tdd-foot b, .stMarkdown .tdd-hand td:first-child {color: var(--ink);
  font-weight: 700;}

/* company cards: the whole card is the click */
[class*="st-key-card-"] {position: relative; padding-bottom: 18px !important;
  background: var(--card); border-color: var(--card-line) !important;
  transition: border-color .15s, box-shadow .15s, background .15s;}
[class*="st-key-card-"]:hover {border-color: var(--card-hover-line) !important;
  background: var(--card-hover); box-shadow: 0 3px 14px var(--shadow);}
[class*="st-key-open-"] {position: absolute !important; inset: 0; z-index: 2; margin: 0 !important;}
[class*="st-key-open-"] div, [class*="st-key-open-"] button {width: 100% !important;
  height: 100% !important;}
[class*="st-key-open-"] button {opacity: 0; cursor: pointer;}
.stMarkdown .card-goods {margin: 2px 0 12px;}
.stMarkdown .card-acts {display: flex; flex-wrap: wrap; gap: 6px 26px;}
.stMarkdown .card-acts span.r-origin {margin-right: 8px;}

/* the dark boards */
.tdd-board, .tdd-strip, .tdd-euro {background: var(--board); border: 1px solid var(--board-edge);
  border-radius: 10px;}
.tdd-board {padding: 12px 22px; margin-bottom: 14px;}
.stMarkdown .tdd-board .top, .stMarkdown .tdd-strip .top {display: flex;
  justify-content: space-between; color: var(--amber); font-weight: 700; letter-spacing: 0.08em;}
.stMarkdown .tdd-board .top span {color: var(--amber);}
.tdd-board table {width: 100%; border-collapse: collapse;}
.stMarkdown .tdd-board th {color: var(--board-muted); font-size: 16px; text-align: left;
  padding: 4px 8px; border: none;}
.stMarkdown .tdd-board td {border: none; border-top: 1px solid var(--board-line); padding: 6px 8px;
  color: #FFFFFF; font-family: "Courier New", monospace;}
.tdd-board tr.mine td {background: var(--board-row);}
.stMarkdown .tdd-board .r-goods, .stMarkdown .tdd-strip .r-goods {font-family: "Courier New",
  monospace; font-style: normal; color: #FFFFFF;}
.stMarkdown .tdd-board .r-act, .stMarkdown .tdd-strip .r-act {color: var(--amber);
  background: transparent; border-color: #F2A54180;}
.stMarkdown .tdd-board .r-origin, .stMarkdown .tdd-strip .r-origin {color: var(--board-muted);}
.stMarkdown .tdd-board .r-company, .stMarkdown .tdd-strip .r-company {font-family: "Courier New",
  monospace; font-weight: 700; color: #FFFFFF;}
.stMarkdown .tdd-strip {padding: 8px 18px;}
.stMarkdown .tdd-strip .top {margin-bottom: 4px; font-size: 20px;}
.stMarkdown .tdd-strip .line {display: grid; grid-template-columns: 8em 10em 1fr;
  align-items: center; padding: 3px 6px; border-radius: 6px; font-size: 20px;}
.tdd-strip .line > span {justify-self: start;}
.tdd-strip .mine {background: var(--board-mine);}

/* status chips: the same box for every state, so they line up */
.stMarkdown span.st {display: inline-block; padding: 0 10px; border-radius: 6px;
  border: 2px solid transparent; font-weight: 700; font-family: Arial, sans-serif;
  font-size: 18px; line-height: 1.5; white-space: nowrap;}
.stMarkdown span.st-reading {color: var(--amber); background: #F2A5411F;}
.stMarkdown span.st-accepted {background: #2E7D4F; color: #FFFFFF;}
.stMarkdown span.st-to_person {background: var(--amber); color: #172033;}
.stMarkdown span.st-registered {border-color: #FFFFFF; color: #FFFFFF;}
.stMarkdown span.st-failed {background: #B3261E; color: #FFFFFF;}
.flip {animation: tdd-flip 0.9s ease-out;}
@keyframes tdd-flip {from {background: #F2A541; color: #172033;}}
.dot {color: var(--amber); animation: tdd-pulse 1.6s ease-in-out infinite;}
@keyframes tdd-pulse {50% {opacity: 0.3;}}
.landed {animation: tdd-land 1.5s ease-out;}
@keyframes tdd-land {from {background: var(--wash);} to {background: transparent;}}

/* one act on a company page */
.tdd-act {border-left: 6px solid var(--amber); padding-left: 20px; margin: 34px 0 10px;}
.stMarkdown .tdd-act .tdd-head {margin-top: 0;}
.stMarkdown .act-title {font-weight: 700;}
.stMarkdown .tdd-note {margin: 10px 0 6px;}
.tdd-table {width: 100%; border-collapse: collapse; margin: 10px 0;}
.stMarkdown .tdd-table th, .stMarkdown .tdd-table td {border: 1px solid var(--line);
  padding: 6px 10px; text-align: left;}
.stMarkdown .tdd-table th {border-bottom: 2px solid var(--rule); vertical-align: bottom;}
.stMarkdown .tdd-table td {vertical-align: top;}
.tdd-steps {margin-top: 8px;}
.tdd-steps div {margin: 2px 0;}
.tdd-steps .ic {display: inline-block; width: 1.3em; text-align: center;}
.stMarkdown .tdd-steps .muted {color: var(--faint);}
.tdd-band {border: 3px solid var(--ink); border-radius: 10px; padding: 14px 22px;
  margin: 14px 0 6px; min-height: 132px; box-sizing: border-box;}
.band-reading {border-color: var(--amber) !important;}
.band-accepted {border-color: var(--green) !important;}
.band-to_person {background: var(--amber); border-color: var(--amber) !important;}
.stMarkdown .band-to_person div, .stMarkdown .band-to_person b {color: #172033;}
.band-failed {border-color: var(--red) !important;}
.tdd-band b {font-size: 26px;}
.tdd-euro {padding: 16px 24px; min-height: 206px; box-sizing: border-box;}
.tdd-euro.landed {animation: tdd-euro-land 1.5s ease-out;}
@keyframes tdd-euro-land {from {background: #F2A541;} to {background: var(--board);}}
.stMarkdown .tdd-euro div {color: #FFFFFF;}
.stMarkdown .tdd-euro .kicker {color: var(--amber); font-weight: 700; font-size: 20px;
  letter-spacing: 0.04em;}
.stMarkdown .tdd-euro .big {font-family: Georgia, serif; font-weight: 700; font-size: 68px;
  line-height: 1.15; margin: 4px 0;}
.stMarkdown .tdd-euro .none {color: #C3CBD8; margin-top: 6px;}
.tdd-euro:has(.none) {display: flex; flex-direction: column;}
.stMarkdown .tdd-euro:has(.none) .none {margin: auto 0; font-size: 22px;}
.tdd-quote {background: var(--quote); border: 1px solid var(--line);
  border-left: 5px solid var(--amber); border-radius: 10px; padding: 16px 20px; line-height: 1.65;}
.tdd-quote mark {background: var(--mark); color: var(--mark-ink); padding: 1px 3px;
  border-radius: 4px;}
.stMarkdown .tdd-hand td:first-child {width: 220px;}
@media (max-width: 1500px) {
  .stButton button {padding-left: 10px; padding-right: 10px;}
  .stButton button p {font-size: 18px;}
  .stMarkdown .tdd-board td {font-size: 19px;}
  .stMarkdown .tdd-lines td {font-size: 19px;}
  .stMarkdown .tdd-lines th {font-size: 18px;}
}
"""

st.set_page_config(
    page_title="Trade Defence Desk", layout="wide", initial_sidebar_state="collapsed"
)
demo.load_env()


# ------------------------------------------------------------------ shared pieces


@st.cache_resource
def _board() -> stage_reads.Board:
    return stage_reads.Board()


@st.cache_resource(show_spinner=False)
def _checks(key: str, celex: str, attempt: int, _fetched: stage.Fetched) -> stage.Checks:
    return stage.check(key, _fetched)


def _html(text: str) -> None:
    st.markdown(text, unsafe_allow_html=True)


def _e(text) -> str:
    return html.escape(str(text))


def _comma(seconds: float) -> str:
    return f"{seconds:.1f}".replace(".", ",")


def _count(n: int, word: str) -> str:
    return f"{n} {word}" + ("" if n == 1 else "s")


def _money(amount) -> str:
    return f"{amount:,.0f}".replace(",", "\u00a0")


def _between(low, high) -> str:
    """
    Euros with a space between thousands: 66 360 euros, next to rates like 28,8 %.
    """
    if low is None or high is None:
        return ""
    if low == high:
        return f"{_money(low)}\u00a0euros"
    return f"{_money(low)} to {_money(high)}\u00a0euros"


def _act_tag(number: str) -> str:
    return f'<span class="r-act">{_e(number)}</span>'


def _origin(code: str) -> str:
    return f'<span class="r-origin">{_e(stage.ORIGINS.get(code, code))}</span>'


def _go(**params) -> None:
    if _dark():  # the mode rides along, so a refresh keeps it
        params["theme"] = "dark"
    st.query_params.from_dict(params)


def _dark() -> bool:
    return st.query_params.get("theme") == "dark"  # the URL is the one place the mode lives


def _flip_dark() -> None:
    if st.session_state["dark-toggle"]:
        st.query_params["theme"] = "dark"
    elif "theme" in st.query_params:
        del st.query_params["theme"]


def _style() -> None:
    colours = DARK if _dark() else LIGHT
    palette = ":root {" + " ".join(f"--{k}: {v};" for k, v in colours.items()) + "}"
    _html(f"<style>{palette}{CSS}</style>")


def _start_country(code: str) -> None:
    _board().start()
    _go(country=code)


def _start_here() -> None:
    _board().start()


def _start_over() -> None:
    _board().reset()
    _go()


def _fresh(read: stage_reads.Read | None) -> bool:
    if read is None:
        return False
    if read.finished:
        return time.time() - read.finished < FRESH
    return time.time() - read.started < FRESH


def _table(head: list, rows: list[list], cls: str = "tdd-table") -> str:
    """
    A plain HTML table. A head cell may be (label, tooltip); a cell may be (text, css class).
    """
    ths = ""
    for h in head:
        label, tip = h if isinstance(h, tuple) else (h, "")
        ths += f'<th title="{_e(tip)}">{_e(label)}</th>' if tip else f"<th>{_e(label)}</th>"
    trs = ""
    for row in rows:
        cells = [c if isinstance(c, tuple) else (c, "") for c in row]
        trs += "<tr>" + "".join(f'<td class="{k}">{_e(t)}</td>' for t, k in cells) + "</tr>"
    return f'<table class="{cls}"><tr>{ths}</tr>{trs}</table>'


def _foot(sources: list | None = None) -> None:
    def mark(name: str) -> str:
        if not sources:
            return ""
        mine = [s for s in sources if s.by.startswith(name)]
        return " ✓" if mine and all(s.real for s in mine) else " (stand-in)"

    _html(
        f'<div class="tdd-foot">Reading and checks: <b>Amin</b>{" ✓" if sources else ""} · '
        f"Purchase lines and name check: <b>Suma</b>{mark('Suma')} · "
        f"Row and product checks: <b>Shiar</b>{mark('Shiar')}</div>"
    )


def _rehearsal() -> None:
    left, right = st.columns([6, 1], vertical_alignment="center")
    with left.expander("For rehearsals"):
        st.button("Start over", key="start-over", on_click=_start_over)
    right.toggle("Dark mode", value=_dark(), key="dark-toggle", on_change=_flip_dark)


def _footer() -> None:
    _foot()
    _rehearsal()


def _status(read: stage_reads.Read | None) -> tuple[str, str, str]:
    if read is None:
        return "reading", "", "Not started"
    if read.status == "reading":
        if read.slow:
            return "reading", "◔", "Taking longer, still reading"
        return "reading", "●", STEP[read.stage]
    icon, label = STATUS[read.status]
    return read.status, icon, label


# ------------------------------------------------------------------ the arrivals board


@st.fragment(run_every=1)
def _arrivals(acts: tuple[str, ...]) -> None:
    """
    The full board on the Germany screen, one short strip on a company page.
    """
    board = _board()
    reads = board.state()
    if bool(reads) != st.session_state.get("started", False):
        st.rerun()  # started or reset in another tab: draw the screen again
    rows = strip = ""
    for celex in stage.all_acts():
        act, read = stage.ACTS[celex], reads.get(celex)
        status, icon, label = _status(read)
        flip = " flip" if _fresh(read) else ""
        short = _e(SHORT.get(status, label))
        chip = f'<span class="st st-{status}{flip}" title="{_e(label)}">{icon} {short}</span>'
        full = f'<span class="st st-{status}{flip}">{icon} {_e(label)}</span>'
        who = f'<span class="r-company">{_e(stage.company(act.company).name)}</span>'
        mine = "mine" if celex in acts else ""
        strip += f'<div class="line {mine}">{_act_tag(act.number)}{who}{chip}</div>'
        goods = f'<span class="r-goods">{_e(act.product)}</span>'
        cells = [_act_tag(act.number), goods, _origin(act.origin), who, full]
        rows += f'<tr class="{mine}">' + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
    if acts:
        top = f'<div class="top">ARRIVALS · {_e(board.summary())}</div>'
        _html(f'<div class="tdd-strip">{top}{strip}</div>')
        return
    head = "".join(f"<th>{h}</th>" for h in ["Act", "Goods", "From", "Company", "Status"])
    _html(
        f'<div class="tdd-board"><div class="top"><span>ARRIVALS</span>'
        f"<span>{_e(board.summary())}</span></div>"
        f"<table><tr>{head}</tr>{rows}</table></div>"
    )


# ------------------------------------------------------------------ one act on a company page


def _steps(read: stage_reads.Read | None) -> str:
    f = read.fetched if read else None
    landed = read is not None and read.verdict is not None
    failed = read is not None and read.stage == "failed"
    ai = "✗" if failed else ("✓" if landed else '<span class="dot">●</span>')
    now = "landed" if landed else "failed" if failed else "reading"
    if read is None:
        ai, now = "○", "waiting"
    if f is None:
        python = ("○", "Python reads the duty table", "")
    elif f.refusal:
        python = ("!", "Python could not read the duty table", "a person reads it")
    else:
        python = ("✓", "Python read the duty table", _count(len(f.rows), "row"))
    steps = [
        (
            "✓" if f else "○",
            "Fetched from the EU Publications Office",
            f"{_comma(f.seconds)} s" if f else "",
        ),
        python,
        (
            ai,
            AI_STEP[now],
            "reading now" if now == "reading" else "",
        ),
        ("✓" if landed else "○", "Compare the two reads", ""),
        ("✓" if landed else "○", "Find every quote in the act", ""),
    ]
    out = ""
    for icon, text, note in steps:
        muted = ' class="muted"' if icon == "○" else ""
        small = f' <span class="tdd-small">{_e(note)}</span>' if note else ""
        out += f'<div{muted}><span class="ic">{icon}</span> {_e(text)}{small}</div>'
    return f'<div class="tdd-steps">{out}</div>'


def _band(read: stage_reads.Read | None) -> str:
    fresh = " landed" if read and _fresh(read) and read.stage in ("done", "failed") else ""
    if read is None:
        body = (
            "<b>○ Not started</b><div>Start the reads to fetch the act and ask the AI model.</div>"
        )
        return f'<div class="tdd-band band-reading">{body}</div>'
    if read.status == "reading":
        ready = "Python's table is ready." if read.fetched else "The act is on its way."
        if read.slow:
            ready = "This read is taking longer than usual. " + ready
        body = f"<b>● The AI model is reading the act.</b><div>{ready}</div>"
        return f'<div class="tdd-band band-reading">{body}</div>'
    if read.status == "failed":
        body = f"<b>✗ This read did not come back</b><div>{_e(read.reason)}</div>"
        if read.fetched is not None:
            body += "<div>Nothing from this read is shown.</div>"
        return f'<div class="tdd-band band-failed{fresh}">{body}</div>'
    v = read.verdict
    assert v is not None
    model = getattr(v.outcome.extraction, "model", None)
    by = ", ".join(["New read", *([model] if model else []), f"{read.seconds:.0f} s"])
    by = f'<div class="tdd-small">{_e(by)}</div>'
    if v.status == "registered":
        body = (
            "<b>i Registered: duty may be collected later</b><div>This act sets no duty rate "
            "yet. Customs registers these imports, so duty may be collected on them later."
            "</div><div>Both reads agree: no duty rows. No euros summed.</div>"
        )
    elif v.status == "to_person":
        body = f"<b>! To a person</b><div>{_e(v.reason)}</div>"
    else:
        t = v.tally
        agree = "agrees" if t.rows == 1 else "agree"
        quotes = f" · {t.quotes_found} of {t.quotes} quotes found word for word" if t.quotes else ""
        body = (
            f"<b>✓ Accepted</b><div>{t.rows_agree} of {_count(t.rows, 'row')} {agree}{quotes}</div>"
        )
    return f'<div class="tdd-band band-{v.status}{fresh}">{body}{by}</div>'


def _until(note: str) -> str:
    if note.startswith("Ask the supplier"):
        return "the supplier confirms the invoice declaration"
    if note.startswith("Is "):
        return "a person confirms the producer's name"
    return "a person settles the invoice declaration"


def _no_euros(key: str, read: stage_reads.Read | None) -> str:
    if read is None or read.status == "reading":
        return WAITING
    if read.status == "failed":
        return "No euros summed: the AI model gave no answer yet."
    v = read.verdict
    assert v is not None
    if v.status == "registered":
        return "No euros summed: this act sets no duty rate yet."
    if v.status == "to_person":
        return "No euros summed until a person reads this act."
    return "No euros summed. " + (
        v.reason or f"No purchase line of {stage.company(key).name} is covered by this act."
    )


def _euros(key: str, read: stage_reads.Read | None) -> str:
    """
    The euro box, drawn from the start so the page does not move when a read lands.
    """
    v = read.verdict if read else None
    fresh = " landed" if v and _fresh(read) else ""
    if v is not None and v.status == "accepted" and v.low is not None:
        notes = sorted({_until(s.note) for s in v.stakes if s.counted and s.low != s.high})
        why = f" A range until {' and '.join(notes)}." if notes else ""
        lines = _count(v.counted, "line")
        middle = (
            f'<div class="big">{_e(_between(v.low, v.high))}</div><div>For {lines}.{_e(why)}</div>'
        )
    else:
        middle = f'<div class="none">{_e(_no_euros(key, read))}</div>'
    kicker = '<div class="kicker">Would cost, at last year\'s volumes</div>'
    return f'<div class="tdd-euro{fresh}">{kicker}{middle}</div>'


def _quote(act: demo.Act, views: list[demo.RowView], view: demo.RowView) -> str:
    """
    Found when the row's names and rate stand word for word in the act's own text.
    """
    marked = " ".join(line for _, lines in demo.quotes(act, views, view) for line in lines)
    # one name can sit inside another ("Changde X Co" and "X Co"): its marks nest
    spans = [re.sub(r"</?mark>", "", m) for m in re.findall(r"<mark>(.*?)</mark>", marked)]
    needles = [html.escape(n) for n in [*view.names, view.rate_text] if n]
    found = all(any(n in span for span in spans) for n in needles)
    return "found" if found else "not found"


def _ai_cells(read: stage_reads.Read, row: dict) -> tuple[str, str]:
    if read.verdict is None:
        return ("reading", "") if read.status == "reading" else ("no answer", "")
    views = read.verdict.rows
    same = [v for v in views if (v.code, v.company) == (row["code"], row["company"])]
    if not same:
        return "not in the AI read", ""
    view = same[0]
    ai = f"{view.rate}, agrees" if view.accepted else "differs"
    assert read.fetched is not None
    return ai, _quote(read.fetched.act, views, view)


def _words(act: demo.Act, views: list[demo.RowView]) -> dict[str, list[str]]:
    """
    Each section once, with every row of the table marked.
    """
    out = {}
    for row in views:
        for section_id, lines in demo.quotes(act, views, row):
            old = out.get(section_id, lines)
            out[section_id] = [b if "<mark>" in b else a for a, b in zip(old, lines, strict=False)]
    return out


@st.fragment(run_every=1)
def _act(celex: str, key: str) -> None:
    """
    One act: it redraws itself every second, so a landing never moves the rest of the page.
    """
    board = _board()
    read = board.get(celex)
    act = stage.ACTS[celex]
    f = read.fetched if read else None
    heading = f.heading if f else f"Regulation (EU) {act.number}"
    number = re.escape(_e(act.number))
    title = re.sub(rf" {number}\b", lambda _: " " + _act_tag(act.number), _e(heading), count=1)
    date = f'<div class="r-date">of {_e(f.date)}</div>' if f and f.date else ""
    _html(
        f'<div class="tdd-act"><div class="tdd-head">From {stage.ORIGINS[act.origin]}</div>'
        f'<div class="act-title">{title}</div>{date}</div>'
    )
    if f is not None and f.refusal:
        _html(f'<div class="tdd-note">Python could not read the table: {_e(f.refusal)}</div>')
    elif f is not None and not f.rows:
        note = REGISTERS if f.registration else "This act sets no duty rate."
        _html(f'<div class="tdd-note">{note}</div>')
    elif f is not None and read is not None:
        cls = "landed" if read.verdict and _fresh(read) else ""
        rows = []
        for row in stage.python_table(f):
            ai, quote = _ai_cells(read, row)
            rows.append([row["company"], row["rate"], (ai, cls), (quote, cls)])
        head = ["Producer in the act", ("Python", PYTHON_HELP), "AI model", "Quote"]
        _html(_table(head, rows))
    _html(_steps(read) + _band(read) + _euros(key, read))
    if read is not None and read.status == "failed":
        label = "Read it again" if read.fetched else "Fetch it again"
        if st.button(label, key=f"again-{celex}-{read.attempt}"):
            board.retry(celex)
            st.rerun()
    if f is not None and f.rows:
        with st.expander("The act's own words"):
            if read is None or not (read.verdict and read.verdict.rows):
                _html('<div class="tdd-small">Marked once both reads are in.</div>')
            else:
                for section_id, lines in _words(f.act, read.verdict.rows).items():
                    _html(
                        f'<div class="tdd-small">{_e(f.act.place(section_id))}</div>'
                        f'<div class="tdd-quote">{"<br>".join(lines)}</div>'
                    )


# ------------------------------------------------------------------ the purchase lines


def _product(scope) -> str:
    by_status = {"in_scope": "✓ yes", "out_of_scope": NOT_FOUND}
    return PRODUCT.get(scope.reason) or by_status.get(scope.status, "? a person decides")


def _name(c: stage.LineCheck, f: stage.Fetched) -> str:
    if c.match:
        return TIER[c.match.tier]
    if f.refusal:
        return "a person reads the act"
    if not f.rows:
        return "no duty rate yet"
    if any(r.category == "country_wide" for r in f.rows):
        return "one rate for the whole country"
    return "no name in the act to compare"


def _cost(read: stage_reads.Read, line_id: str) -> str | tuple[str, str]:
    verdict = read.verdict
    if verdict is None:
        return "no answer yet" if read.status == "failed" else "waits for both reads"
    if verdict.status == "registered":
        return "no duty rate yet"
    if verdict.status == "to_person":
        return "nothing summed: a person reads the act"
    stake = next(s for s in verdict.stakes if s.line.line_id == line_id)
    money = _between(stake.low, stake.high)
    return (money, "r-money") if stake.counted and money else stake.note


@st.fragment(run_every=1)
def _lines(key: str) -> None:
    company = stage.company(key)
    reads = _board().state()
    checks = []
    for celex in company.acts:
        read = reads.get(celex)
        if read is not None and read.fetched is not None:
            checks.append(_checks(key, celex, read.attempt, read.fetched))
    if checks:
        _line_table(company, checks, reads)
    _foot(checks[0].sources if checks else None)


def _line_table(company: stage.Company, checks: list[stage.Checks], reads: dict) -> None:
    problems = checks[0].problems
    _html(
        f'<div class="tdd-head">{_e(company.name)}\'s purchase lines these acts may cover</div>'
        f'<div class="tdd-small">{len(checks[0].lines) + len(problems)} lines read · '
        f"Row check (Shiar): {len(problems)} rejected</div>"
    )
    rows = []
    for found in checks:
        read = reads[found.celex]
        for c in found.covered:
            rows.append(
                [
                    (c.line.line_id, "code"),
                    (c.line.description, "r-goods"),
                    (stage.ORIGINS.get(c.line.origin, c.line.origin), "r-origin"),
                    c.line.producer_name,
                    _name(c, read.fetched),
                    _product(c.scope),
                    _cost(read, c.line.line_id),
                ]
            )
    head = [
        "Line",
        "Goods",
        "Made in",
        "Producer on the invoice",
        "Name check (Suma)",
        "Product covered? (Shiar)",
        "Would cost",
    ]
    lines = _table(head, rows, "tdd-table tdd-lines")
    _html(lines if rows else "<div>No line is covered by these acts.</div>")
    if len(checks) == len(company.acts):
        others = stage.not_covered(checks)
        with st.expander(f"Lines these acts do not cover ({len(others)})"):
            _html(
                _table(
                    ["Line", "Goods", "Made in"],
                    [
                        [
                            (o.line_id, "code"),
                            (o.description, "r-goods"),
                            (stage.ORIGINS.get(o.origin, o.origin), "r-origin"),
                        ]
                        for o in others
                    ],
                    "tdd-table tdd-lines",
                )
            )
    if problems:
        with st.expander(f"Row check (Shiar): {len(problems)} rejected"):
            _html(_table(["Row", "Why"], [[p.row, p.reason] for p in problems]))


# ------------------------------------------------------------------ the screens


def start_screen() -> None:
    _html(
        '<div class="tdd-title">Trade Defence Desk</div>'
        '<div class="tdd-lead">Does a new anti-dumping act hit an importer, and what would it '
        'cost?</div><div class="tdd-head">Choose a country</div>'
    )
    for col, country in zip(st.columns(len(stage.COUNTRIES)), stage.COUNTRIES, strict=True):
        with col:
            st.button(
                country.name,
                key=f"country-{country.code}",
                disabled=not country.active,
                on_click=_start_country,
                args=(country.code,),
                width="stretch",
            )
            if not country.active:
                _html('<div class="tdd-small" style="text-align:center">Not yet</div>')
    _footer()


def country_screen(code: str) -> None:
    board = _board()
    reads = board.state()
    st.session_state["started"] = bool(reads)
    found = stage.companies(code)
    acts = [celex for c in found for celex in c.acts]
    name = next(c.name for c in stage.COUNTRIES if c.code == code)
    left, right = st.columns([3, 1])
    left.markdown(f'<div class="tdd-title">{_e(name)}</div>', unsafe_allow_html=True)
    if reads:
        right.markdown(
            f'<div class="tdd-lead" style="text-align:right">{len(reads)} new reads started</div>',
            unsafe_allow_html=True,
        )
    else:
        right.button("Start the reads", key="start-reads", on_click=_start_country, args=(code,))
    _html(
        f'<div class="tdd-lead">{NUMBERS[len(found)]} importers. '
        f"{NUMBERS[len(acts)]} recent acts.</div>"
    )
    _arrivals(())
    for pair in [found[i : i + 2] for i in range(0, len(found), 2)]:
        for col, company in zip(st.columns(2), pair, strict=False):
            with col.container(border=True, key=f"card-{company.key}"):
                # the acts sit in one row, so every card has the same height
                acts = "".join(
                    f"<span>{_origin(stage.ACTS[c].origin)}{_act_tag(stage.ACTS[c].number)}</span>"
                    for c in company.acts
                )
                _html(
                    f'<div class="tdd-company">{_e(company.name)}</div>'
                    f'<div class="r-goods card-goods">{_e(company.imports)}</div>'
                    f'<div class="card-acts">{acts}</div>'
                )
                # an invisible button over the whole card: the card itself is the click
                st.button(
                    f"Open {company.name}",
                    key=f"open-{company.key}",
                    on_click=_go,
                    kwargs={"country": code, "company": company.key},
                    width="stretch",
                )
    _footer()


def company_screen(code: str, key: str) -> None:
    company = stage.company(key)
    reads = _board().state()
    st.session_state["started"] = bool(reads)
    others = stage.companies(code)
    cols = st.columns([1.2, *[max(1.0, len(o.name) / 8) for o in others], 1.8])
    cols[0].button("← Germany", key="back", on_click=_go, kwargs={"country": code}, width="stretch")
    for col, other in zip(cols[1:], others, strict=False):
        col.button(
            other.name,
            key=f"bar-{other.key}",
            on_click=_go,
            type="primary" if other.key == key else "secondary",
            kwargs={"country": code, "company": other.key},
            width="stretch",
        )
    cols[-1].button(
        "Next: Suma and Shiar",
        key="next",
        on_click=_go,
        kwargs={"screen": "next", "country": code, "company": key},
        width="stretch",
    )
    _arrivals(company.acts)
    goods = f'<span class="r-goods">· {_e(company.imports.lower())}</span>'
    _html(f'<div class="tdd-company page">{_e(company.name)} {goods}</div>')
    if not reads:
        st.button("Start the reads", key="start-reads", on_click=_start_here)
    for celex in company.acts:
        _act(celex, key)
    _lines(key)
    _rehearsal()


def handover_screen(back: dict) -> None:
    st.button("← Back", key="back", on_click=_go, kwargs=back)
    _html(
        '<div class="tdd-title">Next</div>'
        + _table(
            [],
            [
                ["Suma", "the purchase lines and the name matcher"],
                ["Shiar", "the row check and the product check"],
            ],
            "tdd-table tdd-hand",
        )
    )
    _footer()


_style()
params = st.query_params
active = {c.code for c in stage.COUNTRIES if c.active}
if params.get("screen") == "next":
    handover_screen(
        {k: params[k] for k in ("country", "company") if k in params} or {"country": "DE"}
    )
elif params.get("country") in active and params.get("company") in {
    c.key for c in stage.companies(params["country"])
}:
    company_screen(params["country"], params["company"])
elif params.get("country") in active:
    country_screen(params["country"])
else:
    start_screen()
