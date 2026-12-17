"""
The stage page. Start it with: uv run --env-file .env tdd demo

Start, Germany and one page per company. The logic is in stage.py and the five reads in
stage_reads.py; this file only draws them.
"""

from __future__ import annotations

import html
import os
import re
import time
from decimal import Decimal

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
NB = "\N{NO-BREAK SPACE}"  # keeps "euros" with its number
EUR_LEX = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{}"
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
.block-container {padding-top: 1.2rem; max-width: 1560px;}
.stMarkdown p, .stMarkdown div, .stMarkdown td, .stMarkdown th, .stMarkdown span,
.stButton button p, summary p, [data-testid="stPopover"] button p {font-family: Arial, sans-serif;}
.stMarkdown p, .stMarkdown div, .stMarkdown td, .stMarkdown th {font-size: 22px; line-height: 1.4;
  color: var(--ink);}

/* Streamlit's own widgets */
.stButton button, [data-testid="stPopover"] > div > button {background: var(--button);
  border: 1px solid var(--button-line);}
.stButton button p, [data-testid="stPopover"] button p {font-size: 22px; font-weight: 700;
  color: var(--ink);}
.stButton button:hover:not(:disabled), [data-testid="stPopover"] button:hover {
  border-color: var(--hover);}
.stButton button:hover:not(:disabled) p, [data-testid="stPopover"] button:hover p {
  color: var(--hover);}
[data-testid="stPopover"] button svg {color: var(--ink); fill: var(--ink);}
[data-testid="stPopoverBody"] {background: var(--paper); border: 1px solid var(--line);}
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

/* the header on every screen */
.st-key-tdd-header {border-bottom: 1px solid var(--line); padding-bottom: 10px;
  margin-bottom: 8px;}
.stMarkdown .tdd-brand {font-family: Georgia, serif; font-size: 24px; font-weight: 700;}
.stMarkdown .tdd-brand span {font-family: Arial, sans-serif; font-weight: 400; font-size: 18px;
  color: var(--muted); margin-left: 14px;}
.st-key-tdd-header [data-testid="stPopover"] button p {font-size: 18px;}
.st-key-tdd-header .stToggle {justify-content: flex-end;}

/* roles: one look per kind of information, on paper and on the dark boards */
.stMarkdown .tdd-title {font-family: Georgia, serif; font-size: 48px; font-weight: 700;
  line-height: 1.15;}
.stMarkdown .tdd-lead {font-size: 26px; color: var(--muted); margin: 4px 0 14px;}
.stMarkdown .tdd-company {font-family: Georgia, serif; font-size: 40px; font-weight: 700;
  line-height: 1.2;}
.stMarkdown .tdd-head {font-family: Georgia, serif; font-size: 28px; margin: 26px 0 8px;}
.stMarkdown .r-goods {font-family: Georgia, serif; font-style: italic; color: var(--goods);}
.stMarkdown .tdd-company .r-goods {font-weight: 400;}
.stMarkdown .tdd-company.page {margin: 30px 0 6px;}
.stMarkdown .r-act {font-family: "Courier New", monospace; font-weight: 700; font-size: 0.9em;
  letter-spacing: 0.02em; color: var(--ink); background: var(--tag); border: 1.5px solid
  var(--rule); border-radius: 4px; padding: 0 0.35em; white-space: nowrap;}
.stMarkdown a.r-link {text-decoration: none; color: inherit;}
.stMarkdown a.r-link:hover .r-act {border-color: var(--hover); color: var(--hover);}
.stMarkdown a.r-link .ext {font-size: 0.7em; margin-left: 0.2em; color: var(--muted);}
.stMarkdown .r-origin {font-family: Arial, sans-serif; font-weight: 700; font-size: 0.72em;
  letter-spacing: 0.12em; text-transform: uppercase; color: var(--muted);}
.stMarkdown td.r-origin {font-size: 16px; padding-top: 10px;}
.stMarkdown .r-date {font-family: "Courier New", monospace; font-size: 19px; color: var(--muted);}
.stMarkdown .tdd-small {font-size: 18px; color: var(--muted); font-variant-numeric: tabular-nums;}
.stMarkdown .r-money {font-family: Georgia, serif; font-weight: 700;}
.stMarkdown td.code {font-family: "Courier New", monospace; font-weight: 700; white-space: nowrap;}

/* a section of a page: a title, one line on what it shows, then the thing */
.stMarkdown .tdd-sec {font-family: Georgia, serif; font-size: 28px; font-weight: 700;
  border-top: 1px solid var(--line); padding-top: 18px; margin: 30px 0 2px;}
.stMarkdown .tdd-sec.first {border-top: none; padding-top: 0; margin-top: 18px;}
.stMarkdown .tdd-sec.page {font-size: 34px; border-top: 2px solid var(--rule); margin-top: 44px;}
.stMarkdown .tdd-about {font-size: 19px; color: var(--muted); margin: 0 0 12px; max-width: 70em;}

