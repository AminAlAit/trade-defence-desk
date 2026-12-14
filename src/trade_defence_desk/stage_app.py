"""
The stage page. Start it with: uv run --env-file .env tdd demo

Start, Germany, one page per company, and the hand-over. The logic is in stage.py and the five
reads in stage_reads.py; this file only draws them.
"""

from __future__ import annotations

import html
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
WAIT = "The euros wait for both reads."
AI_STEP = {
    "reading": "The AI model is reading the act",
    "landed": "The AI model read the act",
    "failed": "The AI model gave no answer",
}
FRESH = 3  # seconds a landing stays highlighted

st.set_page_config(
    page_title="Trade Defence Desk", layout="wide", initial_sidebar_state="collapsed"
)
demo.load_env()

st.markdown(
    """
<style>
#MainMenu, footer, header[data-testid="stHeader"], [data-testid="stToolbar"],
[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"] {display: none !important;}
.block-container {padding-top: 1.6rem; max-width: 1560px;}
.stMarkdown p, .stMarkdown div, .stMarkdown td, .stMarkdown th, .stMarkdown span,
.stButton button p, summary p {font-family: Arial, sans-serif;}
.stMarkdown p, .stMarkdown div, .stMarkdown td, .stMarkdown th {font-size: 22px; line-height: 1.4;}
.stButton button p {font-size: 22px; font-weight: 700;}
.stButton button:disabled {opacity: 0.35;}
.stButton button[kind="primary"] {background: #172033; border-color: #172033;}
.stButton button[kind="primary"] p {color: #FFFFFF;}
[data-testid="stExpander"] summary p {font-size: 20px;}
.tdd-title {font-family: Georgia, serif !important; font-size: 48px !important; font-weight: 700;}
.tdd-company {font-family: Georgia, serif !important; font-size: 40px !important; font-weight: 700;}
.tdd-head {font-family: Georgia, serif !important; font-size: 28px !important; margin: 26px 0 8px;}
.tdd-lead {font-size: 26px !important; color: #4A5568;}
.tdd-small {font-size: 18px !important; color: #6B7280;}
.tdd-foot {font-size: 16px !important; color: #6B7280; border-top: 1px solid #E2DED3;
  margin-top: 36px; padding-top: 10px;}
.tdd-board {background: #172033; color: #FFFFFF; border-radius: 10px; padding: 12px 22px;}
.tdd-board .top {display: flex; justify-content: space-between; color: #F2A541;
  font-weight: 700; letter-spacing: 0.08em;}
.tdd-board table {width: 100%; border-collapse: collapse;}
.tdd-board th {color: #9AA5B8; font-size: 16px !important; text-align: left; padding: 4px 8px;}
.tdd-board td {border-top: 1px solid #2A3550; padding: 6px 8px;
  font-family: "Courier New", monospace !important; color: #FFFFFF;}
.tdd-board tr.mine td {background: #22304A;}
.tdd-board .st {display: inline-block; padding: 1px 10px; border-radius: 6px; font-weight: 700;
  font-family: Arial, sans-serif; font-size: 20px;}
.st-reading {color: #F2A541;}
.st-accepted {background: #2E7D4F; color: #FFFFFF;}
.st-to_person {background: #F2A541; color: #172033;}
.st-registered {border: 2px solid #FFFFFF; color: #FFFFFF;}
.st-failed {background: #B3261E; color: #FFFFFF;}
.flip {animation: tdd-flip 0.9s ease-out;}
@keyframes tdd-flip {0% {transform: rotateX(90deg); background: #F2A541;} 100% {transform: none;}}
.dot {color: #F2A541; animation: tdd-pulse 1.6s ease-in-out infinite;}
@keyframes tdd-pulse {50% {opacity: 0.3;}}
.landed {animation: tdd-land 1.5s ease-out;}
@keyframes tdd-land {from {background: #FCE2B0;} to {background: transparent;}}
.tdd-act {border-left: 6px solid #F2A541; padding-left: 20px; margin-top: 30px;}
.tdd-table {width: 100%; border-collapse: collapse; margin: 10px 0;}
.tdd-table th {text-align: left; border-bottom: 2px solid #172033; padding: 6px 10px;}
.tdd-table td {border-bottom: 1px solid #E2DED3; padding: 6px 10px; vertical-align: top;}
.tdd-steps div {margin: 2px 0;}
.tdd-steps .muted {color: #9AA5B8;}
.tdd-band {border: 3px solid #172033; border-radius: 10px; padding: 14px 22px; margin: 14px 0 6px;}
.band-reading {border-color: #F2A541;}
.band-accepted {border-color: #2E7D4F;}
.band-to_person {background: #F2A541; border-color: #F2A541;}
.band-failed {border-color: #B3261E;}
.tdd-band b {font-size: 26px;}
.tdd-euro {background: #172033; color: #FFFFFF; border-radius: 10px; padding: 16px 24px;}
.tdd-euro div {color: #FFFFFF;}
.tdd-euro .big {font-family: Georgia, serif !important; font-size: 72px !important;
  line-height: 1.1;}
.tdd-quote {background: #FDFCF9; border: 1px solid #E2DED3; border-left: 5px solid #F2A541;
  border-radius: 10px; padding: 16px 20px; line-height: 1.65;}
.tdd-quote mark {background: #FCE2B0; color: #172033; padding: 1px 3px; border-radius: 4px;}
</style>
""",
    unsafe_allow_html=True,
)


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


