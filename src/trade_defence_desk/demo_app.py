"""
The M2 demo page. Start it with: uv run --env-file .env tdd demo

Four steps: read an act (live, through the AI Router), plant a slip, load the made-up
importer, and see what is at stake. The logic is in demo.py; this file only draws it.
"""

from __future__ import annotations

import os
import threading
import time
from concurrent.futures import Future, ThreadPoolExecutor

import pandas as pd
import streamlit as st

from trade_defence_desk import countries, demo, demo_parts
from trade_defence_desk.demo import Act, Reading

EXPECTED_SECONDS = 100  # a live read of 2026/2393 took 101 s on Thu 3 Dec
QUESTION = {
    "same_legal_entity": "Same legal entity?",
    "invoice_declaration": "Invoice declaration",
    "outside_scope": "Covered by the act?",
    "parser_model_disagree": "Parser and model disagree",
    "field_not_verified": "Not verified",
    "measure_needs_review": "Read the table",
}
TIER = {
    "identical": "✅ same name",
    "very_likely": "✅ very likely the same",
    "uncertain": "🟠 a person decides",
    "no_match": "no name matches: all other imports",
}
NOT_FOUND = "no matching measure found in the acts we read"
PRODUCT = {
    "taric_listed": "✅ yes: the act names this TARIC code",
    "cn_listed": "✅ yes: the act names this product code",
    "taric_not_listed": NOT_FOUND,
    "cn_not_listed": NOT_FOUND,
    "country_not_listed": NOT_FOUND,
    "ex_code_needs_taric": "🟠 the act covers part of this code: the description decides",
    "ex_code_without_taric": "🟠 the act covers part of this code: the description decides",
    "codes_disagree": "🟠 the TARIC and CN codes do not belong together",
    "no_product_code": "🟠 no product code on the line",
    "extended_measure": "🟠 an extended measure: a person reads it",
    "code_not_in_list": "🟠 the product code is not in the official list",
    "act_code_renumbered": "🟠 the act's product code has changed since: a person reads it",
}


def _if_covered(stake: demo.Stake) -> str:
    amount = demo.span(stake)
    return f"if covered: {amount}" if amount else ""


def _country(code: str) -> str:
    return min(countries.CODES.get(code, (code,)), key=len)


def _product(stake: demo.Stake, origins: list[str]) -> str:
    scope = stake.scope
    if scope.reason == "country_not_listed":
        listed = " and ".join(_country(c) for c in origins) or "no country"
        return (
            f"this act lists {listed} as origin; we found no duty in it for goods made in "
            f"{_country(stake.line.origin)}; check for an extension"
        )
    if scope.reason in PRODUCT:
        return PRODUCT[scope.reason]
    by_status = {"in_scope": "✅ yes", "out_of_scope": NOT_FOUND}
    return by_status.get(scope.status, "🟠 a person decides")


st.set_page_config(page_title="Trade Defence Desk", page_icon=":material/gavel:", layout="wide")
demo.load_env()

st.markdown(
    """
<style>
.block-container {padding-top: 2.2rem; max-width: 1380px;}
h1 {letter-spacing: -0.02em;}
.tdd-lead {font-size: 1.15rem; color: #4A5568; margin-top: -0.6rem;}
.tdd-quote {background: #FDFCF9; border: 1px solid #E2DED3; border-left: 5px solid #F2A541;
  border-radius: 10px; padding: 16px 20px; line-height: 1.65; font-size: 1.02rem;}
.tdd-quote mark {background: #FCE2B0; color: #172033; padding: 1px 3px; border-radius: 4px;}
.tdd-where {font-size: 0.85rem; color: #6B7280; margin-bottom: 6px;}
.tdd-big {font-size: 2.4rem; font-weight: 700; line-height: 1.1; color: #172033;}
.tdd-small {font-size: 0.9rem; color: #6B7280;}
</style>
""",
    unsafe_allow_html=True,
)


# ------------------------------------------------------------------ cached work


@st.cache_resource
def _executor() -> ThreadPoolExecutor:
    return ThreadPoolExecutor(max_workers=1)  # one live read at a time


@st.cache_resource
def _act(celex: str) -> Act:
    return demo.load(celex)


@st.cache_resource
def _matcher():
    return demo_parts.matcher()


