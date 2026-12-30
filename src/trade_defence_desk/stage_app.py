"""
The stage page. Start it with: uv run --env-file .env tdd demo

A start button, the watchlist and one page per company. The logic is in stage.py and the
five reads in stage_reads.py; this file only draws them.
"""

from __future__ import annotations

import html
import math
import os
import re
import time
from decimal import Decimal

import streamlit as st

from trade_defence_desk import demo, free_reads, stage, stage_reads

COUNTRY = "DE"  # the one market on stage
PUBLIC = os.environ.get("TDD_PUBLIC") == "1"  # streamlit_app.py sets it: free models only
INVENTED = "The companies are real. Their purchases and every euro amount are invented."
STATUS = {
    "reading": ("●", "Reading now"),
    "accepted": ("✓", "Accepted"),
    "to_person": ("!", "To a person"),
    "registered": ("◷", "Registered: duty may be collected later"),
    "failed": ("✗", "Read failed: try again"),
}
SHORT = {"registered": "Registered", "failed": "Read failed"}
SHORT_STEP = {
    "waiting": "Fetching",
    "fetched": "Fetched",
    "python_read": "Python read",
    "ai_reading": "AI reading",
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
    "no_match": "not named in the act: the rate for all others",
}
NOT_FOUND = "no matching measure found in the acts we read"
PART = "? a person decides: the act covers part of this code"
PRODUCT = {
    "taric_listed": "✓ product covered: TARIC code in the act",
    "cn_listed": "✓ product covered: CN code in the act",
    "ex_code_needs_taric": PART,
    "ex_code_without_taric": PART,
}
PYTHON_HELP = "the duty rate for the producer, on the net, free-at-Union-frontier price"
NUMBERS = {1: "One", 2: "Two", 3: "Three", 4: "Four", 5: "Five", 6: "Six"}
NB = "\N{NO-BREAK SPACE}"  # keeps "euros" with its number
EUR_LEX = "https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{}"
REGISTERS = "This act registers imports. It sets no duty rate yet."
WAITING = "Euros appear when both reads agree."
TABS = ["Read twice", "Name check", "The act's words", "Five steps"]
AI_STEP = {
    "waiting": "The AI model reads the act",
    "reading": "The AI model is reading the act",
    "landed": "The AI model read the act",
    "failed": "The AI model gave no answer",
}
FRESH = 3  # seconds a landing stays highlighted
QUOTE_MAX = 500  # characters of the act's own words that fit on one screen