def _go(**params) -> None:
    st.query_params.from_dict(params)


def _start_country(code: str) -> None:
    _board().start()
    _go(country=code)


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


def _footer(sources: list | None = None) -> None:
    def mark(name: str) -> str:
        if not sources:
            return ""
        mine = [s for s in sources if s.by.startswith(name)]
        return " ✓" if mine and all(s.real for s in mine) else " (stand-in)"

    _html(
        f'<div class="tdd-foot">Reading and checks: Amin{" ✓" if sources else ""} · '
        f"Purchase lines and name check: Suma{mark('Suma')} · "
        f"Row and product checks: Shiar{mark('Shiar')}</div>"
    )
    with st.expander("For rehearsals"):
        st.button("Start over", key="start-over", on_click=_start_over)


def _signature(reads: dict, acts) -> tuple:
    """
    What the tables of this screen depend on. When it changes, the whole screen is drawn again.
    """
    out = []
    for celex in acts:
        r = reads.get(celex)
        if r is None:
            out.append((celex,))
        else:
            out.append((celex, r.attempt, r.fetched is not None, r.stage in ("done", "failed")))
    return tuple(out)


def _status(read: stage_reads.Read | None) -> tuple[str, str, str]:
    if read is None:
        return "reading", "", "Not started"
    if read.status == "reading":
        return "reading", "●", STEP[read.stage]
    icon, label = STATUS[read.status]
    return read.status, icon, label


# ------------------------------------------------------------------ the arrivals board


@st.fragment(run_every=1)
def _arrivals(acts: tuple[str, ...]) -> None:
    board = _board()
    reads = board.state()
    if acts and _signature(reads, acts) != st.session_state.get("drawn"):
        st.rerun()
    rows = ""
    for celex in stage.all_acts():
        act, read = stage.ACTS[celex], reads.get(celex)
        status, icon, label = _status(read)
        flip = " flip" if _fresh(read) else ""
        cells = [
            act.number,
            act.product,
            stage.ORIGINS[act.origin],
            stage.company(act.company).name,
        ]
        rows += f'<tr class="{"mine" if celex in acts else ""}">'
        rows += "".join(f"<td>{_e(c)}</td>" for c in cells)
        rows += f'<td><span class="st st-{status}{flip}">{icon} {_e(label)}</span></td></tr>'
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
            AI_STEP["landed" if landed else "failed" if failed else "reading"],
            "" if landed or failed else "reading now",
        ),
        ("✓" if landed else "○", "Compare the two reads", ""),
        ("✓" if landed else "○", "Find every quote in the act", ""),
    ]
    out = ""
    for icon, text, note in steps:
        muted = ' class="muted"' if icon == "○" else ""
        small = f' <span class="tdd-small">{_e(note)}</span>' if note else ""
        out += f"<div{muted}>{icon} {_e(text)}{small}</div>"
    return f'<div class="tdd-steps">{out}</div>'


