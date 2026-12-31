"""
The desk page: what the daily check found, and five acts read from start to finish.
The page itself is desk_page/ (HTML, CSS and one script). Python gives it the data and reads an
act again when a visitor asks. On a laptop: uv run tdd demo --page desk
"""

from __future__ import annotations

import base64
import importlib
import sys
import threading

import streamlit as st

from trade_defence_desk import desk_data

# Streamlit's own frame, out of the way of the page. The font has to be declared out here:
# a component of its own cannot bring one.
FRAME = """<style>
@font-face {
  font-family: Archivo; font-weight: 400 900; font-stretch: 62% 125%; font-display: swap;
  src: url(data:font/woff2;base64,FONT) format("woff2");
}
[data-testid="stHeader"], [data-testid="stStatusWidget"] {display: none;}
html {font-size: 100% !important;}
[data-testid="stMainBlockContainer"] {padding: 0; max-width: none;}
[data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] {gap: 0;}
[data-testid="stApp"] {background: #CFE0E6;}
[data-stale="true"] {opacity: 1 !important;}
</style>"""


NEW_READS = 5  # new reads one visit can start: all visitors share the reads of a day


@st.cache_resource(show_spinner=False)
def _board():
    from trade_defence_desk import free_reads  # slow to load, and only needed for a new read

    return free_reads.shared_board()


@st.cache_resource(show_spinner=False)
def _runs():
    from trade_defence_desk import desk_runs

    return desk_runs.Runs()


@st.cache_resource(show_spinner=False)
def _record() -> desk_data.Record:
    return desk_data.Record()


def _get_ready() -> None:
    """
    Load the AI libraries once the page shows, so the first new read starts sooner.
    """
    name = "trade_defence_desk.desk_runs"
    if name not in sys.modules:
        threading.Thread(target=importlib.import_module, args=(name,), daemon=True).start()


@st.cache_data(show_spinner=False)
def _font() -> str:
    return base64.b64encode((desk_data.PAGE / "archivo.woff2").read_bytes()).decode()


def _file(name: str) -> str:
    return (desk_data.PAGE / name).read_text(encoding="utf-8")


def _find(number: str, run: str) -> dict | None:
    """
    One read of an act as the page shows it. A finished read on the board goes into the list of
    earlier results here, also when nobody has looked at it.
    """
    read = _board().get(f"32026R{number}")
    now = _runs().of(read, number, desk_data.examples()[number]["act"]) if read else None
    return now if now and now["id"] == run else _runs().get(number, run)


def _start(number: str) -> tuple[str, bool]:
    """
    A new read, or the newest one there is when this visit has started enough of them.
    """
    state, board, celex = st.session_state, _board(), f"32026R{number}"
    if state.get("new_reads", 0) >= NEW_READS:
        return _runs().newest(number), True
    if board.ask(celex):  # False: the read of somebody else still runs, and counts for them
        state["new_reads"] = state.get("new_reads", 0) + 1
    run = str(board.get(celex).attempt)
    state.setdefault("mine", {})[number] = run
    return run, False


def _ask() -> None:
    """
    A visitor opens the reading window. It shows the last read of this act they asked for. If there
    is none, or they press "Read it again", a new read starts. They can also open an earlier result
    by its number. Only the acts of the examples can be asked for. The page repeats the question
    every second with the same token, to see how far the read is.
    """
    wanted = st.session_state["desk"].get("read") or {}
    number, token = wanted.get("id"), str(wanted.get("token"))
    if number not in desk_data.examples():
        return
    asked, earlier, full = st.session_state.get("asked") or {}, str(wanted.get("run") or ""), False
    if token == asked.get("token"):
        run, full = asked["run"], asked["full"]
    elif earlier or wanted.get("new"):
        run = earlier
    else:
        run = st.session_state.get("mine", {}).get(number, "")
    if run != "saved" and not _find(number, run):  # also when the older page was started over
        run, full = (_runs().newest(number), False) if earlier else _start(number)
    st.session_state["asked"] = {"number": number, "token": token, "run": run, "full": full}


def _read() -> dict | None:
    """
    The read this visitor looks at: the one they asked for, not a newer one of somebody else, or an
    earlier one they opened.
    """
    if not (asked := st.session_state.get("asked")):
        return None
    number = asked["number"]
    run = _find(number, asked["run"]) or desk_data.saved_runs()[number]
    return {**asked, "run": run, "past": _runs().past(number)}


@st.fragment
def _show() -> None:
    """
    The read has a part of its own, so the page is not sent again with every second of it.
    """
    record = _record()
    data = desk_data.page(record.get(), reached=record.reached)
    DESK(key="desk", data=data, on_read_change=_ask)
    READ(key="read", data=_read() or {})


st.set_page_config("Trade Defence Desk", layout="wide")
st.html(FRAME.replace("FONT", _font()))
DESK = st.components.v2.component(
    "trade_defence_desk",
    html=f'<div id="app"></div><template id="page">{_file("page.html")}</template>',
    css=_file("page.css"),
    js=_file("template.js") + _file("page.js"),
)
READ = st.components.v2.component("trade_defence_read", html="<i hidden></i>", js=_file("read.js"))
_show()
_get_ready()
