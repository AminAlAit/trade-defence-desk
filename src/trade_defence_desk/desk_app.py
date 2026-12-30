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


@st.cache_resource(show_spinner=False)
def _board():
    from trade_defence_desk import free_reads  # slow to load, and only needed for a new read

    return free_reads.shared_board()


@st.cache_resource(show_spinner=False)
def _record() -> desk_data.Record:
    return desk_data.Record()


def _get_ready() -> None:
    """
    Load the AI libraries once the page shows, so the first new read starts sooner.
    """
    name = "trade_defence_desk.free_reads"
    if name not in sys.modules:
        threading.Thread(target=importlib.import_module, args=(name,), daemon=True).start()


@st.cache_data(show_spinner=False)
def _font() -> str:
    return base64.b64encode((desk_data.PAGE / "archivo.woff2").read_bytes()).decode()


def _file(name: str) -> str:
    return (desk_data.PAGE / name).read_text(encoding="utf-8")


def _ask() -> None:
    """
    A visitor wants to see one act read again. Only the acts of the examples can be asked for.
    The page repeats the question every second with the same token, to see how far the read is.
    """
    wanted = st.session_state["desk"].get("read") or {}
    number, token = wanted.get("id"), str(wanted.get("token"))
    asked = st.session_state.get("asked") or {}
    if number not in desk_data.examples():
        return
    celex = f"32026R{number}"  # the read is gone when somebody started the older page over
    if token != asked.get("token") or _board().get(celex) is None:
        _board().ask(celex)
        st.session_state["asked"] = {"number": number, "token": token}


@st.fragment
def _show() -> None:
    record = _record()
    data = desk_data.page(record.get(), reached=record.reached)
    if asked := st.session_state.get("asked"):
        number = asked["number"]
        if read := _board().get(f"32026R{number}"):
            steps = desk_data.new_steps(read, data["examples"][number])
            data["ask"] = steps | {"token": asked["token"]}
    DESK(key="desk", data=data, on_read_change=_ask)


st.set_page_config("Trade Defence Desk", layout="wide")
st.html(FRAME.replace("FONT", _font()))
DESK = st.components.v2.component(
    "trade_defence_desk",
    html=f'<div id="app"></div><template id="page">{_file("page.html")}</template>',
    css=_file("page.css"),
    js=_file("page.js"),
)
_show()
_get_ready()