@st.cache_data(ttl=20, show_spinner=False)
def _router_up() -> bool:
    return demo.router_up()


# ------------------------------------------------------------------ state


@st.cache_resource
def _shared() -> dict:
    """
    Live reads, shared by every browser tab of this page: a refresh never loses one, and a
    second click never starts a second read.
    """
    return {"lock": threading.Lock(), "job": None, "live": {}, "failed": {}}


@st.cache_resource
def _followed_by(celex: str) -> str | None:
    return demo.followed_by(_act(celex))


shared = _shared()
state = st.session_state
state.setdefault("slip", {})  # celex: (code, wrong rate)


def _reading(act: Act) -> Reading | None:
    return shared["live"].get(act.celex) or demo.recorded(act)


PUBLIC = os.environ.get("TDD_PUBLIC") == "1"  # streamlit_app.py sets it: no AI Router there


def _start_live(act: Act) -> None:
    if PUBLIC:
        return
    with shared["lock"]:
        if shared["job"] is not None:  # a double click, or a read already running
            return
        future: Future = _executor().submit(demo.read_live, act)
        shared["job"] = (act.celex, future, time.time())
        shared["failed"].pop(act.celex, None)
        shared["live"].pop(act.celex, None)  # until the new read is in, the recorded one


def _collect() -> None:
    """
    Move a finished live read into the shared state.
    """
    with shared["lock"]:
        if shared["job"] is None:
            return
        celex, future, _ = shared["job"]
        if not future.done():
            return
        shared["job"] = None
        try:
            shared["live"][celex] = future.result()
        except demo.LiveFailed as e:
            shared["failed"][celex] = str(e)
        except Exception as e:  # never let a thread crash the page
            shared["failed"][celex] = f"the live read stopped ({type(e).__name__})"


# ------------------------------------------------------------------ sidebar

with st.sidebar:
    st.markdown("### Trade Defence Desk")
    st.caption("M2 demo. Real EU acts, a made-up importer.")
    celex = st.selectbox(
        "Act",
        demo.demo_acts(),
        format_func=lambda c: f"Regulation (EU) {c[1:5]}/{int(c[6:])}",
    )
    up = not PUBLIC and _router_up()
    st.markdown(
        ":green-badge[:material/cloud_done: AI Router reachable]"
        if up
        else ":gray-badge[:material/cloud_off: AI Router offline: recorded answers]"
    )
    st.divider()
    st.markdown("**What ran**")
    best, matcher_source = _matcher()
    _, csv_source = demo_parts.importer_csv()
    sources = [
        demo_parts.Source("Reading and checks", "Python and the AI model", True),
        csv_source,
        matcher_source,
    ]
    sources_box = st.container()
    st.caption("Grey: a simple stand-in ran. It asks a person whenever it is unsure.")
    st.divider()
    st.caption(
        "Real: the acts, their rates and producer names. Invented: Bergmann Outdoor GmbH, "
        "its purchases and every euro amount."
    )

_collect()
act = _act(celex)

st.title("Trade Defence Desk")
st.markdown(
    '<p class="tdd-lead">Reads an EU anti-dumping act, checks every number, and shows an '
    "importer what is at stake.</p>",
    unsafe_allow_html=True,
)

read_tab, slip_tab, importer_tab, stake_tab = st.tabs(
    [
        ":material/description: 1. Read the act",
        ":material/bug_report: 2. Plant a slip",
        ":material/upload_file: 3. The importer",
        ":material/euro: 4. What is at stake",
    ]
)


# ------------------------------------------------------------------ shared pieces


def _rows_frame(views: list[demo.RowView], changed: str | None = None) -> pd.DataFrame:
    return pd.DataFrame(
        [
            {
                "Check": ("✅ Accepted" if v.accepted else "🟠 To a person"),
                "TARIC code": v.code + (" ✎" if v.code == changed else ""),
                "Company": v.company,
                "Duty rate": v.rate,
                "Why a person looks": v.reason,
                "Kind": v.kind,
            }
            for v in views
        ]
    )


ROW_COLUMNS = {
    "Check": st.column_config.TextColumn(width=115),
    "TARIC code": st.column_config.TextColumn(width=80),
    "Company": st.column_config.TextColumn(width=440),
    "Duty rate": st.column_config.TextColumn(width=85),
    "Why a person looks": st.column_config.TextColumn(width=360),
    "Kind": st.column_config.TextColumn(width="medium"),
}