# one palette per mode; the CSS below only names these
LIGHT = {
    "paper": "#F6F4EE",
    "ink": "#172033",
    "muted": "#4B5563",
    "faint": "#5F697B",
    "line": "#E2DED3",
    "rule": "#172033",
    "panel": "#FDFCF9",
    "tabbar": "#EEEBE2",
    "button": "transparent",
    "button-line": "#17203333",
    "hover": "#9C4F0E",
    "primary": "#172033",
    "primary-ink": "#FFFFFF",
    "go-edge": "#F2A541",
    "board": "#172033",
    "board-edge": "#172033",
    "board-row": "#22304A",
    "board-mine": "#2A3A5C",
    "board-muted": "#9AA5B8",
    "pale": "#E6EAF2",
    "amber": "#F2A541",
    "rust": "#9C4F0E",
    "cream": "#FCE2B0",
    "green": "#2E7D4F",
    "red": "#B3261E",
    "pill-green": "#2E7D4F",  # white text on a pill needs a dark enough colour
    "pill-red": "#B3261E",
    "quote": "#FDFCF9",
    "mark": "#FCE2B0",
    "mark-ink": "#172033",
}
DARK = {
    **LIGHT,
    "paper": "#0D1220",
    "ink": "#E6EAF2",
    "muted": "#A7B1C2",
    "faint": "#8C97AD",
    "line": "#2C3650",
    "rule": "#8D9AB3",
    "panel": "#121928",
    "tabbar": "#151C2C",
    "button": "#151C2C",
    "button-line": "#3A4766",
    "hover": "#F2A541",
    "primary": "#F2A541",
    "primary-ink": "#172033",
    "go-edge": "#9C4F0E",
    "board": "#18233A",
    "board-edge": "#34446A",
    "rust": "#F2B866",
    "green": "#3FA36B",
    "red": "#E0574F",
    "pill-green": "#256B42",
    "pill-red": "#B3261E",
    "quote": "#121A2A",
    "mark": "#5C4520",
    "mark-ink": "#FFF1D6",
}
CSS = """
/* everything is sized in rem; the root size follows the window, so a projector at
   1920x1080 shows the same layout as a laptop at 1280x720, only larger */
html {font-size: 16px; font-size: clamp(14px, min(1.25vw, 2.2222vh), 32px);}
#MainMenu, footer, header[data-testid="stHeader"], [data-testid="stToolbar"],
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"] {display: none !important;}
.stApp, [data-testid="stAppViewContainer"], [data-testid="stMain"] {background: var(--paper);
  color: var(--ink);}
.block-container {padding: 0.6rem 1.25rem 0.6rem; max-width: 100%;}
[data-testid="stMarkdownContainer"], .stButton button p, [data-testid="stPopover"] button p,
.stApp label p, [data-baseweb="tab"] p {font-family: "Segoe UI", system-ui, Roboto, Arial,
  sans-serif;}
[data-testid="stMarkdownContainer"] {color: var(--ink); font-size: 1rem; line-height: 1.35;}
/* Streamlit pulls each markdown block up by 1rem to hide a paragraph margin; the blocks here
   are divs with no such margin, so the pull would make them overlap what follows */
[data-testid="stMarkdownContainer"] {margin-bottom: 0 !important;}
/* the page refreshes every second while reads run: no grey flash on each refresh */
[data-stale="true"], .stale-element {opacity: 1 !important; transition: none !important;}

/* Streamlit's own widgets */
.stButton button, [data-testid="stPopover"] > div > button {background: var(--button);
  border: 1px solid var(--button-line);}
.stButton button p, [data-testid="stPopover"] button p {font-size: 1rem; font-weight: 700;
  color: var(--ink);}
.stButton button:hover:not(:disabled), [data-testid="stPopover"] button:hover {
  border-color: var(--hover);}
.stButton button:hover:not(:disabled) p, [data-testid="stPopover"] button:hover p {
  color: var(--hover);}
[data-testid="stPopover"] button svg {color: var(--ink); fill: var(--ink);}
[data-testid="stPopoverBody"] {background: var(--paper); border: 1px solid var(--line);
  max-width: 22rem;}
.stButton button[kind="primary"], .stButton button[kind="primary"]:hover {
  background: var(--primary); border-color: var(--primary) !important;}
.stButton button[kind="primary"] p, .stButton button[kind="primary"]:hover p {
  color: var(--primary-ink);}
[data-testid="stExpander"] details {border-color: var(--line); background: transparent;}
[data-testid="stExpander"] summary p {font-size: 0.95rem; color: var(--ink);}
[data-testid="stExpander"] summary svg {color: var(--ink); fill: var(--ink);}
.stApp label p {color: var(--ink); font-size: max(13px, 0.85rem);}

/* the top bar */
.st-key-tdd-header {border-bottom: 1px solid var(--line); padding-bottom: 0.35rem;
  margin-bottom: 0.3rem;}
.tdd-brand {font-family: Georgia, "Times New Roman", serif; font-weight: 700;
  font-size: 1.15rem; white-space: nowrap;}
.st-key-tdd-header .stButton button p, .st-key-tdd-header [data-testid="stPopover"] button p {
  font-size: max(13px, 0.85rem); font-weight: 600;}
.st-key-tdd-header .stToggle {justify-content: flex-end;}

/* a block of HTML that is one click: an invisible button lies over it, links stay on top */
[class*="st-key-hit-"] {position: relative;}
[class*="st-key-go-"] {position: absolute !important; inset: 0; z-index: 2; margin: 0 !important;}
[class*="st-key-go-"] div, [class*="st-key-go-"] button {width: 100% !important;
  height: 100% !important;}
[class*="st-key-go-"] button {opacity: 0; cursor: pointer;}
[class*="st-key-hit-"] .stElementContainer:has(a) {position: relative; z-index: 3;
  pointer-events: none;}
[class*="st-key-hit-"] a {pointer-events: auto;}
[class*="st-key-hit-"]:has(button:focus-visible) {outline: 0.2rem solid var(--amber);
  outline-offset: 0.1rem; border-radius: 0.4rem;}

/* status chips: an icon and a word, never colour alone */
.st {display: inline-flex; align-items: center; gap: 0.4em; padding: 0.2em 0.6em;
  border-radius: 0.35em; font-weight: 700; white-space: nowrap; line-height: 1.2;}
.st-accepted {background: var(--pill-green); color: #FFFFFF;}
.st-to_person {background: var(--amber); color: #172033;}
.st-registered {background: var(--cream); color: #172033;}
.st-failed {background: var(--pill-red); color: #FFFFFF;}
.st-reading {border: 2px dashed currentColor; padding: calc(0.2em - 2px) calc(0.6em - 2px);
  font-weight: 600; color: var(--amber);}
.st-idle {border: 2px dashed var(--board-muted); color: var(--board-muted); font-weight: 600;}
.st .el {font-variant-numeric: tabular-nums; font-weight: 400;}
.spin {display: inline-block; width: 0.85em; height: 0.85em; border: 0.15em solid currentColor;
  border-right-color: transparent; border-radius: 50%; animation: tdd-spin 1s linear infinite;
  box-sizing: border-box;}
@keyframes tdd-spin {to {transform: rotate(360deg);}}
.flip {animation: tdd-land 1.4s ease-out;}
@keyframes tdd-land {0% {transform: scale(1.12); box-shadow: 0 0 0 0 rgba(242,165,65,.95);}
  100% {transform: scale(1); box-shadow: 0 0 0 0.9rem rgba(242,165,65,0);}}
@media (prefers-reduced-motion: reduce) {.spin {animation-duration: 3s;} .flip {animation: none;}}

/* act numbers: a link to EUR-Lex, visible but quiet */
.stMarkdown a.r-link {font-family: Consolas, "Courier New", monospace; font-weight: 600;
  color: inherit; text-decoration: underline dotted; text-underline-offset: 0.22em;
  white-space: nowrap;}
.stMarkdown a.r-link:hover {text-decoration-style: solid;}
.stMarkdown a.plain {color: var(--ink); text-underline-offset: 0.2em;}
.stMarkdown a.plain:hover {color: var(--hover);}
.stMarkdown a .ext {font-family: "Segoe UI", Arial, sans-serif; font-size: 0.8em;
  margin-left: 0.15em; opacity: 0.8;}
.stMarkdown a.act-btn {display: inline-flex; align-items: center; gap: 0.4rem;
  margin: 0.2rem 0 0.9rem; padding: 0.45rem 0.9rem; border-radius: 0.5rem;
  background: var(--button); border: 1px solid var(--button-line); color: var(--ink);
  font-weight: 700; text-decoration: none; white-space: nowrap;}
.stMarkdown a.act-btn:hover {border-color: var(--hover); color: var(--hover);}
.stMarkdown a.act-btn .n {font-family: Consolas, "Courier New", monospace;}

/* start */
.tdd-start {padding: 3.2rem 2.5rem 0; max-width: 66rem;}
.tdd-q {font-family: Georgia, "Times New Roman", serif; font-size: 3.1rem; line-height: 1.12;
  margin: 0 0 2.6rem; font-weight: 700; max-width: 58rem;}
.tdd-ctx {margin: 0 0 1.4rem; font-size: 1.45rem; color: var(--muted);}
.st-key-read-acts {padding-left: 2.5rem;}
.st-key-read-acts button:hover {filter: brightness(1.25); transform: translateY(-1px);}
.st-key-read-acts button {border-radius: 0.6rem; padding: 1.1rem 1.8rem;
  box-shadow: 0 0.35rem 0 var(--go-edge);}
.st-key-read-acts button p {font-family: Georgia, "Times New Roman", serif !important;
  font-size: 2rem !important;}

/* the watchlist */
.ghead {display: flex; align-items: flex-end; justify-content: space-between;
  margin-bottom: 0.8rem;}
.ghead .t {font-family: Georgia, "Times New Roman", serif; font-size: 2.6rem; font-weight: 700;
  line-height: 1.05;}
.ghead .sub {margin-top: 0.25rem; font-size: 1.2rem; color: var(--muted);}
.gcount {text-align: right;}
.gcount .big {font-size: 2rem; font-weight: 800; font-variant-numeric: tabular-nums;}
.gcount .model {font-size: max(13px, 0.85rem); color: var(--muted);}
.st-key-wl {background: var(--board); border: 1px solid var(--board-edge); border-radius: 0.7rem;
  padding: 0.75rem 1.1rem 0.55rem;}
.wl-h {display: flex; gap: 0.8rem; align-items: baseline; margin-bottom: 0.4rem;}
.wl-t {color: var(--amber); font-weight: 800; letter-spacing: 0.12em; text-transform: uppercase;}
.wl-s {color: var(--board-muted); font-size: max(13px, 0.85rem);}
.wrow {display: grid; grid-template-columns: 7.2rem 13rem 9.6rem minmax(0, 1fr) 10rem;
  column-gap: 1rem; align-items: center; padding: 0.6rem; min-height: 5rem;
  color: #FFFFFF; border-radius: 0.3rem; box-sizing: border-box;}
[class*="st-key-hit-row-"] {border-bottom: 1px solid var(--board-mine);}
[class*="st-key-hit-row-"]:last-child {border-bottom: none;}
[class*="st-key-hit-row-"]:hover .wrow {background: var(--board-row);}
.wrow a.r-link {color: var(--board-muted) !important; font-size: 0.95rem;}
.wrow a.r-link:hover {color: #FFFFFF !important;}
.wcols {min-height: 0; color: var(--board-muted); font-size: max(12px, 0.74rem);
  text-transform: uppercase;
  letter-spacing: 0.08em; padding: 0.15rem 0.6rem 0.35rem; border-bottom: 1px solid
  var(--board-mine); border-radius: 0; align-items: end;}
.wcols b {display: block; color: var(--amber); font-weight: 800;}
.axis {position: relative; height: 0.95rem; margin-top: 0.15rem; text-transform: none;
  letter-spacing: 0; font-size: max(12px, 0.66rem); color: var(--board-muted);
  font-variant-numeric: tabular-nums;}
.axis span {position: absolute; top: 0; transform: translateX(-50%); white-space: nowrap;}
.axis span:first-child {transform: none;}
.axis span:last-child {transform: translateX(-100%);}
.goods {font-size: 1.15rem; font-weight: 600; line-height: 1.2;}
.goods small {display: block; font-size: max(12px, 0.76rem); letter-spacing: 0.12em;
  font-weight: 700;
  color: var(--board-muted); margin-top: 0.15rem; text-transform: uppercase;}
.wrow .co {font-size: 1.25rem; font-weight: 800; white-space: nowrap;}
.stc {font-size: 0.92rem;}
.mc {display: flex; flex-direction: column; gap: 0.22rem; min-width: 0;}
.mfig, .mnone2 {font-size: 1.3rem; font-weight: 800; line-height: 1.15; white-space: nowrap;
  font-variant-numeric: tabular-nums;}
.mfig {color: var(--amber);}
.mfig.zero, .mnone2 {color: #FFFFFF;}
.mfig .u {font-size: 0.8em; font-weight: 700; margin-left: 0.3em;}
.mnone2 .i {display: inline-grid; place-items: center; width: 1.3rem; height: 1.3rem;
  border-radius: 50%; font-size: max(13px, 0.8rem); background: var(--amber); color: #172033;
  margin-right: 0.45rem; vertical-align: 0.1em;}
.mnone2.reg .i {background: var(--cream);}
.mnone2.failed .i {background: var(--red); color: #FFFFFF;}
.mbar {position: relative; height: 0.8rem; background: var(--board-mine); border-radius: 0.15rem;}
.mbar.none {background: transparent; border: 1.5px dashed #5B6A8C;}
.mbar .s {position: absolute; top: 0; bottom: 0;}
.mbar .s.sol {background: var(--amber);}
.mbar .s.str {background: repeating-linear-gradient(45deg, var(--amber) 0 0.22rem,
  transparent 0.22rem 0.45rem); box-shadow: inset 0 0 0 1.5px var(--amber); min-width: 0.4rem;}
.mbar.skel {background: linear-gradient(90deg, var(--board-mine) 0%, #344670 50%,
  var(--board-mine) 100%); background-size: 200% 100%; animation: tdd-sh 1.6s linear infinite;}
@keyframes tdd-sh {to {background-position: -200% 0;}}
.mwhy {font-size: max(13px, 0.82rem); color: var(--pale); white-space: nowrap; overflow: hidden;
  text-overflow: ellipsis;}
.mwait {font-size: 0.95rem; color: var(--board-muted); font-weight: 600;}
.sw {display: inline-block; width: 0.9rem; height: 0.55rem; margin-right: 0.4rem;
  vertical-align: middle;}
.sw.dash {border: 1.5px dashed #5B6A8C;}
.striped {background: repeating-linear-gradient(45deg, var(--amber) 0 0.3rem, transparent 0.3rem
  0.6rem); box-shadow: inset 0 0 0 2px var(--amber);}
/* a phone: the act and its status, then the goods and the company, then the euros */
@media (max-width: 760px) {
  .wrow {grid-template-columns: minmax(0, 1fr) auto; row-gap: 0.45rem; padding: 0.8rem 0.2rem;}
  .wrow > :nth-child(1) {order: 1;} .wrow > :nth-child(2) {order: 3;}
  .wrow > :nth-child(3) {order: 4;} .wrow > :nth-child(5) {order: 2;}
  .wrow > :nth-child(4) {order: 5; grid-column: 1 / -1;}
  .wcols > :not(:nth-child(4)) {display: none;}
  .wrow > :nth-child(3), .wrow > :nth-child(5) {justify-self: end;}
  .axis span:nth-last-child(2) {display: none;}
  .mwhy {white-space: normal;}
  .ghead {gap: 1rem;} .gcount .big {font-size: 1.4rem; white-space: nowrap;}
}

/* the strip of five acts on a company page */
.st-key-strip {background: var(--board); border-radius: 0.6rem; padding: 0.35rem 0.8rem;
  margin-bottom: 0.2rem;}
.sl {display: flex; flex-direction: column;}
.sl-t {color: var(--amber); font-weight: 800; font-size: max(12px, 0.75rem); letter-spacing: 0.12em;
  text-transform: uppercase;}
.sl-c {color: #FFFFFF; font-weight: 800; font-variant-numeric: tabular-nums;}
.chipa {background: var(--board-row); border: 2px solid transparent; border-radius: 0.45rem;
  padding: 0.2rem 0.6rem; color: #FFFFFF; min-height: 3rem; display: flex;
  flex-direction: column; justify-content: center; gap: 0.15rem;}
[class*="st-key-hit-strip-"]:hover .chipa {background: #34466E; border-color: #5A6C96;}
.chipa.cur {border-color: var(--amber) !important;}
.ca-top {font-size: max(13px, 0.85rem); font-weight: 700; white-space: nowrap; overflow: hidden;
  text-overflow: ellipsis;}
.ca-top .n {font-family: Consolas, "Courier New", monospace; color: var(--amber);
  margin-right: 0.35rem;}
.chipa .st {font-size: max(12px, 0.78rem); align-self: flex-start;}

/* a company page: the name, the act, and the act chips */
.cname .t {font-family: Georgia, "Times New Roman", serif; font-size: 2.1rem; font-weight: 700;
  line-height: 1.05;}
.cname .cgoods {font-family: Georgia, "Times New Roman", serif; font-style: italic;
  font-size: 1.3rem; color: var(--muted); margin-left: 0.6rem;}
.cname .atitle {margin: 0.2rem 0 0.3rem; font-size: max(13px, 0.88rem); color: var(--muted);}
.stMarkdown .atitle a {color: var(--muted); text-underline-offset: 0.2em;}
.stMarkdown .atitle a:hover {color: var(--ink);}
@media (max-width: 1180px) {.atitle .wide {display: none;}}
.actb {background: var(--panel); border: 2px solid var(--line); border-radius: 0.5rem;
  padding: 0.4rem 0.7rem; font-size: 0.95rem; display: flex; flex-direction: column;
  gap: 0.2rem;}
.actb .from {font-size: max(12px, 0.75rem); letter-spacing: 0.12em; font-weight: 700;
  color: var(--muted);
  text-transform: uppercase; margin-right: 0.4rem;}
.actb .st {font-size: max(13px, 0.85rem); align-self: flex-start;}
[class*="st-key-hit-act-"]:hover .actb:not(.cur) {background: var(--tabbar);}
.actb.cur {border-color: var(--ink); box-shadow: inset 0 -0.25rem 0 var(--amber);}

/* left: the verdict and the money */
.verdict {background: var(--panel); border: 1px solid var(--line);
  border-left: 0.55rem solid var(--green); border-radius: 0.55rem; padding: 0.6rem 1rem;
  margin-bottom: 0.75rem;}
.verdict.v-to_person {border-left-color: var(--amber);}
.verdict.v-registered {border-left-color: #D9A54A;}
.verdict.v-failed {border-left-color: var(--red);}
.verdict.v-idle {border-left-color: var(--board-muted);}
.vword {font-family: Georgia, "Times New Roman", serif; font-size: 1.85rem; font-weight: 700;
  line-height: 1.15; display: flex; align-items: center; gap: 0.55rem;}
.vword .vi {font-family: "Segoe UI", Arial, sans-serif; font-size: 1.15rem; width: 1.9rem;
  height: 1.9rem; border-radius: 50%; display: inline-grid; place-items: center; flex: none;
  background: var(--pill-green); color: #FFFFFF;}
.v-to_person .vi {background: var(--amber); color: #172033;}
.v-registered .vi {background: var(--cream); color: #172033;}
.v-failed .vi {background: var(--red);}
.v-idle .vi {background: var(--board-muted);}
.v-accepted .vword {color: var(--green);}
.v-to_person .vword {color: var(--rust);}
.vline {margin-top: 0.3rem; font-size: 1.05rem;}
.vmeta {margin-top: 0.2rem; font-size: max(13px, 0.8rem); color: var(--muted);}
.money {background: var(--board); border: 1px solid var(--board-edge); color: #FFFFFF;
  border-radius: 0.7rem; padding: 1rem 1.2rem;}
.money.landed {animation: tdd-money 1.5s ease-out;}
@keyframes tdd-money {from {background: #F2A541;} to {background: var(--board);}}
.mlab {color: var(--amber); font-weight: 800; font-size: max(13px, 0.8rem); letter-spacing: 0.1em;
  text-transform: uppercase;}
.mhead {font-size: 1.1rem; font-weight: 700; margin: 0.35rem 0 0.1rem; color: #FFFFFF;}
.bignum {font-size: 2.5rem; font-weight: 800; color: var(--amber); line-height: 1.1;
  display: flex; flex-wrap: wrap; align-items: baseline; column-gap: 0.4rem;
  font-variant-numeric: lining-nums tabular-nums;}
.bignum .nw {white-space: nowrap; display: inline-flex; align-items: baseline; column-gap: 0.4rem;}
.bignum .to {font-size: 1.5rem; font-weight: 600;}
.bignum .eu {font-size: 1.35rem; font-weight: 700;}
.bars {display: grid; grid-template-columns: max-content minmax(3rem, 1fr) auto; column-gap: 0.8rem;
  row-gap: 0.6rem; align-items: center; margin-top: 0.6rem;}
.bl b {display: block; font-size: 0.95rem; color: #FFFFFF;}
.bl small {display: block; font-size: max(13px, 0.82rem); color: #C3CBD8; line-height: 1.25;
  white-space: nowrap;}
.track {height: 1.45rem; background: var(--board-mine); border-radius: 0.2rem; display: flex;
  overflow: hidden; border-left: 3px solid #FFFFFF;}
.track .solid {background: var(--amber);}
.bv {font-weight: 800; font-size: 0.95rem; font-variant-numeric: tabular-nums;
  white-space: nowrap; color: #FFFFFF;}
.mbase {margin-top: 0.5rem; font-size: max(13px, 0.88rem); color: var(--pale);}
.mstripe {margin-top: 0.5rem; font-size: max(13px, 0.82rem); color: var(--pale);
  border-top: 1px solid var(--board-mine); padding-top: 0.5rem; display: flex; gap: 0.6rem;}
.mstripe .sw {flex: none; margin-top: 0.2rem; width: 1.1rem; height: 0.7rem;}
.mnone {display: flex; gap: 0.9rem; align-items: center; margin-top: 0.8rem;}
.mnone .ic {flex: none; width: 3.2rem; height: 3.2rem; border-radius: 50%;
  border: 3px solid var(--amber); color: var(--amber); display: grid; place-items: center;
  font-size: 1.6rem; font-weight: 800;}
.mnone .big {font-size: 1.5rem; font-weight: 800; color: var(--amber); line-height: 1.2;}

/* left, while the AI model reads */
.reading {background: var(--board); color: #FFFFFF; border-radius: 0.7rem; padding: 1.6rem 1.8rem;
  display: flex; gap: 1.6rem; align-items: center;}
.reading .rd-spin {width: 5rem; height: 5rem; border-width: 0.45rem; color: var(--amber);
  flex: none;}
.rd-word {font-size: 2.4rem; font-weight: 800; line-height: 1.05; color: #FFFFFF;}
.rd-el {color: var(--amber); font-variant-numeric: tabular-nums; margin-left: 0.8rem;}
.rd-what {margin-top: 0.6rem; font-size: 1.15rem; color: var(--pale);}
.stMarkdown .rd-what a.r-link {color: var(--pale);}

/* right: the evidence tabs */
.st-key-ev {background: var(--panel); border: 1px solid var(--line); border-radius: 0.7rem;
  padding: 0 1rem 1rem; overflow: hidden;}
.st-key-ev [role="tablist"] {gap: 0.25rem; background: var(--tabbar);
  border-radius: 0.45rem 0.45rem 0 0; padding: 0.35rem 0.4rem 0; margin: 0 -1rem;}
.st-key-ev [data-testid="stTab"] {padding: 0.45rem 0.8rem 0.5rem; border-radius: 0.45rem 0.45rem
  0 0;}
.st-key-ev [data-testid="stTab"] p {font-size: 1rem; font-weight: 600; color: var(--muted);}
.st-key-ev [data-testid="stTab"]:hover p {color: var(--ink);}
.st-key-ev [data-testid="stTab"][aria-selected="true"] {background: var(--panel);}
.st-key-ev [data-testid="stTab"][aria-selected="true"] p {color: var(--ink);}
.st-key-ev .react-aria-SelectionIndicator {background-color: var(--amber);}
/* a long tab scrolls inside its card, never the page */
.st-key-ev [data-testid="stTabPanel"] {padding-top: 0.5rem; max-height: calc(100vh - 20.6rem);
  overflow-y: auto; padding-right: 0.3rem;}
.why-k {font-size: max(13px, 0.8rem); text-transform: uppercase; letter-spacing: 0.08em;
  color: var(--rust);
  font-weight: 800;}
.why-big {font-family: Georgia, "Times New Roman", serif; font-size: 1.6rem; font-weight: 700;
  margin: 0.3rem 0 0.2rem; line-height: 1.2;}
.why-r {font-size: 1.15rem; margin-bottom: 0.8rem;}
.pull {font-family: Georgia, "Times New Roman", serif; font-style: italic; font-size: 1.35rem;
  line-height: 1.3; border-left: 4px solid var(--amber); padding-left: 0.9rem;}
.ph {font-family: Georgia, "Times New Roman", serif; font-size: 1.3rem; margin: 0.2rem 0 0.6rem;
  font-weight: 700;}
.note {font-size: max(13px, 0.85rem); color: var(--muted); margin: 0.4rem 0;}
.tdd-table {width: 100%; border-collapse: collapse; margin: 0.2rem 0 0.6rem;}
.stMarkdown .tdd-table th, .stMarkdown .tdd-table td {border: none;
  border-bottom: 1px solid var(--line); padding: 0.45rem 0.5rem; text-align: left;
  font-size: 0.95rem; vertical-align: top; color: var(--ink);}
.stMarkdown .tdd-table th {white-space: nowrap; font-size: max(12px, 0.75rem);
  text-transform: uppercase;
  letter-spacing: 0.05em; color: var(--muted);
  border-bottom: 2px solid var(--rule); vertical-align: bottom;}
.stMarkdown .tdd-table td.rate {white-space: nowrap; font-weight: 800; font-size: 1.1rem;}
.stMarkdown .tdd-table td.yes {color: var(--green); font-weight: 700; white-space: nowrap;}
.stMarkdown .tdd-table td.no {color: var(--red); font-weight: 700;}
.stMarkdown .tdd-table td.code {font-family: Consolas, "Courier New", monospace; font-weight: 700;}
.stMarkdown .tdd-table td.r-money {font-weight: 800; white-space: nowrap;}
.stMarkdown .tdd-table.dense td {padding: 0.25rem 0.5rem; font-size: max(13px, 0.88rem);}
.stMarkdown .tdd-table.dense td.rate {font-size: 0.95rem;}
.ncard {display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr);
  gap: 0.25rem 1.1rem; border: 1px solid var(--line); border-radius: 0.5rem;
  padding: 0.4rem 0.8rem; margin-bottom: 0.4rem; background: var(--paper);}
.ncard .lid {grid-column: 1 / 3; display: flex; gap: 0.6rem; align-items: baseline;
  font-size: max(13px, 0.8rem); color: var(--muted); min-width: 0;}
.ncard .lid b {font-family: Consolas, "Courier New", monospace; color: var(--ink);
  font-size: 0.9rem;}

.nm {display: grid; grid-template-columns: max(3.6rem, 5em) minmax(0, 1fr);
  align-items: baseline;
  font-size: 0.95rem; line-height: 1.35;}
.nm > span {font-size: max(12px, 0.7rem); text-transform: uppercase; letter-spacing: 0.06em;
  color: var(--faint);}
.nm mark, .nv mark {background: var(--mark); color: var(--mark-ink); padding: 0 0.12em;
  border-radius: 0.15em;}
.nv {font-size: max(13px, 0.88rem); line-height: 1.3;}
.nv .tier {font-weight: 700; font-size: 0.92rem;}
.nv .cost {font-weight: 800; font-size: 1.1rem; font-variant-numeric: tabular-nums;
  margin-top: 0.15rem;}
.nv .cost.none {font-weight: 600; font-size: max(13px, 0.88rem); color: var(--muted);}
.landed {animation: tdd-wash 1.5s ease-out;}
@keyframes tdd-wash {from {background: var(--cream);} to {background: transparent;}}
.short {display: flex; gap: 0.6rem; flex-wrap: wrap; margin-bottom: 0.6rem;}
.chip {background: var(--paper); border: 1px solid var(--line); border-radius: 0.4rem;
  padding: 0.35rem 0.7rem;}
.chip b {font-size: 1.2rem; margin-right: 0.4rem;}
.art {font-size: max(12px, 0.78rem); text-transform: uppercase; letter-spacing: 0.08em;
  color: var(--muted);
  margin: 0.6rem 0 0.3rem; font-weight: 700;}
.tdd-quote {font-family: Georgia, "Times New Roman", serif; font-size: 1.02rem; line-height: 1.5;
  background: var(--quote); border-left: 4px solid var(--amber); padding: 0.2rem 0 0.2rem 0.9rem;}
.tdd-quote mark {background: var(--mark); color: var(--mark-ink); padding: 0 0.12em;
  border-radius: 0.15em;}
.steps-h {margin: 0.2rem 0 0.5rem; font-weight: 700; font-size: 1.05rem;}
.stMarkdown ol.tdd-steps {list-style: none; margin: 0; padding: 0;}
.stMarkdown ol.tdd-steps li {display: grid; grid-template-columns: 2.4rem 1fr auto;
  align-items: center; gap: 0.3rem; padding: 0.45rem 0; margin: 0;
  border-bottom: 1px solid var(--line); font-size: 1rem;}
.stMarkdown ol.tdd-steps li:last-child {border-bottom: none;}
.stMarkdown ol.tdd-steps .n {display: grid; place-items: center; width: 1.7rem; height: 1.7rem;
  border-radius: 50%; background: var(--ink); color: var(--paper); font-weight: 800;
  font-size: 0.9rem;}
.stMarkdown ol.tdd-steps li.muted .n {background: var(--line); color: var(--muted);}
.stMarkdown ol.tdd-steps .ic {display: inline-block; width: 1.4em; font-weight: 700;}
.stMarkdown ol.tdd-steps .why {display: block; font-size: max(13px, 0.85rem); color: var(--muted);}
.stMarkdown ol.tdd-steps .note {font-size: max(13px, 0.85rem); color: var(--muted);
  text-align: right;
  white-space: nowrap; font-variant-numeric: tabular-nums; margin: 0;}
.stMarkdown ol.tdd-steps li.muted, .stMarkdown ol.tdd-steps li.muted span {color: var(--faint);}
.dot {color: var(--amber); animation: tdd-pulse 1.6s ease-in-out infinite;}
@keyframes tdd-pulse {50% {opacity: 0.3;}}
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
    return free_reads.shared_board() if PUBLIC else stage_reads.Board()


@st.cache_resource(show_spinner=False)
def _checks(key: str, celex: str, attempt: int, _fetched: stage.Fetched) -> stage.Checks:
    return stage.check(key, _fetched)


def _html(text: str) -> None:
    # acts use long dashes; the page never shows one
    text = text.replace("\N{EM DASH}", "-").replace("\N{EN DASH}", "-")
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
        f'title="Open {number} on EUR-Lex (new tab)">{number}<span class="ext">↗</span></a>'
    )


def _origin(code: str) -> str:
    return stage.ORIGINS.get(code, code)


def _short(text: str) -> str:
    """
    The first part of a note: "none in 2025; a provisional duty..." gives "none in 2025".
    """
    return re.split(r"[;,]", text)[0].strip()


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


def _read_acts() -> None:
    _board().start()  # does nothing if the reads were started already
    _go(view="acts")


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


def _hit(name: str, body: str, label: str) -> bool:
    """
    A block of HTML that is one big click: an invisible button lies over it.
    Links inside it still open on their own.
    """
    with st.container(key=f"hit-{name}", gap=None):
        _html(body)
        return st.button(label, key=f"go-{name}", width="stretch")


def _model(reads: dict) -> str:
    """
    The names of the AI models that read the acts so far, usually just one.
    """
    found = []
    for read in reads.values():
        if read.verdict is not None:
            model = getattr(read.verdict.outcome.extraction, "model", None)
            if model and model not in found:
                found.append(model)
    return ", ".join(found)


def _saved_note(reads: dict) -> str:
    """
    One line when some reads are saved ones, with their dates. Empty when all are new.
    """
    days = list(dict.fromkeys(r.saved for r in reads.values() if r.saved))
    if not days:
        return ""
    return f"Reads marked saved are from {', '.join(days)}: no new read was possible just now."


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


def _header(key: str | None) -> None:
    """
    The same bar on every screen: the name, the way back, Start over and the dark mode.
    On the public page Start over clears the shared reads for every visitor.
    """
    with st.container(key="tdd-header"):
        brand, back, over, dark = st.columns([6, 1.5, 1.4, 1.3], vertical_alignment="center")
        brand.markdown('<div class="tdd-brand">Trade Defence Desk</div>', unsafe_allow_html=True)
        if key:
            back.button("← Watchlist", key="back", on_click=_go, kwargs={"view": "acts"})
        with over.popover("↺ Start over", width="stretch", key="start-over-pop", on_change="rerun"):
            whose = " for every visitor, unless one is still running," if PUBLIC else ""
            _html(f'<div class="note">Clears every read{whose} and goes back to the start.</div>')
            st.button("Yes, start over", key="start-over", on_click=_start_over, type="primary")
        dark.toggle("Dark mode", value=_dark(), key="dark-toggle", on_change=_flip_dark)


def _status(read: stage_reads.Read | None) -> tuple[str, str, str]:
    if read is None:
        return "reading", "", "Not started"
    if read.status == "reading":
        if read.slow:
            return "reading", "◔", "Taking longer, still reading"
        return "reading", "●", STEP[read.stage]
    icon, label = STATUS[read.status]
    return read.status, icon, label


def _chip(read: stage_reads.Read | None, short: bool = False) -> str:
    """
    One act's status: an icon and a word. While it reads, a spinner and the seconds.
    """
    if read is None:
        return '<span class="st st-idle">○ Not started</span>'
    status, icon, label = _status(read)
    flip = " flip" if _fresh(read) else ""
    if status == "reading":
        if short:
            label = "Still reading" if read.slow else SHORT_STEP[read.stage]
        return (
            f'<span class="st st-reading"><span class="spin"></span>{_e(label)}'
            f'<span class="el">{read.seconds:.0f} s</span></span>'
        )
    if short:
        label = SHORT.get(status, label)
    kept = '<span class="el">saved</span>' if read.saved else ""
    return f'<span class="st st-{status}{flip}"><span>{icon}</span>{_e(label)}{kept}</span>'


# ------------------------------------------------------------------ what it would cost


def _change(celex: str, v: stage.Verdict | None):
    """
    The counted lines, last year's cost, and the change a year at last year's volumes.
    None when nothing is summed.
    """
    if v is None or v.status != "accepted" or v.low is None or v.high is None:
        return None
    counted = [s for s in v.stakes if s.counted]
    if not counted:
        return None
    before = stage.before_cost(celex, counted)
    known = stage.ACTS[celex].before is not None  # without last year's rate, this act alone
    return counted, before, v.low - before, v.high - before, known


def _big(low, high) -> str:
    if low == high:
        return f'<span>{_money(low)}</span><span class="eu">euros</span>'
    return (
        f'<span>{_money(low)}</span><span class="to">to</span><span class="nw">'
        f'<span>{_money(high)}</span><span class="eu">euros</span></span>'
    )


def _headline(low, high, known: bool) -> tuple[str, str]:
    """
    The one number to remember, and what it means.
    """
    if not known:
        return "This act, a year:", _big(low, high)
    if low == high == 0:
        return (
            "No change from last year:",
            '<span>0 euros</span><span class="eu">more a year</span>',
        )
    if low >= 0:
        return "Extra a year:", _big(low, high)
    if high <= 0:
        return "Less a year:", _big(-high, -low)
    change = (
        f'<span>{_money(-low)} less</span><span class="to">to</span>'
        f'<span>{_money(high)} more</span><span class="eu">euros</span>'
    )
    return "Change a year:", change


def _no_euros(key: str, read: stage_reads.Read | None) -> str:
    if read is None or read.status == "reading":
        return WAITING
    if read.status == "failed":
        return "No euros yet: this read did not come back."
    v = read.verdict
    assert v is not None
    if v.status == "registered":
        return "No euros yet: no duty rate to apply."
    if v.status == "to_person":
        return "No euros yet: this act waits for a person."
    return "No euros yet. " + (
        v.reason or f"No purchase line of {stage.company(key).name} is covered by this act."
    )


def _range_why(s: demo.Stake) -> str:
    """
    One sentence on why a line has two possible amounts.
    """
    low, _, high = s.rate.partition(" to ")
    line = _e(s.line.line_id)
    if s.note.startswith("Is ") and s.match and s.match.name:
        return (
            f"{line}: the invoice says {_e(s.line.producer_name)}, the act "
            f"{_e(s.match.name)}. Same producer: {_e(low)}, if not {_e(high)}. A person checks."
        )
    if s.note.startswith("Ask the supplier"):
        return (
            f"{line} gets {_e(low)} only with a signed declaration naming the producer. "
            f"The invoice has none yet, so up to {_e(high)}."
        )
    return (
        f"{line}: the producer is in the act's annex at {_e(low)}. A person checks the signed "
        f"declaration that rate needs. Without it: {_e(high)}."
    )


def _range_short(s: demo.Stake) -> str:
    """
    The same reason in a few words, for the watchlist.
    """
    line = s.line.line_id
    if s.note.startswith("Is ") and s.match and s.match.name:
        return f"a person checks the {line} name"
    if s.note.startswith("Ask the supplier"):
        return f"no signed declaration on {line} yet"
    return f"a person checks the declaration on {line}"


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
    one scale.
    """
    v = read.verdict if read else None
    fresh = " landed" if v and _fresh(read) else ""
    kicker = '<div class="mlab">Would cost, at last year\'s volumes</div>'
    change = _change(celex, v)
    if change is None:
        icon = "◷" if v is not None and v.status == "registered" else "!"
        none = (
            f'<div class="mnone"><span class="ic">{icon}</span>'
            f'<span class="big">{_e(_no_euros(key, read))}</span></div>'
        )
        return f'<div class="money{fresh}">{kicker}{none}</div>'
    assert v is not None and v.low is not None and v.high is not None
    counted, before, low, high, known = change
    act = stage.ACTS[celex]
    goods = sum((s.line.annual_customs_value_eur for s in counted), Decimal(0))
    head, big = _headline(low, high, known)

    def width(amount) -> str:
        return f"{float(amount) / top * 100:.2f}%"

    def bar(label: str, small: str, track: str, value: str) -> str:
        return (
            f'<div class="bl"><b>{label}</b><small>{_e(small)}</small></div>'
            f'<div class="track">{track}</div><div class="bv">{_e(value)}</div>'
        )

    bars = ""
    if known:
        rate = str(act.before).replace(".", ",")
        solid = f'<span class="solid" style="width:{width(before)}"></span>'
        bars += bar(
            "Last year", f"{rate}{NB}%, {_short(act.before_text)}", solid, _between(before, before)
        )
    after = f'<span class="solid" style="width:{width(v.low)}"></span>'
    if v.high != v.low:
        after += f'<span class="striped" style="width:{width(v.high - v.low)}"></span>'
    bars += bar("With this act", _rates(counted), after, _between(v.low, v.high))
    base = f"{_count(len(counted), 'purchase line')}, worth {_money(goods)}{NB}euros last year."
    whys = [_range_why(s) for s in counted if s.low != s.high]
    stripe = ""
    if whys:
        stripe = (
            '<div class="mstripe"><span class="sw striped"></span>'
            f"<span>Why a range: {' '.join(whys)}</span></div>"
        )
    return (
        f'<div class="money{fresh}">{kicker}<div class="mhead">{head}</div>'
        f'<div class="bignum">{big}</div><div class="bars">{bars}</div>'
        f'<div class="mbase">{_e(base)}</div>{stripe}</div>'
    )