/* company cards: the whole card is the click, the act numbers open the act */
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
[class*="st-key-card-"] .stElementContainer:has(.card-acts) {position: relative; z-index: 3;
  pointer-events: none;}
.stMarkdown .card-acts a.r-link {pointer-events: auto;}

/* the watchlist: the same dark board on every screen */
.tdd-board, .tdd-euro {background: var(--board); border: 1px solid var(--board-edge);
  border-radius: 10px;}
.tdd-board {padding: 12px 22px; margin-bottom: 14px;}
.stMarkdown .tdd-board .top {display: flex; justify-content: space-between; gap: 20px;
  color: var(--amber); font-weight: 700; letter-spacing: 0.08em;}
.stMarkdown .tdd-board .top span {color: var(--amber);}
.stMarkdown .tdd-board .top .sub {color: var(--board-muted); font-weight: 400;
  letter-spacing: 0; font-size: 18px; margin-left: 12px;}
.tdd-board table {width: 100%; border-collapse: collapse; table-layout: fixed;}
.tdd-board th:nth-child(1) {width: 9em;} .tdd-board th:nth-child(2) {width: 34%;}
.tdd-board th:nth-child(3) {width: 6.5em;} .tdd-board th:nth-child(4) {width: 22%;}
.stMarkdown .tdd-board td {overflow: hidden; text-overflow: ellipsis;}
.stMarkdown .tdd-board th {color: var(--board-muted); font-size: 16px; text-align: left;
  padding: 4px 8px; border: none;}