def _show_rows(views: list[demo.RowView], key: str, changed: str | None = None, pick=True):
    frame = _rows_frame(views, changed)
    if not any(not v.accepted for v in views):
        frame = frame.drop(columns=["Why a person looks"])
    if not pick:
        st.dataframe(frame, hide_index=True, width="stretch", key=key, column_config=ROW_COLUMNS)
        return None
    return st.dataframe(
        frame,
        hide_index=True,
        width="stretch",
        on_select="rerun",
        selection_mode="single-row",
        key=key,
        column_config=ROW_COLUMNS,
    )


def _source_of(views: list[demo.RowView], row: demo.RowView) -> None:
    for section_id, lines in demo.quotes(act, views, row):
        st.markdown(
            f'<div class="tdd-where">Where it comes from: Regulation (EU) {act.number}, '
            f"{act.place(section_id)}</div>"
            f'<div class="tdd-quote">{"<br>".join(lines)}</div>',
            unsafe_allow_html=True,
        )


# ------------------------------------------------------------------ 1. read the act

with read_tab:
    reading = _reading(act)
    job = shared["job"]
    running = job is not None and job[0] == act.celex

    left, right = st.columns([3, 2], vertical_alignment="center")
    with left:
        if reading is None:
            st.info("No recorded answer for this act. Read it live.")
        elif reading.live:
            st.markdown(
                f":green-badge[:material/bolt: Live answer] read just now by "
                f"**{reading.served}** through the AI Router, in {reading.seconds:.0f} s."
            )
        else:
            st.markdown(
                f":blue-badge[:material/history: Recorded answer] read earlier by "
                f"**{reading.served}** through the AI Router."
            )
    with right:
        st.button(
            "Read it live with the AI Router",
            icon=":material/play_arrow:",
            type="primary",
            disabled=job is not None or not up,
            on_click=_start_live,
            args=(act,),
            width="stretch",
        )
        if not up:
            st.caption(
                "The AI Router is private: live reads run only on the team's laptop. Here, "
                "the page shows the answer recorded earlier."
            )
        if job is not None and not running:
            st.caption(f"A live read of Regulation (EU) {_act(job[0]).number} is running.")

    if celex in shared["failed"]:
        st.warning(
            f"The live read did not work: {shared['failed'][celex]}. "
            "The page shows the recorded answer instead.",
            icon=":material/sync_problem:",
        )

    @st.fragment(run_every=1 if running else None)
    def _progress() -> None:
        now = shared["job"]
        if now is None or now[0] != act.celex:
            return
        _, future, started = now
        waited = time.time() - started
        if future.done():
            st.rerun()
        if waited > 2 * EXPECTED_SECONDS:
            text = (
                f"The AI Router is slower than usual today: {waited:.0f} s. The recorded "
                "answer stays below; go on with the demo."
            )
        else:
            text = (
                f"The model is reading Regulation (EU) {act.number} now, through the AI "
                f"Router: {waited:.0f} s. Meanwhile, the recorded answer is below."
            )
        st.progress(min(waited / EXPECTED_SECONDS, 0.97), text=text)

    _progress()

    if reading is not None:
        live, before = shared["live"].get(act.celex), demo.recorded(act)
        if live and before:
            diff = demo.differences(before.answer, live.answer)
            if diff:
                st.warning("The live answer differs from the recorded one: " + "; ".join(diff))
            else:
                st.success(
                    "The live answer agrees with the recorded one: the same duty rows and "
                    "rates, product, codes and origin.",
                    icon=":material/check_circle:",
                )

        outcome = demo.check(act, reading.answer)
        counts = demo.tally(outcome)
        a, b, c = st.columns(3)
        a.metric("Duty rows, parser and model agree", f"{counts.rows_agree} of {counts.rows}")
        b.metric("Quotes found word for word", f"{counts.quotes_found} of {counts.quotes}")
        c.metric("The table", "Accepted" if counts.accepted else "To a person")

        st.subheader("The duty table")
        st.caption(
            "Python reads the table. The model reads it again; a row counts only when both "
            "agree. Rates are on the net, free-at-Union-frontier price, before duty. Click a "
            "row to see the act's own words."
        )
        views = demo.rows(outcome)
        if views:
            picked = _show_rows(views, key=f"rows-{celex}")
            chosen = picked.selection.rows if picked else []
            _source_of(views, views[chosen[0]] if chosen else views[0])
        else:
            st.info(
                "No duty table in this act: "
                + ("; ".join(outcome.reasons) or "it sets no duty rate."),
                icon=":material/info:",
            )

        st.subheader("The rest of the act, read by the model")
        st.caption("Each answer comes with a quote. Python looks the quote up in the act.")
        for f in demo.fields(outcome):
            mark = "✅" if f.found else "🟠"
            with st.expander(f"{mark} **{f.label}:** {f.value}"):
                if f.quote:
                    st.markdown(
                        f'<div class="tdd-where">{act.place(f.section_id or "")}, '
                        f"{'found in the act' if f.found else 'not found in the act'}</div>"
                        f'<div class="tdd-quote">{demo.highlight(f.quote, [])}</div>',
                        unsafe_allow_html=True,
                    )