def _scale(reads: dict) -> tuple[float, float]:
    """
    One scale for the watchlist's bars: a round number just above the largest change,
    and the step between the marks on its axis.
    """
    top = 0.0
    for celex, read in reads.items():
        change = _change(celex, read.verdict)
        if change is not None:
            top = max(top, float(change[3]))
    if top <= 0:
        return 0.0, 0.0
    step = 10.0 ** (math.floor(math.log10(top)) - 1)
    for times in (1, 2, 5, 10, 20):
        if top / (step * times) <= 4:
            step *= times
            break
    return math.ceil(top / step) * step, step


def _axis(scale: float, step: float) -> str:
    if not scale:
        return '<div class="axis"></div>'  # keeps its height, so the rows do not move later
    marks = "".join(
        f'<span style="left:{i * step / scale * 100:.2f}%">{_money(i * step)}</span>'
        for i in range(round(scale / step) + 1)
    )
    return f'<div class="axis">{marks}</div>'


def _no_cell(icon: str, cls: str, why: str) -> str:
    return (
        f'<div class="mc"><span class="mnone2 {cls}"><span class="i">{icon}</span>No euros yet'
        f'</span><div class="mbar none"></div><span class="mwhy"><span class="sw dash"></span>'
        f"{_e(why)}</span></div>"
    )