def _band(key: str, read: stage_reads.Read | None) -> str:
    fresh = " landed" if _fresh(read) and read.stage in ("done", "failed") else ""
    if read is None or read.status == "reading":
        ready = "Python's table is ready." if read and read.fetched else "The act is on its way."
        body = f"<b>● The AI model is reading the act.</b><div>{ready} {WAIT}</div>"
        return f'<div class="tdd-band band-reading">{body}</div>'
    if read.status == "failed":
        if read.fetched is None:
            body = "<b>✗ The act could not be fetched from the EU Publications Office.</b>"
        else:
            body = (
                f"<b>✗ This read did not come back</b><div>{_e(read.reason)}</div>"
                "<div>Nothing from this read is shown.</div>"
            )
        return f'<div class="tdd-band band-failed{fresh}">{body}</div>'
    v = read.verdict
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
        quotes = f" · {t.quotes_found} of {t.quotes} quotes found word for word" if t.quotes else ""
        body = (
            f"<b>✓ Accepted</b><div>{t.rows_agree} of {_count(t.rows, 'row')} agree{quotes}</div>"
        )
    out = f'<div class="tdd-band band-{v.status}{fresh}">{body}{by}</div>'
    return out + (_euros(key, v, fresh) if v.status == "accepted" else "")


def _euros(key: str, v: stage.Verdict, fresh: str) -> str:
    if v.low is None:
        why = v.reason or f"No purchase line of {stage.company(key).name} is covered by this act."
        middle = f"<div>No euros summed. {_e(why)}</div>"
    else:
        notes = sorted({s.note for s in v.stakes if s.counted and s.low != s.high})
        why = f" A range until a person settles: {' '.join(notes)}" if notes else ""
        lines = _count(v.counted, "line")
        middle = f'<div class="big">{_e(v.euros)}</div><div>For {lines}.{_e(why)}</div>'
    return (
        f'<div class="tdd-euro{fresh}"><div>Would cost, at last year\'s volumes</div>{middle}</div>'
    )


@st.fragment(run_every=1)
def _progress(key: str, celex: str) -> None:
    board = _board()
    read = board.get(celex)
    _html(_steps(read) + _band(key, read))
    if read is not None and read.status == "failed":
        label = "Read it again" if read.fetched else "Fetch it again"
        if st.button(label, key=f"again-{celex}-{read.attempt}"):
            board.retry(celex)
            st.rerun()


def _ai_cells(read: stage_reads.Read, row: dict) -> tuple[str, str]:
    if read.verdict is None:
        return ("reading", "") if read.status == "reading" else ("no answer", "")
    views = [v for v in read.verdict.rows if (v.code, v.company) == (row["code"], row["company"])]
    if not views:
        return "not in the AI read", ""
    view = views[0]
    quoted = [
        c
        for c in read.verdict.outcome.checks
        if c.quote and c.field_path.startswith(f"duty_rows[{view.index}].")
    ]
    found = all(c.status == "quote_found" for c in quoted)
    quote = ("found" if found else "not found") if quoted else ""
    return f"{view.rate}, {'agrees' if view.accepted else 'differs'}", quote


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


def _act(read: stage_reads.Read | None, celex: str, key: str) -> None:
    act = stage.ACTS[celex]
    f = read.fetched if read else None
    heading = f.heading if f else f"Regulation (EU) {act.number}"
    date = f'<div class="tdd-small">of {_e(f.date)}</div>' if f and f.date else ""
    _html(
        f'<div class="tdd-act"><div class="tdd-head">From {stage.ORIGINS[act.origin]}</div>'
        f"<div><b>{_e(heading)}</b></div>{date}</div>"
    )
    if f is not None and f.refusal:
        _html(f"<div>Python could not read the table: {_e(f.refusal)}</div>")
    elif f is not None:
        cls = "landed" if read.verdict and _fresh(read) else ""
        rows = []
        for row in stage.python_table(f):
            ai, quote = _ai_cells(read, row)
            rows.append([row["company"], row["rate"], (ai, cls), (quote, cls)])
        head = ["Producer in the act", ("Python", PYTHON_HELP), "AI model", "Quote"]
        _html(_table(head, rows))
    _progress(key, celex)
    if f is not None and read.verdict and read.verdict.rows:
        with st.expander("The act's own words"):
            for section_id, lines in _words(f.act, read.verdict.rows).items():
                _html(
                    f'<div class="tdd-small">{_e(f.act.place(section_id))}</div>'
                    f'<div class="tdd-quote">{"<br>".join(lines)}</div>'
                )


# ------------------------------------------------------------------ the purchase lines


def _product(scope) -> str:
    by_status = {"in_scope": "✓ yes", "out_of_scope": NOT_FOUND}
    return PRODUCT.get(scope.reason) or by_status.get(scope.status, "? a person decides")