.stMarkdown .tdd-board td {border: none; border-top: 1px solid var(--board-line); padding: 6px 8px;
  color: #FFFFFF; font-family: "Courier New", monospace;}
.tdd-board tr.mine td {background: var(--board-mine);}
.stMarkdown .tdd-board .r-goods {font-family: "Courier New", monospace; font-style: normal;
  color: #FFFFFF;}
.stMarkdown .tdd-board .r-act {color: var(--amber); background: transparent;
  border-color: #F2A54180;}
.stMarkdown .tdd-board a.r-link:hover .r-act {color: #FFFFFF; border-color: #FFFFFF;}
.stMarkdown .tdd-board .r-origin {color: var(--board-muted);}
.stMarkdown .tdd-board .r-company {font-family: "Courier New", monospace; font-weight: 700;
  color: #FFFFFF;}
.stMarkdown .tdd-board .here {color: var(--amber); font-family: Arial, sans-serif;
  font-size: 15px; margin-left: 8px;}

/* status chips: the same box for every state, so they line up */
.stMarkdown span.st {display: inline-block; padding: 0 10px; border-radius: 6px;
  border: 2px solid transparent; font-weight: 700; font-family: Arial, sans-serif;
  font-size: 18px; line-height: 1.5; white-space: nowrap;}
.stMarkdown span.st-reading {color: var(--amber); background: #F2A5411F;}
.stMarkdown span.st-accepted {background: #2E7D4F; color: #FFFFFF;}
.stMarkdown span.st-to_person {background: var(--amber); color: #172033;}
.stMarkdown span.st-registered {border-color: #FFFFFF; color: #FFFFFF; white-space: normal;}
.stMarkdown span.st-failed {background: #B3261E; color: #FFFFFF;}
.flip {animation: tdd-flip 0.9s ease-out;}
@keyframes tdd-flip {from {background: #F2A541; color: #172033;}}
.dot {color: var(--amber); animation: tdd-pulse 1.6s ease-in-out infinite;}
@keyframes tdd-pulse {50% {opacity: 0.3;}}
.landed {animation: tdd-land 1.5s ease-out;}
@keyframes tdd-land {from {background: var(--wash);} to {background: transparent;}}

/* one act on a company page: its own card */
[class*="st-key-act-"] {background: var(--card); border-color: var(--card-line) !important;
  padding: 22px 28px 26px !important; margin-top: 18px;}
.stMarkdown .tdd-act {border-bottom: 1px solid var(--line); padding-bottom: 16px;
  margin-bottom: 6px;}
.stMarkdown .tdd-act .r-origin {font-size: 17px;}
.stMarkdown .tdd-act .r-date {margin-top: 6px;}
[class*="st-key-act-"] .stButton {margin-top: 12px;}
.stMarkdown .tdd-small.place {margin-top: 14px;}
.stMarkdown .tdd-table td.rate {white-space: nowrap;}
[data-testid="stPopoverBody"] {max-width: 340px;}
.stMarkdown .act-title {font-family: Georgia, serif; font-size: 30px; font-weight: 700;
  line-height: 1.25; margin-top: 2px;}
.stMarkdown .act-title a {color: var(--ink); text-decoration: none;
  border-bottom: 2px solid var(--line);}
.stMarkdown .act-title a:hover {color: var(--hover); border-color: var(--hover);}
.stMarkdown .act-title .ext {font-size: 0.6em; color: var(--muted); margin-left: 0.25em;}
.stMarkdown .tdd-note {margin: 6px 0;}
.tdd-table {width: 100%; border-collapse: collapse; margin: 6px 0 10px;}
.stMarkdown .tdd-table th, .stMarkdown .tdd-table td {border: 1px solid var(--line);
  padding: 6px 10px; text-align: left;}
.stMarkdown .tdd-table th {border-bottom: 2px solid var(--rule); vertical-align: bottom;}
.stMarkdown .tdd-table td {vertical-align: top;}
.stMarkdown .tdd-table td.yes {color: var(--green); font-weight: 700;}
.stMarkdown .tdd-table td.no {color: var(--red); font-weight: 700;}

/* the answer first: the duty table beside the verdict; the five steps fold below */
.tdd-answer {display: grid; grid-template-columns: minmax(0, 1.7fr) minmax(0, 1fr); gap: 28px;
  align-items: start;}
.stMarkdown ol.tdd-steps {list-style: none; margin: 0; padding: 0;}
.stMarkdown ol.tdd-steps li {display: grid; grid-template-columns: 2.2em 1fr auto;
  align-items: baseline; gap: 4px; padding: 7px 0; border-bottom: 1px dashed var(--line);
  font-size: 21px;}
.stMarkdown ol.tdd-steps li:last-child {border-bottom: none;}
.stMarkdown ol.tdd-steps .n {font-family: Georgia, serif; font-weight: 700; color: var(--muted);}
.stMarkdown ol.tdd-steps .ic {display: inline-block; width: 1.4em; font-weight: 700;}
.stMarkdown ol.tdd-steps .why {display: block; font-size: 17px; color: var(--muted);}
.stMarkdown ol.tdd-steps .note {font-size: 17px; color: var(--muted); text-align: right;
  white-space: nowrap; font-variant-numeric: tabular-nums;}
.stMarkdown ol.tdd-steps li.muted, .stMarkdown ol.tdd-steps li.muted span {color: var(--faint);}
.tdd-band {border: 3px solid var(--ink); border-radius: 10px; padding: 14px 22px;
  margin: 0; min-height: 132px; box-sizing: border-box;}
.band-reading {border-color: var(--amber) !important;}
.band-accepted {border-color: var(--green) !important;}
.band-to_person {background: var(--amber); border-color: var(--amber) !important;}
.stMarkdown .band-to_person div, .stMarkdown .band-to_person b {color: #172033;}
.band-failed {border-color: var(--red) !important;}
.tdd-band b {font-size: 26px;}

/* what it would cost: two bars, last year and this act, at last year's volumes */
.tdd-euro {padding: 18px 26px 20px; box-sizing: border-box;}
.tdd-euro:has(.none) {min-height: 120px;}
.tdd-euro.landed {animation: tdd-euro-land 1.5s ease-out;}
@keyframes tdd-euro-land {from {background: #F2A541;} to {background: var(--board);}}
.stMarkdown .tdd-euro div, .stMarkdown .tdd-euro span {color: #FFFFFF;}
.stMarkdown .tdd-euro .kicker {color: var(--amber); font-weight: 700; font-size: 20px;
  letter-spacing: 0.04em; margin-bottom: 10px;}
.stMarkdown .tdd-euro .none {color: #C3CBD8; margin-top: 6px;}
.tdd-euro:has(.none) {display: flex; flex-direction: column;}
.stMarkdown .tdd-euro:has(.none) .none {margin: auto 0; font-size: 22px;}
.stMarkdown .bars {display: grid; grid-template-columns: 290px minmax(0, 1fr);
  gap: 14px 18px; align-items: center; margin-top: 14px;}
.stMarkdown .bars .lbl {font-size: 20px; font-weight: 700; line-height: 1.2;}
.stMarkdown .bars .lbl span {display: block; font-size: 16px; font-weight: 400;
  color: #C3CBD8;}
.stMarkdown .bars .track {display: flex; align-items: center; height: 34px;
  border-left: 2px solid #9AA5B8;}
.stMarkdown .bars .bar {height: 100%;}
.stMarkdown .bars .bar.before {background: #6F8DD6; border-radius: 0 4px 4px 0;}
.stMarkdown .bars .bar.after {background: #D2802A;}
.stMarkdown .bars .bar.after:last-child {border-radius: 0 4px 4px 0;}
.stMarkdown .bars .bar.range {margin-left: 2px; border-radius: 0 4px 4px 0;
  background: repeating-linear-gradient(135deg, #D2802A 0 6px, #D2802A55 6px 12px);}
.stMarkdown .bars .val {font-weight: 700; font-size: 28px; white-space: nowrap;
  padding-left: 12px; font-variant-numeric: lining-nums tabular-nums;}
/* the one number to remember: big, and it wraps as a whole before it overflows */
.stMarkdown .tdd-euro .extra {font-size: 28px; font-weight: 700; line-height: 1.25;
  font-variant-numeric: lining-nums tabular-nums;}
.stMarkdown .tdd-euro .extra span {display: inline-block; font-size: 56px; line-height: 1.15;}
.stMarkdown .tdd-euro .legend {font-size: 16px; color: #C3CBD8; margin: 10px 0 0 310px;}
.stMarkdown .tdd-euro .legend i {display: inline-block; width: 22px; height: 12px;
  margin: 0 6px 0 0; vertical-align: middle;}
.stMarkdown .tdd-euro .legend i.striped {margin-left: 22px;
  background: repeating-linear-gradient(135deg, #D2802A 0 4px, #D2802A55 4px 8px);}
.stMarkdown .tdd-euro .legend i.solid {background: #D2802A;}
.stMarkdown .tdd-euro .base {padding-top: 12px; margin-top: 14px; border-top: 1px solid #2A3550;}
.stMarkdown .tdd-euro .extra span {color: var(--amber);}
.stMarkdown .tdd-euro .base {font-size: 18px; color: #C3CBD8;}
.stMarkdown .tdd-euro .why {font-size: 18px; color: #C3CBD8; margin-top: 10px;}
.stMarkdown .tdd-euro .why b {color: #FFFFFF;}

.tdd-quote {background: var(--quote); border: 1px solid var(--line);
  border-left: 5px solid var(--amber); border-radius: 10px; padding: 16px 20px; line-height: 1.65;
  margin-bottom: 12px;}
.tdd-quote mark {background: var(--mark); color: var(--mark-ink); padding: 1px 3px;
  border-radius: 4px;}
@media (max-width: 1500px) {
  .stButton button {padding-left: 10px; padding-right: 10px;}
  .stButton button p {font-size: 18px;}
  .stMarkdown .tdd-board td {font-size: 19px;}
  .stMarkdown .tdd-lines td {font-size: 19px;}
  .stMarkdown .tdd-lines th {font-size: 18px;}
  .tdd-answer {grid-template-columns: 1fr;}
  .stMarkdown .bars {grid-template-columns: 230px minmax(0, 1fr);}
  .stMarkdown .tdd-euro .legend {margin-left: 250px;}
}
"""

st.set_page_config(
    page_title="Trade Defence Desk", layout="wide", initial_sidebar_state="collapsed"
)
demo.load_env()


# ------------------------------------------------------------------ shared pieces


class Raw(str):
    """
    A table cell that is already safe HTML.
    """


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
    return f"{amount:,.0f}"


def _between(low, high) -> str:
    """
    Euros with commas between thousands: 66,360 euros.
    """
    if low is None or high is None:
        return ""
    if low == high:
        return f"{_money(low)}{NB}euros"
    return f"{_money(low)} to {_money(high)}{NB}euros"


def _url(celex: str) -> str:
    return EUR_LEX.format(celex)


def _act_tag(celex: str) -> str:
    """
    The act's number, linked to its page on EUR-Lex.
    """
    number = _e(stage.ACTS[celex].number)
    return (
        f'<a class="r-link" href="{_url(celex)}" target="_blank" rel="noopener" '
        f'title="Open {number} on EUR-Lex"><span class="r-act">{number}</span></a>'
    )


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
    st.session_state["start-over-pop"] = False  # close the box, or it stays open after a rerun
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
        trs += "<tr>" + "".join(
            f'<td class="{k}">{t if isinstance(t, Raw) else _e(t)}</td>' for t, k in cells
        )
        trs += "</tr>"
    return f'<table class="{cls}"><tr>{ths}</tr>{trs}</table>'


def _section(title: str, about: str = "", cls: str = "") -> None:
    about_html = f'<div class="tdd-about">{about}</div>' if about else ""
    _html(f'<div class="tdd-sec {cls}">{_e(title)}</div>{about_html}')


def _header() -> None:
    """
    The same bar on every screen: the name, Start over and the dark mode.
    The public page has no Start over: every visitor shares the same reads.
    """
    with st.container(key="tdd-header"):
        left, mid, right = st.columns([6, 1.4, 1.2], vertical_alignment="center")
        left.markdown(
            '<div class="tdd-brand">Trade Defence Desk<span>new EU duty acts, read and checked'
            "</span></div>",
            unsafe_allow_html=True,
        )
        if os.environ.get("TDD_PUBLIC") != "1":  # on the public page the reads are shared
            with mid.popover(
                "↺ Start over", width="stretch", key="start-over-pop", on_change="rerun"
            ):
                _html('<div class="tdd-small">Clears every read and goes back to the start.</div>')
                st.button("Yes, start over", key="start-over", on_click=_start_over, type="primary")
        right.toggle("Dark mode", value=_dark(), key="dark-toggle", on_change=_flip_dark)


def _status(read: stage_reads.Read | None) -> tuple[str, str, str]:
    if read is None:
        return "reading", "", "Not started"
    if read.status == "reading":
        if read.slow:
            return "reading", "◔", "Taking longer, still reading"
        return "reading", "●", STEP[read.stage]
    icon, label = STATUS[read.status]
    return read.status, icon, label


# ------------------------------------------------------------------ the watchlist


@st.fragment(run_every=1)
def _watchlist(mine: tuple[str, ...]) -> None:
    """
    The same board on every screen. On a company page, that company's acts are lit.
    """
    board = _board()
    reads = board.state()
    if bool(reads) != st.session_state.get("started", False):
        st.rerun()  # started or reset in another tab: draw the screen again
    rows = ""
    for celex in stage.all_acts():
        act, read = stage.ACTS[celex], reads.get(celex)
        status, icon, label = _status(read)
        flip = " flip" if _fresh(read) else ""
        chip = f'<span class="st st-{status}{flip}">{icon} {_e(label)}</span>'
        here = '<span class="here">◂ this page</span>' if celex in mine else ""
        who = f'<span class="r-company">{_e(stage.company(act.company).name)}</span>{here}'
        goods = f'<span class="r-goods">{_e(act.product)}</span>'
        cells = [_act_tag(celex), goods, _origin(act.origin), who, chip]
        mark = "mine" if celex in mine else ""
        rows += f'<tr class="{mark}">' + "".join(f"<td>{c}</td>" for c in cells) + "</tr>"
    head = "".join(f"<th>{h}</th>" for h in ["Act", "Goods", "From", "Company", "Status"])
    _html(
        f'<div class="tdd-board"><div class="top"><span>WATCHLIST<span class="sub">'
        f"new acts from the EU's Official Journal</span></span>"
        f"<span>{_e(board.summary())}</span></div>"
        f"<table><tr>{head}</tr>{rows}</table></div>"
    )


# ------------------------------------------------------------------ one act on a company page


def _steps(read: stage_reads.Read | None) -> str:
    """
    The five steps every act goes through, in order, each with what it did.
    """
    f = read.fetched if read else None
    landed = read is not None and read.verdict is not None
    failed = read is not None and read.stage == "failed"
    ai = "✗" if failed else ("✓" if landed else '<span class="dot">●</span>')
    now = "landed" if landed else "failed" if failed else "reading"
    if read is None:
        ai, now = "○", "waiting"
    if f is None:
        python = ("○", "Python reads the duty table", "row by row, with fixed rules", "")
    elif f.refusal:
        python = ("!", "Python could not read the duty table", "so a person reads it", "")
    else:
        python = (
            "✓",
            "Python read the duty table",
            "row by row, with fixed rules",
            _count(len(f.rows), "row"),
        )
    steps = [
        (
            "✓" if f else "○",
            "Fetched the act" if f else "Fetch the act",
            "fresh from the EU Publications Office",
            f"{_comma(f.seconds)} s" if f else "",
        ),
        python,
        (
            ai,
            AI_STEP[now],
            "on its own, without Python's answer",
            "reading now" if now == "reading" else "",
        ),
        (
            "✓" if landed else "○",
            "Compared the two reads" if landed else "Compare the two reads",
            "every duty rate must be the same in both",
            "",
        ),
        (
            "✓" if landed else "○",
            "Checked the AI model's answers" if landed else "Check the AI model's answers",
            "the text it cites must stand word for word in the act",
            "",
        ),
    ]
    if f is not None and f.refusal:  # nothing to compare with: say so, do not tick it
        steps[3] = ("○", "Compare the two reads", "skipped: Python had no table", "")
    out = ""
    for n, (icon, text, why, note) in enumerate(steps, 1):
        muted = ' class="muted"' if icon == "○" else ""
        out += (
            f'<li{muted}><span class="n">{n}</span><span><span class="ic">{icon}</span>'
            f'{_e(text)}<span class="why">{_e(why)}</span></span>'
            f'<span class="note">{_e(note)}</span></li>'
        )
    return f'<ol class="tdd-steps">{out}</ol>'


def _band(read: stage_reads.Read | None) -> str:
    fresh = " landed" if read and _fresh(read) and read.stage in ("done", "failed") else ""
    if read is None:
        body = (
            "<b>○ Not started</b><div>Start the reads to fetch the act and ask the AI model.</div>"
        )
        return f'<div class="tdd-band band-reading">{body}</div>'
    if read.status == "reading":
        if read.fetched is None:
            ready = "The act is on its way."
        elif read.fetched.refusal:
            ready = "Python could not read the table, so a person reads this act."
        else:
            ready = "Python's table is ready."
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


def _range_why(s: demo.Stake) -> str:
    """
    One sentence on why a line has two possible amounts.
    """
    low, _, high = s.rate.partition(" to ")
    line = f"<b>{_e(s.line.line_id)}:</b>"
    if s.note.startswith("Is ") and s.match and s.match.name:
        return (
            f"{line} the invoice names {_e(s.line.producer_name)}, the act names "
            f"{_e(s.match.name)}. Same company: {_e(low)}. If not: {_e(high)}. "
            "A person checks the name."
        )
    if s.note.startswith("Ask the supplier"):
        return (
            f"{line} {_e(low)} needs a signed declaration on the invoice naming the producer, "
            f"and this invoice has none yet. Without it: {_e(high)}."
        )
    return (
        f"{line} the producer is in the act's annex at {_e(low)}. A person checks that the "
        f"invoice carries the signed declaration that rate needs. Without it: {_e(high)}."
    )


def _rates(stakes: list[demo.Stake]) -> str:
    """
    The lowest and highest rate behind the counted lines: "28,8 % to 70,5 %".
    """
    found = sorted(
        {
            float(r.replace(",", ".")): r
            for s in stakes
            for r in re.findall(r"\d+(?:,\d+)?", s.rate)
        }.items()
    )
    if not found:
        return "at the act's rates"
    low, high = found[0][1], found[-1][1]
    return f"{low}{NB}%" if low == high else f"{low}{NB}% to {high}{NB}%"


def _top(key: str, reads: dict) -> float:
    """
    One scale for every chart on a company page: the largest amount among its acts.
    """
    out = 1.0
    for celex in stage.company(key).acts:
        v = reads[celex].verdict if celex in reads else None
        if v is not None and v.status == "accepted" and v.high is not None:
            out = max(out, float(v.high), float(stage.before_cost(celex, v.stakes)))
    return out


def _euros(key: str, celex: str, read: stage_reads.Read | None, top: float) -> str:
    """
    Last year's duty against this act's duty, both on last year's purchases, on the company's
    one scale. Drawn from the start, so the page does not move when a read lands.
    """
    v = read.verdict if read else None
    fresh = " landed" if v and _fresh(read) else ""
    kicker = '<div class="kicker">Would cost, at last year\'s volumes</div>'
    if v is None or v.status != "accepted" or v.low is None or v.high is None:
        none = f'<div class="none">{_e(_no_euros(key, read))}</div>'
        return f'<div class="tdd-euro{fresh}">{kicker}{none}</div>'
    act = stage.ACTS[celex]
    counted = [s for s in v.stakes if s.counted]
    if not counted:
        none = f'<div class="none">{_e(_no_euros(key, read))}</div>'
        return f'<div class="tdd-euro{fresh}">{kicker}{none}</div>'
    known = act.before is not None  # without last year's rate there is nothing to compare
    before = stage.before_cost(celex, counted)
    goods = sum((s.line.annual_customs_value_eur for s in counted), Decimal(0))

    def width(amount) -> str:
        return f"{float(amount) / top * 100:.2f}%"

    low, high = v.low - before, v.high - before
    if not known:
        extra = f"This act: <span>{_e(_between(v.low, v.high))}</span> a year"
    elif low == high == 0:
        extra = "No change from last year: <span>0 euros</span> more a year"
    elif low >= 0:
        extra = f"Extra a year, compared with last year: <span>{_e(_between(low, high))}</span>"
    elif high <= 0:
        extra = f"Less a year, compared with last year: <span>{_e(_between(-high, -low))}</span>"
    else:
        change = f"{_money(-low)} less to {_money(high)} more{NB}euros"
        extra = f"Change a year, compared with last year: <span>{_e(change)}</span>"
    after = f'<div class="bar after" style="width:{width(v.low)}"></div>'
    if v.high != v.low:
        after += f'<div class="bar range" style="width:{width(v.high - v.low)}"></div>'
    before_rate = _e(str(act.before or 0).replace(".", ","))
    last = (
        f'<div class="lbl">Last year<span>{before_rate}{NB}%: '
        f"{_e(act.before_text)}</span></div>"
        f'<div class="track"><div class="bar before" style="width:{width(before)}"></div>'
        f'<span class="val">{_e(_between(before, before))}</span></div>'
    )
    bars = (
        f'<div class="bars">{last if known else ""}'
        f'<div class="lbl">With this act<span>{_e(_rates(counted))}</span></div>'
        f'<div class="track">{after}<span class="val">{_e(_between(v.low, v.high))}</span></div>'
        "</div>"
    )
    legend = ""
    if v.high != v.low:
        legend = (
            '<div class="legend"><i class="solid"></i>at least '
            f'{_e(_between(v.low, v.low))}<i class="striped"></i>up to '
            f"{_e(_between(v.high, v.high))}</div>"
        )
    base = f"On {_count(len(counted), 'purchase line')} worth {_money(goods)}{NB}euros last year."
    if top > float(v.high) * 1.01:
        base += " Same scale as the other chart on this page."
    whys = [_range_why(s) for s in counted if s.low != s.high]
    why = f'<div class="why">Striped part: {" ".join(whys)}</div>' if whys else ""
    note = f'<div class="why">{_e(act.note)}</div>' if act.note else ""
    return (
        f'<div class="tdd-euro{fresh}">{kicker}<div class="extra">{extra}</div>{bars}{legend}'
        f'<div class="base">{_e(base)}</div>{why}{note}</div>'
    )


def _quote(act: demo.Act, views: list[demo.RowView], view: demo.RowView) -> tuple[str, str]:
    """
    Yes when the row's names and rate stand word for word in the act's own text.
    """
    marked = " ".join(line for _, lines in demo.quotes(act, views, view) for line in lines)
    # one name can sit inside another ("Changde X Co" and "X Co"): its marks nest
    spans = [re.sub(r"</?mark>", "", m) for m in re.findall(r"<mark>(.*?)</mark>", marked)]
    needles = [html.escape(n) for n in [*view.names, view.rate_text] if n]
    found = all(any(n in span for span in spans) for n in needles)
    return ("✓ yes", "yes") if found else ("✗ not found", "no")


def _ai_cells(read: stage_reads.Read, row: dict) -> tuple[str, tuple[str, str]]:
    if read.verdict is None:
        return ("reading", ("", "")) if read.status == "reading" else ("no answer", ("", ""))
    views = read.verdict.rows
    same = [v for v in views if (v.code, v.company) == (row["code"], row["company"])]
    if not same:
        return "not in the AI read", ("", "")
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


def _article_one(act: demo.Act) -> dict[str, list[str]]:
    """
    Article 1 as published: what the act does, for an act whose rates are not marked yet.
    """
    return {
        s.section_id: [stage.mark_key(s.text)]
        for s in act.sections
        if s.section_id == "art_1" or s.section_id.startswith("art_1.")
    }


def _upper(text: str) -> str:
    return text[:1].upper() + text[1:]


def _in_short(views: list[demo.RowView]) -> str:
    """
    The table in one line, rate by rate: "39,8 %: Hubei Unibon. 48,1 %: Changde, all others."
    """
    by_rate: dict[str, list[str]] = {}
    for v in views:
        by_rate.setdefault(v.rate, []).append(v.company)
    return " ".join(
        f"<b>{_e(rate)}:</b> {_e(', '.join(names).rstrip('.'))}." for rate, names in by_rate.items()
    )


def _own_words(f: stage.Fetched | None, read: stage_reads.Read | None) -> None:
    with st.expander("The act's own words"):
        if f is None:
            _html('<div class="tdd-small">Shown once the act is fetched.</div>')
            return
        if read is not None and read.verdict and read.verdict.rows:
            about = "In short: " + _in_short(read.verdict.rows) + "<br>Below, where each rate "
            about += "comes from. Highlighted: the names and rates both reads agree on."
            parts = _words(f.act, read.verdict.rows)
        else:
            about = (
                "Article 1 of the act, as published. Marked: what the act does, "
                "the product codes and any rates."
            )
            parts = _article_one(f.act)
        _html(f'<div class="tdd-small">{about}</div>')
        for section_id, lines in parts.items():
            _html(
                f'<div class="tdd-small place"><b>{_e(_upper(f.act.place(section_id)))}</b></div>'
                f'<div class="tdd-quote">{"<br>".join(lines)}</div>'
            )


def _duty_table(f: stage.Fetched | None, read: stage_reads.Read | None) -> str:
    """
    Python's rows beside the AI model's, and whether each stands word for word in the act.
    """
    if f is None:
        return '<div class="tdd-note tdd-small">The table appears once the act is fetched.</div>'
    if f.refusal:
        return f'<div class="tdd-note">Python could not read the table: {_e(f.refusal)}</div>'
    if not f.rows:
        note = REGISTERS if f.registration else "This act sets no duty rate."
        return f'<div class="tdd-note">{note}</div>'
    if read is None:
        return ""
    cls = " landed" if read.verdict and _fresh(read) else ""
    rows = []
    for row in stage.python_table(f):
        ai, (found, kind) = _ai_cells(read, row)
        rows.append(
            [row["company"], (row["rate"], "rate"), (ai, "rate" + cls), (found, kind + cls)]
        )
    head = [
        "Producer in the act",
        ("Python read", PYTHON_HELP),
        "AI model read",
        "In the act, word for word?",
    ]
    return _table(head, rows)


@st.fragment(run_every=1)
def _act(celex: str, key: str) -> None:
    """
    One act in its own card: it redraws itself every second, so a landing never moves the
    rest of the page.
    """
    board = _board()
    read = board.get(celex)
    act = stage.ACTS[celex]
    f = read.fetched if read else None
    heading = f.heading if f else f"Regulation (EU) {act.number}"
    date = f'<div class="r-date">of {_e(f.date)}</div>' if f and f.date else ""
    link = (
        f'<a href="{_url(celex)}" target="_blank" rel="noopener" title="Open it on EUR-Lex">'
        f'{_e(heading)}</a><span class="ext">↗</span>'
    )
    with st.container(border=True, key=f"act-{celex}"):
        _html(
            f'<div class="tdd-act">{_origin(act.origin)}'
            f'<div class="act-title">{link}</div>{date}</div>'
        )
        # the answer first: the table beside the verdict, then the euros, then how
        twice = f is None or bool(f.rows)
        _section("The duty table, read twice" if twice else "The duty table", cls="first")
        _html(f'<div class="tdd-answer"><div>{_duty_table(f, read)}</div>{_band(read)}</div>')
        if read is not None and read.status == "failed":
            label = "Read it again" if read.fetched else "Fetch it again"
            if st.button(label, key=f"again-{celex}-{read.attempt}"):
                board.retry(celex)
                st.rerun()
        _section("What it would cost")
        _html(_euros(key, celex, read, _top(key, board.state())))
        with st.expander("How the desk read this act"):
            _html(
                '<div class="tdd-small">Every act goes through the same five steps. Euros come '
                "only after both reads agree.</div>"
            )
            _html(_steps(read))
        _own_words(f, read)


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
    _section(f"{company.name}'s purchase lines", cls="page")
    if checks:
        _line_table(company, checks, reads)
    else:
        _html('<div class="tdd-about">Shown once the first act is fetched.</div>')


def _line_table(company: stage.Company, checks: list[stage.Checks], reads: dict) -> None:
    problems = checks[0].problems
    rows = []
    for found in checks:
        read = reads[found.celex]
        for c in found.covered:
            rows.append(
                [
                    (c.line.line_id, "code"),
                    Raw(_act_tag(found.celex)),
                    (c.line.description, "r-goods"),
                    (stage.ORIGINS.get(c.line.origin, c.line.origin), "r-origin"),
                    c.line.producer_name,
                    _name(c, read.fetched),
                    _product(c.scope),
                    _cost(read, c.line.line_id),
                ]
            )
    done = len(checks) == len(company.acts)
    others = stage.not_covered(checks) if done else []
    on_file = len(checks[0].lines)
    listed = len({r[0][0] for r in rows})  # a line two acts may cover is listed twice
    about = f"{_count(on_file, 'line')} on file. {listed} may be covered by these acts"
    about += f" and are listed here; {len(others)} not (below)." if done else "."
    if problems:
        about += f" {_count(len(problems), 'row')} of the file could not be read (below)."
    _html(f'<div class="tdd-about">{_e(about)}</div>')
    head = [
        "Line",
        "Act",
        "Goods",
        "Made in",
        "Producer on the invoice",
        "Name check",
        "Product covered?",
        "Would cost",
    ]
    lines = _table(head, rows, "tdd-table tdd-lines")
    _html(lines if rows else "<div>No line is covered by these acts.</div>")
    if done:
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
        with st.expander(f"Rows of the file that could not be read ({len(problems)})"):
            _html(_table(["Row", "Why"], [[p.row, p.reason] for p in problems]))


# ------------------------------------------------------------------ the screens


def start_screen() -> None:
    _html(
        '<div class="tdd-title">Trade Defence Desk</div>'
        '<div class="tdd-lead">Does a new EU duty act hit an importer, and what would it '
        'cost?</div><div class="tdd-head">Choose a country</div>'
    )
    for col, country in zip(st.columns(len(stage.COUNTRIES)), stage.COUNTRIES, strict=True):
        col.button(
            country.name,
            key=f"country-{country.code}",
            disabled=not country.active,
            on_click=_start_country,
            args=(country.code,),
            width="stretch",
        )


@st.fragment(run_every=1)
def _read_count() -> None:
    """
    How many acts are read so far, the same count as on the board.
    """
    _html(f'<div class="tdd-lead" style="text-align:right">{_e(_board().summary())}</div>')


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
        with right:
            _read_count()
    else:
        right.button("Start the reads", key="start-reads", on_click=_start_country, args=(code,))
    _html(
        f'<div class="tdd-lead">{NUMBERS[len(found)]} importers. '
        f"{NUMBERS[len(acts)]} recent acts.</div>"
    )
    _watchlist(())
    for pair in [found[i : i + 2] for i in range(0, len(found), 2)]:
        for col, company in zip(st.columns(2), pair, strict=False):
            with col.container(border=True, key=f"card-{company.key}"):
                # the acts sit in one row, so every card has the same height
                acts_html = "".join(
                    f"<span>{_origin(stage.ACTS[c].origin)}{_act_tag(c)}</span>"
                    for c in company.acts
                )
                _html(
                    f'<div class="tdd-company">{_e(company.name)}</div>'
                    f'<div class="r-goods card-goods">{_e(company.imports)}</div>'
                    f'<div class="card-acts">{acts_html}</div>'
                )
                # an invisible button over the whole card: the card itself is the click
                st.button(
                    f"Open {company.name}",
                    key=f"open-{company.key}",
                    on_click=_go,
                    kwargs={"country": code, "company": company.key},
                    width="stretch",
                )


def company_screen(code: str, key: str) -> None:
    company = stage.company(key)
    reads = _board().state()
    st.session_state["started"] = bool(reads)
    others = stage.companies(code)
    cols = st.columns([1.2, *[max(1.0, len(o.name) / 8) for o in others], 2.4])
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
    _watchlist(company.acts)
    goods = f'<span class="r-goods">· {_e(company.imports.lower())}</span>'
    _html(f'<div class="tdd-company page">{_e(company.name)} {goods}</div>')
    if not reads:
        st.button("Start the reads", key="start-reads", on_click=_start_here)
    for celex in company.acts:
        _act(celex, key)
    _lines(key)


_style()
_header()
params = st.query_params
active = {c.code for c in stage.COUNTRIES if c.active}
if params.get("country") in active and params.get("company") in {
    c.key for c in stage.companies(params["country"])
}:
    company_screen(params["country"], params["company"])
elif params.get("country") in active:
    country_screen(params["country"])
else:
    start_screen()
