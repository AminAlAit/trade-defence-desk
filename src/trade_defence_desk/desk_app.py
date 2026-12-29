"""
The desk page: what the daily check found, and five acts read from start to finish.
The page itself is desk_page/ (HTML, CSS and one script). Python gives it the data and reads an
act again when a visitor asks. On a laptop: uv run tdd demo --page desk
"""

from __future__ import annotations

import importlib
import sys
import threading

import streamlit as st

from trade_defence_desk import desk_data

# Streamlit's own frame, out of the way of the page
FRAME = """<style>
@import url('https://fonts.googleapis.com/css2?family=Archivo:wdth,wght@62..125,400..900&display=swap');
[data-testid="stHeader"], [data-testid="stStatusWidget"] {display: none;}
[data-testid="stMainBlockContainer"] {padding: 0; max-width: none;}
[data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] {gap: 0;}
[data-testid="stApp"] {background: #CFE0E6;}
[data-stale="true"] {opacity: 1 !important;}
</style>"""


@st.cache_resource(show_spinner=False)
def _board():
    from trade_defence_desk import free_reads  # slow to load, and only needed for a new read

    return free_reads.board()


@st.cache_data(ttl=600, show_spinner=False)
def _feed() -> dict:
    return desk_data.read_feed()


def _get_ready() -> None:
    """
    Load the AI libraries once the page shows, so the first new read starts sooner.
    """
    name = "trade_defence_desk.free_reads"
    if name not in sys.modules:
        threading.Thread(target=importlib.import_module, args=(name,), daemon=True).start()


def _file(name: str) -> str:
    return (desk_data.PAGE / name).read_text(encoding="utf-8")


def _ask() -> None:
    """
    A visitor wants to see one act read again. Only the acts of the examples can be asked for.
    """
    wanted = st.session_state["desk"].get("read") or {}
    celex = f"32026R{wanted.get('id')}"
    if wanted.get("id") in desk_data.examples():
        _board().ask(celex)
        st.session_state["asked"] = {"celex": celex, "token": str(wanted.get("token"))}


def _read():
    asked = st.session_state.get("asked")
    return _board().get(asked["celex"]) if asked else None


def _reading() -> bool:
    read = _read()
    return read is not None and read.stage not in ("done", "failed")


def _show() -> None:
    data = desk_data.page(_feed())
    if (read := _read()) is not None:
        example = data["examples"][read.celex.removeprefix("32026R")]
        token = st.session_state["asked"]["token"]
        data["ask"] = desk_data.new_steps(read, example) | {"token": token}
    DESK(key="desk", data=data, on_read_change=_ask)
    if _reading() != st.session_state["following"]:  # start or stop looking every second
        st.rerun()


st.set_page_config("Trade Defence Desk", layout="wide")
st.html(FRAME)
DESK = st.components.v2.component(
    "trade_defence_desk",
    html=f'<div id="app"></div><template id="page">{_file("page.html")}</template>',
    css=_file("page.css"),
    js=_file("page.js"),
)
st.session_state["following"] = _reading()
st.fragment(_show, run_every=1 if st.session_state["following"] else None)()
_get_ready()