def _cost_cell(celex: str, read: stage_reads.Read | None, scale: float) -> str:
    """
    The watchlist's money column: the change a year as a bar, the striped part uncertain.
    """
    v = read.verdict if read else None
    if read is not None and read.status == "failed":
        return _no_cell("✗", "failed", "The read did not come back")
    if v is None:
        return (
            '<div class="mc"><span class="mwait">Euros once both reads agree</span>'
            '<div class="mbar skel"></div></div>'
        )
    if v.status == "registered":
        return _no_cell("◷", "reg", "Registered: no rate yet")
    if v.status == "to_person":
        refused = read is not None and read.fetched is not None and read.fetched.refusal
        why = "Python could not read the table: a person reads it" if refused else ""
        return _no_cell("!", "", why or "A person reads this act first")
    change = _change(celex, v)
    if change is None:
        return _no_cell("i", "", _no_euros(stage.ACTS[celex].company, read))
    counted, _, low, high, known = change
    act = stage.ACTS[celex]
    if known and low == high == 0:
        rate = str(act.before).replace(".", ",")
        return (
            '<div class="mc"><span class="mfig zero">0 euros more</span>'
            f'<div class="mbar"></div><span class="mwhy">No change: {_e(rate)}{NB}%, '
            f"{_e(_short(act.before_text))}</span></div>"
        )
    if low < 0 or not scale:
        head, _ = _headline(low, high, known)
        fig = _between(low, high) if low >= 0 else head.rstrip(":")
        return f'<div class="mc"><span class="mfig">{_e(fig)}</span></div>'
    solid = f"{float(low) / scale * 100:.2f}%"
    striped = f"{float(high - low) / scale * 100:.2f}%"
    track = f'<span class="s sol" style="left:0;width:{solid}"></span>'
    why = ""
    if high != low:
        track += f'<span class="s str" style="left:{solid};width:{striped}"></span>'
        shorts = [_range_short(s) for s in counted if s.low != s.high]
        why = (
            '<span class="mwhy"><span class="sw striped"></span>'
            f"Striped: {_e('; '.join(shorts))}</span>"
        )
    return (
        f'<div class="mc"><span class="mfig">{_e(_between(low, high))}</span>'
        f'<div class="mbar">{track}</div>{why}</div>'
    )