# ------------------------------------------------------------------ 2. plant a slip

with slip_tab:
    reading = _reading(act)
    clean = demo.check(act, reading.answer) if reading else None
    views = demo.rows(clean) if clean else []
    named = [v for v in views if v.code != "none"]
    if reading is None or not named:
        st.info("This act has no coded duty rows to plant a slip into.")
    else:
        st.markdown(
            "On purpose, change one rate in the model's answer, the way a tired reader might. "
            "Do the checks catch it?"
        )
        one, two, three = st.columns([3, 2, 2], vertical_alignment="bottom")
        pick = one.selectbox(
            "Row",
            named,
            format_func=lambda v: f"{v.code}  {v.company}  ({v.rate})",
            key=f"slip-row-{celex}",
        )
        wrong = two.text_input(
            "The model's rate becomes", value=demo.swapped(pick.rate_text), key=f"slip-{pick.code}"
        )
        plant_it = three.button(
            "Plant the slip", type="primary", icon=":material/bug_report:", width="stretch"
        )
        if plant_it and wrong.strip():
            state.slip[celex] = (pick.code, wrong.strip())
        slip = state.slip.get(celex)
        if slip:
            code, now = slip
            try:
                planted = demo.check(act, demo.plant(reading.answer, code, now))
            except (StopIteration, ValueError) as e:
                st.error(f"That slip cannot be planted: {e}")
                planted = None
            if planted is not None:
                after = demo.rows(planted)
                hit = next((v for v in after if v.code == code), None)
                if hit is not None and not hit.accepted:
                    st.error(
                        f"**Caught.** {hit.reason}. The table goes to a person, with that reason.",
                        icon=":material/policy:",
                    )
                elif now == next((v.rate_text for v in views if v.code == code), None):
                    st.info("That is the right rate, so there is nothing to catch.")
                else:
                    st.warning(
                        "Not caught. This is the kind of miss the planted-error test counts."
                    )
                _show_rows(after, key=f"slip-rows-{celex}", changed=code, pick=False)
            if st.button("Undo the slip", icon=":material/undo:"):
                state.slip.pop(celex, None)
                st.rerun()


# ------------------------------------------------------------------ 3. the importer