def _cost(verdict: stage.Verdict | None, line_id: str) -> str:
    if verdict is None:
        return "waits for both reads"
    if verdict.status == "registered":
        return "no duty rate yet"
    if verdict.status == "to_person":
        return "nothing summed: a person reads the act"
    stake = next(s for s in verdict.stakes if s.line.line_id == line_id)
    return demo.span(stake) if stake.counted and demo.span(stake) else stake.note


def _lines(company: stage.Company, checks: list[stage.Checks], reads: dict) -> None:
    if not checks:
        return
    problems = checks[0].problems
    _html(
        f'<div class="tdd-head">{_e(company.name)}\'s purchase lines these acts may cover</div>'
        f'<div class="tdd-small">{len(checks[0].lines) + len(problems)} lines read · '
        f"Row check (Shiar): {len(problems)} rejected</div>"
    )
    rows = []
    for found in checks:
        verdict = reads[found.celex].verdict
        for c in found.covered:
            name = TIER[c.match.tier] if c.match else "one rate for the whole country"
            made_in = stage.ORIGINS.get(c.line.origin, c.line.origin)
            cost = _cost(verdict, c.line.line_id)
            rows.append(
                [
                    c.line.line_id,
                    c.line.description,
                    made_in,
                    c.line.producer_name,
                    name,
                    _product(c.scope),
                    cost,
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
    _html(_table(head, rows) if rows else "<div>No line is covered by these acts.</div>")
    if len(checks) == len(company.acts):
        others = stage.not_covered(checks)
        with st.expander(f"Lines these acts do not cover ({len(others)})"):
            _html(
                _table(
                    ["Line", "Goods", "Made in"],
                    [
                        [o.line_id, o.description, stage.ORIGINS.get(o.origin, o.origin)]
                        for o in others
                    ],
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
        f'<div class="tdd-lead">{NUMBERS[len(found)]} importers. {NUMBERS[len(acts)]} acts '
        "from December 2026.</div>"
    )
    st.session_state["drawn"] = ()
    _arrivals(())
    for pair in [found[i : i + 2] for i in range(0, len(found), 2)]:
        for col, company in zip(st.columns(2), pair, strict=False):
            with col.container(border=True):
                lines = "".join(
                    f"<div>{stage.ORIGINS[stage.ACTS[c].origin]} {stage.ACTS[c].number}</div>"
                    for c in company.acts
                )
                _html(
                    f'<div class="tdd-company">{_e(company.name)}</div>'
                    f"<div>{_e(company.imports)}</div>{lines}"
                )
                st.button(
                    f"Open {company.name}",
                    key=f"open-{company.key}",
                    on_click=_go,
                    kwargs={"country": code, "company": company.key},
                )
    _footer()


def company_screen(code: str, key: str) -> None:
    company = stage.company(key)
    reads = _board().state()
    st.session_state["drawn"] = _signature(reads, company.acts)
    others = stage.companies(code)
    cols = st.columns([1.2, *[1] * len(others), 1.6])
    cols[0].button("← Germany", key="back", on_click=_go, kwargs={"country": code})
    for col, other in zip(cols[1:], others, strict=False):
        col.button(
            other.name,
            key=f"bar-{other.key}",
            on_click=_go,
            type="primary" if other.key == key else "secondary",
            kwargs={"country": code, "company": other.key},
        )
    cols[-1].button("Next: Suma and Shiar", key="next", on_click=_go, kwargs={"screen": "next"})
    _arrivals(company.acts)
    _html(f'<div class="tdd-company">{_e(company.name)} · {_e(company.imports.lower())}</div>')
    checks = []
    for celex in company.acts:
        read = reads.get(celex)
        _act(read, celex, key)
        if read is not None and read.fetched is not None:
            checks.append(_checks(key, celex, read.attempt, read.fetched))
    _lines(company, checks, reads)
    _footer(checks[0].sources if checks else None)


def handover_screen() -> None:
    _html(
        '<div class="tdd-title">Next</div>'
        + _table(
            [],
            [
                ["Suma", "the purchase lines and the name matcher"],
                ["Shiar", "the row check and the product check"],
            ],
        )
    )
    _footer()


params = st.query_params
active = {c.code for c in stage.COUNTRIES if c.active}
if params.get("screen") == "next":
    handover_screen()
elif params.get("country") in active and params.get("company") in {
    c.key for c in stage.companies(params["country"])
}:
    company_screen(params["country"], params["company"])
elif params.get("country") in active:
    country_screen(params["country"])
else:
    start_screen()