# ------------------------------------------------------------------ the watchlist


@st.fragment(run_every=1)
def _watchlist() -> None:
    """
    The five acts, one row each. Rows fill in as each read lands; a row opens its company.
    """
    board = _board()
    reads = board.state()
    if bool(reads) != st.session_state.get("started", False):
        st.rerun()  # started or reset in another tab: draw the screen again
    found = stage.companies(COUNTRY)
    acts = stage.all_acts()
    country = next(c.name for c in stage.COUNTRIES if c.code == COUNTRY)
    model = _model(reads)
    model_html = f'<div class="model">AI model: {_e(model)}</div>' if model else ""
    _html(
        f'<div class="ghead"><div><div class="t">{_e(country)}</div><div class="sub">'
        f"{NUMBERS[len(found)]} importers. {NUMBERS[len(acts)]} recent acts.</div>"
        f'<div class="note">{_e(INVENTED)} {_e(_saved_note(reads))}</div></div>'
        f'<div class="gcount"><div class="big">{_e(board.summary())}</div>{model_html}</div></div>'
    )
    if not reads:
        st.button("Read the five acts", key="start-reads", on_click=_start_here, type="primary")
    scale, step = _scale(reads)
    with st.container(key="wl", gap=None):
        _html(
            '<div class="wl-h"><span class="wl-t">Watchlist</span><span class="wl-s">'
            "from the EU's Official Journal</span></div>"
            '<div class="wrow wcols"><span>Act</span><span>Goods, from</span><span>Company</span>'
            "<span><b>Would cost, at last year's volumes</b>extra a year"
            f"{_axis(scale, step)}</span><span>Status</span></div>"
        )
        for celex in acts:
            act, read = stage.ACTS[celex], reads.get(celex)
            name = stage.company(act.company).name
            row = (
                f'<div class="wrow">{_act_tag(celex)}'
                f'<div class="goods">{_e(act.product)}<small>{_e(_origin(act.origin))}</small>'
                f'</div><div class="co">{_e(name)}</div>{_cost_cell(celex, read, scale)}'
                f'<div class="stc">{_chip(read, short=True)}</div></div>'
            )
            if _hit(f"row-{celex}", row, f"Open {name}, act {act.number}"):
                _go(company=act.company, act=celex)
                st.rerun()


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
    seconds = rows = quotes = ""  # what steps 3 to 5 found, once the read is back
    if read is not None and read.verdict is not None:
        t = read.verdict.tally
        seconds = f"saved, {read.saved}" if read.saved else f"{read.seconds:.0f} s"
        rows = f"{t.rows_agree} of {_count(t.rows, 'row')}" if t.rows else "no duty rows"
        quotes = f"{t.quotes_found} of {_count(t.quotes, 'quote')}" if t.quotes else "no quotes"
        if read.verdict.status == "to_person":
            rows = quotes = "a person does this"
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
            "reading now" if now == "reading" else seconds,
        ),
        (
            "✓" if landed else "○",
            "Compared the two reads" if landed else "Compare the two reads",
            "every duty rate must be the same in both",
            rows,
        ),
        (
            "✓" if landed else "○",
            "Checked the AI model's answers" if landed else "Check the AI model's answers",
            "the text it cites must stand word for word in the act",
            quotes,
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


def _verdict(read: stage_reads.Read) -> str:
    """
    The answer in one word and one line: Accepted, To a person or Registered.
    """
    v = read.verdict
    assert v is not None
    model = getattr(v.outcome.extraction, "model", None)
    when = [f"Saved read of {read.saved}"] if read.saved else ["New read"]
    took = [] if read.saved else [f"{read.seconds:.0f} s"]
    by = ", ".join(when + ([model] if model else []) + took)
    word = STATUS[v.status][1]
    if v.status == "registered":
        word = "Registered"
        line = "Duty may be collected later. Both reads agree: no duty rows."
    elif v.status == "to_person":
        # the reason ends by saying no euros are summed: the money box says that
        line = v.reason.replace("The parser", "Python").removesuffix(
            " No euros are summed until then."
        )
    else:
        t = v.tally
        agree = "agrees" if t.rows == 1 else "agree"
        line = f"{t.rows_agree} of {_count(t.rows, 'row')} {agree}."
        if t.quotes:
            line += f" {t.quotes_found} of {t.quotes} quotes found word for word."
    icon = STATUS[v.status][0]
    return (
        f'<div class="verdict v-{v.status}"><div class="vword"><span class="vi">{icon}</span>'
        f'{_e(word)}</div><div class="vline">{_e(line)}</div>'
        f'<div class="vmeta">{_e(by)}</div></div>'
    )


def _reading(celex: str, read: stage_reads.Read) -> str:
    """
    While the AI model reads: the seconds so far, and what is ready already.
    """
    _, _, label = _status(read)
    if read.fetched is None:
        ready = "The act is on its way."
    elif read.fetched.refusal:
        ready = "Python could not read the table, so a person reads this act."
    else:
        ready = "Python's table is ready."
    if read.slow:
        ready = "This read is taking longer than usual. " + ready
    return (
        f'<div class="reading"><span class="spin rd-spin"></span><div>'
        f'<div class="rd-word">{_e(label)}<span class="rd-el">{read.seconds:.0f} s</span></div>'
        f'<div class="rd-what">The AI model reads act {_act_tag(celex)} on its own and must '
        f"quote it. {_e(ready)}</div></div></div>"
    )


def _left(key: str, celex: str, read: stage_reads.Read | None, reads: dict) -> None:
    """
    The answer: the verdict and what it would cost, or the read still under way.
    """
    if read is None:
        _html(
            '<div class="verdict v-idle"><div class="vword"><span class="vi">○</span>Not started'
            '</div><div class="vline">Start the reads to fetch the act and ask the AI model.'
            "</div></div>"
        )
        st.button("Read the five acts", key="start-reads", on_click=_start_here, type="primary")
        return
    if read.status == "reading":
        _html(_reading(celex, read))
        return
    if read.status == "failed":
        body = (
            '<div class="verdict v-failed"><div class="vword"><span class="vi">✗</span>'
            f'This read did not come back</div><div class="vline">{_e(read.reason)}</div>'
        )
        if read.fetched is not None:
            body += '<div class="vmeta">Nothing from this read is shown.</div>'
        _html(body + "</div>")
        label = "Read it again" if read.fetched else "Fetch it again"
        if st.button(label, key=f"again-{celex}-{read.attempt}"):
            _board().retry(celex)
            st.rerun()
        return
    _html(_verdict(read) + _euros(key, celex, read, _top(key, reads)))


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
    The table in a few chips, rate by rate: "39,8 % Hubei Unibon nonwovens Co Ltd".
    """
    by_rate: dict[str, list[str]] = {}
    for v in views:
        by_rate.setdefault(v.rate, []).append(v.company)
    chips = "".join(
        f'<span class="chip"><b>{_e(rate)}</b>{_e(", ".join(names).rstrip("."))}</span>'
        for rate, names in by_rate.items()
    )
    return f'<div class="short">{chips}</div>'


def _own_words(f: stage.Fetched | None, read: stage_reads.Read | None) -> None:
    if f is None:
        _html('<div class="note">Shown once the act is fetched.</div>')
        return
    _html(_act_button(f.celex))
    link = (
        f'<a class="plain" href="{_url(f.celex)}" target="_blank" rel="noopener">'
        f'the full act on EUR-Lex<span class="ext">↗</span></a>'
    )
    if f.refusal:  # its table did not read cleanly, so it is not quoted here
        clash = _two_rates(f)
        if not clash:
            _html(
                f'<div class="why-r">This act\'s duty table has {_e(_refusal(f))}, so Python '
                f"could not read it and it is not quoted here. Read {link}.</div>"
            )
            return
        _html(
            '<div class="why-r">This act sets two duties on the same producers: a '
            "countervailing duty and an anti-dumping duty. Python reads one rate per code, so "
            "it stops here and a person reads the act. Quoted from the act, highlighted: "
            "each producer on the invoices, its rate and its TARIC additional code.</div>"
            f"{clash}"
        )
        return
    if read is not None and read.verdict and read.verdict.rows:
        top = _in_short(read.verdict.rows)
        about = "Highlighted: the names and rates both reads agree on."
        parts = _words(f.act, read.verdict.rows)
    else:
        top = ""
        about = (
            "Article 1 of the act, as published. Marked: what the act does, "
            "the product codes and any rates."
        )
        parts = _article_one(f.act)
    quotes = "".join(
        f'<div class="art">{_e(_upper(f.act.place(section_id)))}</div>'
        f'<div class="tdd-quote">{"<br>".join(lines)}</div>'
        for section_id, lines in parts.items()
    )
    text = " ".join(" ".join(lines) for lines in parts.values())
    if len(re.sub(r"<[^>]+>", "", text)) > QUOTE_MAX:  # too long for one screen
        places = ", ".join(f.act.place(s) for s in parts)
        quotes = f'<div class="note">Where these rates stand: {_e(places)}. Read {link}.</div>'
        about = ""
    note = stage.ACTS[f.celex].note
    after = f'<div class="note">{_e(note)}</div>' if note else ""
    about_html = f'<div class="note">{about}</div>' if about else ""
    _html(f"{top}{about_html}{quotes}{after}")


def _act_button(celex: str) -> str:
    """
    A button that opens the whole act on EUR-Lex in a new tab.
    """
    number = _e(stage.ACTS[celex].number)
    return (
        f'<a class="act-btn" href="{_url(celex)}" target="_blank" rel="noopener" '
        f'title="Open {number} on EUR-Lex (new tab)">Open act <span class="n">{number}</span>'
        f'<span class="ext">↗</span></a>'
    )


def _two_rates(f: stage.Fetched) -> str:
    """
    The act's own lines for the producers on this company's invoices, their rates marked.
    """
    found = stage.two_rates(f.act)
    ours = {_fold(p) for p in stage.producers(stage.ACTS[f.celex].company)}
    texts = {s.section_id: s.text for s in f.act.sections}
    parts: dict[str, list[str]] = {}
    for t in found:
        mine = [n for n in t.names if _fold(n) in ours]
        if not mine:
            continue
        for r in t.rates:
            text = texts.get(r.section_id, "")
            at = text.find(f"{r.rate} {t.code}")
            begin = text.rfind(mine[0], 0, at) if at >= 0 else -1
            if begin < 0:
                continue
            lines = parts.setdefault(r.section_id, [])
            if not lines:
                heads = list(stage.DUTY_HEAD.finditer(text, 0, at))
                lines.append(f"<b>{_e(heads[-1].group(0))}</b>" if heads else "")
            name = f"<mark>{_e(mine[0])}</mark>"
            gap = text[begin + len(mine[0]) : at]
            row = f"<mark>{_e(r.rate)}</mark> <mark>{_e(t.code)}</mark>"
            lines.append(f"{name} {row}" if not gap.strip() else f"{name} ... {row}")
    return "".join(
        f'<div class="art">{_e(_upper(f.act.place(section_id)))}</div>'
        f'<div class="tdd-quote">{"<br>".join(x for x in lines if x)}</div>'
        for section_id, lines in parts.items()
    )


def _fold(name: str) -> str:
    return " ".join(name.casefold().split())


def _refusal(f: stage.Fetched) -> str:
    """
    Python's reason without its tail: the verdict already says a person reads the act.
    """
    return (f.refusal or "").removesuffix(", a person reads this act").rstrip(".")


def _duty_table(f: stage.Fetched | None, read: stage_reads.Read | None) -> str:
    """
    Python's rows beside the AI model's, and whether each stands word for word in the act.
    """
    if f is None:
        return '<div class="note">The table appears once the act is fetched.</div>'
    if f.refusal:
        return (
            '<div class="why-k">Why a person</div>'
            '<div class="why-big">Python could not read the duty table.</div>'
            f'<div class="why-r">{_e(_upper(_refusal(f)))}.</div>'
        )
    if not f.rows:
        note = REGISTERS if f.registration else "This act sets no duty rate."
        both = ""
        v = read.verdict if read else None
        if v is not None:  # both reads found no duty rows: say so, side by side
            ai = "0, agrees" if v.status in ("accepted", "registered") else "differs"
            both = _table(
                ["Read", "Rows with a duty rate"],
                [["Python read", ("0", "rate")], ["AI model read", (ai, "rate")]],
            )
        return f'{both}<div class="vline">{note}</div>'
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
        ("Python", "Python's read: " + PYTHON_HELP),
        ("AI model", "the AI model's own read"),
        ("In the act", "the names and the rate stand word for word in the act's own text"),
    ]
    return _table(head, rows, "tdd-table dense" if len(rows) > 3 else "tdd-table")


def _evidence(key: str, celex: str, read: stage_reads.Read | None, reads: dict) -> None:
    """
    The proof behind the answer, one tab each.
    """
    f = read.fetched if read else None
    with st.container(key="ev"):
        twice, names, words, steps = st.tabs(TABS, key=f"tabs-{celex}")
        with twice:
            title = "The duty table, read twice" if f is None or f.rows else "The duty table"
            if f is not None and f.refusal:  # the why block says it all
                title = ""
            head = f'<div class="ph">{title}</div>' if title else ""
            _html(f"{head}{_duty_table(f, read)}")
        with names:
            _lines(key, celex, reads)
        with words:
            _own_words(f, read)
        with steps:
            _html('<div class="steps-h">Same five steps for every act.</div>' + _steps(read))


# ------------------------------------------------------------------ the purchase lines


def _product(scope) -> str:
    by_status = {"in_scope": "✓ yes", "out_of_scope": NOT_FOUND}
    return PRODUCT.get(scope.reason) or by_status.get(scope.status, "? a person decides")


def _name(c: stage.LineCheck, f: stage.Fetched) -> str:
    if c.match:
        return TIER[c.match.tier]
    if f.refusal:
        return "waits for a person"
    if not f.rows:
        return "no duty rate yet"
    if any(r.category == "country_wide" for r in f.rows):
        return "one rate for the whole country"
    return "no name in the act to compare"


def _cost(read: stage_reads.Read, line_id: str) -> str | tuple[str, str]:
    verdict = read.verdict
    if verdict is None:
        return "no answer yet" if read.status == "failed" else "waits for both reads"
    if verdict.status in ("registered", "to_person"):
        return "no euros yet"
    stake = next((s for s in verdict.stakes if s.line.line_id == line_id), None)
    if stake is None:
        return "no euros yet"
    money = _between(stake.low, stake.high)
    return (money, "r-money") if stake.counted and money else stake.note


SUFFIXES = {"co", "ltd", "inc", "limited", "company", "corp", "gmbh"}


def _word(word: str) -> str:
    return word.lower().strip(".,;()")


def _marked(name: str, other: str) -> str:
    """
    A name with the words the other name lacks marked: "Hi-Tech" against "High-Tech".
    """
    theirs = {_word(w) for w in other.split()}
    out = []
    for w in name.split():
        differs = _word(w) not in theirs and _word(w) not in SUFFIXES
        out.append(f"<mark>{_e(w)}</mark>" if differs else _e(w))
    return " ".join(out)


def _goods(text: str) -> str:
    """
    A line's goods without the sizes: "Car tyres, for BMW complete summer wheel sets".
    """
    words = [p for p in text.split(", ") if not re.search(r"\d", p)]
    if not words:
        return text
    return ", ".join(dict.fromkeys([words[0], words[-1]]))


def _line_card(c: stage.LineCheck, read: stage_reads.Read) -> str:
    """
    One purchase line: the invoice's name against the act's, then the checks and the cost.
    """
    line = c.line
    assert read.fetched is not None
    act = c.match.name if c.match and c.match.name else ""
    ours, theirs = _marked(line.producer_name, act), _marked(act, line.producer_name)
    if act and "<mark>" in ours + theirs:  # spelled differently: show both, marked
        names = (
            f'<div class="nm"><span>Invoice</span><div>{ours}</div></div>'
            f'<div class="nm"><span>Act</span><div>{theirs}</div></div>'
        )
    else:
        names = f'<div class="nm"><span>Invoice</span><div>{_e(line.producer_name)}</div></div>'
    cost = _cost(read, line.line_id)
    if isinstance(cost, tuple):  # euros: big
        cost_html = f'<div class="cost">{_e(cost[0])}</div>'
    else:
        cost_html = f'<div class="cost none">{_e(cost)}</div>'

    goods = _e(f"{_goods(line.description)}, {_origin(line.origin)}")
    return (
        f'<div class="ncard"><div class="lid"><b>{_e(line.line_id)}</b>'
        f'<span title="{goods}">{goods}</span></div><div>{names}</div>'
        f'<div class="nv"><div class="tier">{_e(_name(c, read.fetched))}</div>'
        f"<div>{_e(_product(c.scope))}</div>{cost_html}</div></div>"
    )


def _lines(key: str, celex: str, reads: dict) -> None:
    """
    The purchase lines this act may cover: the name check and the product check.
    """
    company = stage.company(key)
    checks = [
        _checks(key, c, reads[c].attempt, reads[c].fetched)
        for c in company.acts
        if c in reads and reads[c].fetched is not None
    ]
    found = next((c for c in checks if c.celex == celex), None)
    if found is None:
        _html('<div class="note">Shown once the act is fetched.</div>')
        return
    read = reads[celex]
    cards = "".join(_line_card(c, read) for c in found.covered)
    _html(cards or '<div class="note">No line is covered by this act.</div>')
    if found.problems:
        with st.expander(f"Rows of the file that could not be read ({len(found.problems)})"):
            _html(_table(["Row", "Why"], [[p.row, p.reason] for p in found.problems]))


# ------------------------------------------------------------------ the company page


def _strip(celex: str, reads: dict, summary: str) -> None:
    """
    The five acts in a row with their status: one click opens any of them.
    """
    with st.container(key="strip"):
        cols = st.columns([1, 1.4, 1.4, 1.4, 1.4, 1.4], vertical_alignment="center")
        cols[0].markdown(
            f'<div class="sl"><span class="sl-t">Watchlist</span>'
            f'<span class="sl-c">{_e(summary)}</span></div>',
            unsafe_allow_html=True,
        )
        for col, other in zip(cols[1:], stage.all_acts(), strict=True):
            act = stage.ACTS[other]
            name = stage.company(act.company).name
            cur = " cur" if other == celex else ""
            # the country only tells two acts of one company apart
            several = len(stage.company(act.company).acts) > 1
            where = f", {_e(_origin(act.origin))}" if several else ""
            body = (
                f'<div class="chipa{cur}"><div class="ca-top"><span class="n">'
                f"{_e(act.number[5:])}</span>{_e(name)}{where}</div>"
                f"{_chip(reads.get(other), short=True)}</div>"
            )
            with col:
                if _hit(f"strip-{other}", body, f"Open {name}, act {act.number}"):
                    _go(company=act.company, act=other)
                    st.rerun()


def _long(heading: str) -> str:
    """
    The act's heading; on a narrow screen "Commission Implementing" is left out.
    """
    lead = "Commission Implementing "
    if not heading.startswith(lead):
        return _e(heading)
    return f'<span class="wide">{lead}</span>{_e(heading.removeprefix(lead))}'


def _head(company: stage.Company, celex: str, read: stage_reads.Read | None, reads: dict) -> None:
    """
    The company, the act on show linked to EUR-Lex, and a chip per act when it has two.
    """
    act = stage.ACTS[celex]
    f = read.fetched if read else None
    heading = f.heading if f else f"Regulation (EU) {act.number}"
    date = f" of {f.date}" if f and f.date else ""
    link = (
        f'<a href="{_url(celex)}" target="_blank" rel="noopener" title="Open it on EUR-Lex '
        f'(new tab)">{_long(heading)}{_e(date)}<span class="ext">↗</span></a>'
    )
    name = (
        f'<div class="cname"><span class="t">{_e(company.name)}</span>'
        f'<span class="cgoods">{_e(company.imports)}</span><div class="atitle">{link}, '
        f"{_e(act.product.lower())}, {_e(_origin(act.origin))}</div></div>"
    )
    if len(company.acts) < 2:
        _html(name)
        return
    cols = st.columns([4, *[1.3] * len(company.acts)], vertical_alignment="bottom")
    cols[0].markdown(name, unsafe_allow_html=True)
    for col, other in zip(cols[1:], company.acts, strict=True):
        cur = " cur" if other == celex else ""
        origin = _origin(stage.ACTS[other].origin)
        body = (
            f'<div class="actb{cur}"><div><span class="from">{_e(origin)}</span>'
            f'<span class="actn">{_e(stage.ACTS[other].number)}</span></div>'
            f"{_chip(reads.get(other), short=True)}</div>"
        )
        with col:
            if _hit(f"act-{other}", body, f"{origin} act {stage.ACTS[other].number}"):
                _go(company=company.key, act=other)
                st.rerun()


@st.fragment(run_every=1)
def _company(key: str, celex: str) -> None:
    """
    One company and one of its acts. It redraws every second, so a read that lands shows
    at once.
    """
    board = _board()
    reads = board.state()
    if bool(reads) != st.session_state.get("started", False):
        st.rerun()  # started or reset in another tab: draw the screen again
    company = stage.company(key)
    read = reads.get(celex)
    _strip(celex, reads, board.summary())
    _head(company, celex, read, reads)
    left, right = st.columns([0.44, 0.56], gap="medium")
    with left:
        _left(key, celex, read, reads)
        _html(f'<div class="note">{_e(INVENTED)}</div>')
    with right:
        _evidence(key, celex, read, reads)


# ------------------------------------------------------------------ the screens


def start_screen() -> None:
    importers = NUMBERS[len(stage.companies(COUNTRY))]
    acts = NUMBERS[len(stage.all_acts())]
    _html(
        '<div class="tdd-start"><div class="tdd-q">Does a new EU duty act hit an importer, '
        f'and what would it cost?</div><div class="tdd-ctx">{importers} German importers. '
        f'{acts} recent acts.</div><div class="note">{_e(INVENTED)}</div></div>'
    )
    started = bool(_board().state())
    label = f"{'Back to' if started else 'Read'} the {acts.lower()} acts"
    st.button(label, key="read-acts", on_click=_read_acts, type="primary")


def watchlist_screen() -> None:
    st.session_state["started"] = bool(_board().state())
    _watchlist()


def company_screen(key: str, celex: str) -> None:
    st.session_state["started"] = bool(_board().state())
    _company(key, celex)


_style()
params = st.query_params
keys = {c.key: c for c in stage.companies(COUNTRY)}
if params.get("company") in keys:
    chosen = keys[params["company"]]
    shown = params.get("act", "")
    if shown not in chosen.acts:  # no act asked for: the company's first
        shown = chosen.acts[0]
    _header(chosen.key)
    company_screen(chosen.key, shown)
elif params.get("view") == "acts" or params.get("country") == COUNTRY:
    _header(None)
    watchlist_screen()
else:
    _header(None)
    start_screen()