with importer_tab:
    text, csv_source = demo_parts.importer_csv()
    upload = st.file_uploader("Upload a purchase CSV, or use the made-up importer", type="csv")
    if upload is not None:
        text = upload.getvalue().decode("utf-8-sig", errors="replace")
        csv_source = demo_parts.Source("Purchase lines", "your upload", True)
        sources[1] = csv_source
    lines, problems, check_source = demo_parts.check_rows(text)
    sources += [check_source]

    reading = _reading(act)
    outcome = demo.check(act, reading.answer) if reading else None
    duty_rows = outcome.extraction.duty_rows if outcome and outcome.extraction else []
    origins = outcome.extraction.origin_countries if outcome and outcome.extraction else []
    scope_of, scope_source = demo_parts.scope_check(act.celex, act.raw, act.sections, origins)
    sources += [scope_source]
    found, questions = demo.stakes(lines, duty_rows, scope_of, best)

    who = "Bergmann Outdoor GmbH (made up)" if upload is None else "your upload"
    a, b, c = st.columns(3)
    a.metric("Purchase lines read", len(lines), help=who)
    b.metric("Rows rejected", len(problems))
    c.metric("Lines the act may cover", sum(s.scope.status != "out_of_scope" for s in found))
    if problems:
        with st.expander(f"🟠 {len(problems)} rows rejected, with the reason"):
            st.dataframe(
                pd.DataFrame(
                    [{"Row": p.row, "Line": p.line_id, "Reason": p.reason} for p in problems]
                ),
                hide_index=True,
                width="stretch",
            )

    covered = st.toggle("Only lines the act may cover", value=True)
    shown = [s for s in found if s.scope.status != "out_of_scope" or not covered]
    if not shown:
        st.info("No purchase line matches this act's products and country.")
    else:
        st.table(
            pd.DataFrame(
                [
                    {
                        "Line": s.line.line_id,
                        "Goods": s.line.description,
                        "Made in": s.line.origin,
                        "Does the act cover the product?": _product(s, origins),
                        "Producer on the invoice": s.line.producer_name,
                        "Name in the act": (s.match.name or "") if s.match else "",
                        "Name check": TIER.get(s.match.tier, s.match.tier) if s.match else "",
                    }
                    for s in shown
                ]
            ),
            hide_index=True,
            border="horizontal",
        )


# ------------------------------------------------------------------ 4. what is at stake

with stake_tab:
    why_not = demo.no_sums(act, outcome, _followed_by(act.celex))
    if why_not:
        st.info(why_not, icon=":material/info:")
    else:
        if outcome is not None and not outcome.accepted:
            st.warning("The duty table is not accepted yet, so these sums wait for a person.")
        counted = [s for s in found if s.counted]
        low, high = demo.totals(found)
        waiting, more = demo.pending(found)
        left, right = st.columns([3, 2])
        with left:
            st.markdown("**Would cost, at last year's volumes**")
            lines_word = "line" if len(counted) == 1 else "lines"
            st.markdown(
                f'<div class="tdd-big">{demo.between(low, high) or "0 euros"}</div>'
                f'<div class="tdd-small">For the {len(counted)} {lines_word} the act covers. '
                "The parser's rates times last year's customs value: not a forecast.</div>",
                unsafe_allow_html=True,
            )
            if waiting:
                st.markdown(
                    f":orange-badge[:material/help: Not counted yet] {waiting} more lines, up to "
                    f"**{demo.euros(more)}**, if a person finds the act covers them."
                )
        with right:
            st.markdown("**Why a range**")
            st.caption(
                "The low end needs a person's answer: is the producer on the invoice the same "
                "legal entity as the company in the act, and is the invoice declaration there? "
                "Until then the desk shows both ends."
            )
        st.table(
            pd.DataFrame(
                [
                    {
                        "Line": s.line.line_id,
                        "Producer on the invoice": s.line.producer_name,
                        "Customs value last year": demo.euros(s.line.annual_customs_value_eur),
                        "Duty rate": s.rate,
                        "Would cost": demo.span(s) if s.counted else _if_covered(s),
                        "What happens next": s.note,
                    }
                    for s in found
                    if s.scope.status != "out_of_scope"
                ]
            ),
            hide_index=True,
            border="horizontal",
        )
        st.caption(
            "Duty rates on the net, free-at-Union-frontier price, before duty. Customs value: "
            "what the importer declared last year."
        )

        st.subheader("For a person to decide")
        st.caption("The questions that move the most money first.")
        if reading is not None and outcome is not None:
            questions = demo.table_questions(outcome) + questions
        ordered = demo.decision_list(questions)
        if not ordered:
            st.success("Nothing for a person.")
        else:
            st.table(
                pd.DataFrame(
                    [
                        {
                            "Money at stake": demo.euros(q.at_stake) if q.at_stake else "",
                            "Question": QUESTION.get(q.kind, q.kind),
                            "About": q.about,
                            "What to decide": q.question,
                        }
                        for q in ordered
                    ]
                ),
                hide_index=True,
                border="horizontal",
            )


# ------------------------------------------------------------------ what ran

with sources_box:
    for s in sources:
        mark = ":green[:material/check_circle:]" if s.real else ":gray[:material/pending:]"
        st.markdown(f"{mark} **{s.step}:** {s.by}")
