"""
The desk page in Streamlit: it shows without a key, and a visitor can only ask for the examples.
"""

import re
import runpy
from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest

from trade_defence_desk import desk_data, stage_reads

PAGE = Path(desk_data.__file__).with_name("desk_app.py")


def test_the_page_shows_without_a_key(monkeypatch):
    monkeypatch.delenv("OMNIROUTE_KEY", raising=False)
    monkeypatch.setattr(desk_data, "ONLINE", "http://localhost:1/none")
    st.cache_data.clear()
    at = AppTest.from_file(str(PAGE), default_timeout=60).run()
    assert not at.exception


def test_one_act_can_be_read_again_and_a_running_read_is_shared():
    board = stage_reads.Board(fetch=lambda _: b"", read=lambda *_, **__: {})
    started = []
    board._work = started.append  # no thread does any work here
    assert board.ask("32026R2656")
    assert not board.ask("32026R2656")
    board._set(board.get("32026R2656"), stage="done")
    assert board.ask("32026R2656")
    assert set(board.state()) == {"32026R2656"}


def test_the_same_question_twice_starts_one_read(monkeypatch):
    """
    The page repeats its question every second. Only a new token starts a new read.
    """
    asked = []
    monkeypatch.setattr(stage_reads.Board, "ask", lambda _, celex: asked.append(celex))
    monkeypatch.setattr(stage_reads.Board, "get", lambda _, celex: celex if asked else None)
    monkeypatch.setattr(desk_data, "ONLINE", "http://localhost:1/none")
    at = AppTest.from_file(str(PAGE), default_timeout=60).run()
    page = runpy.run_path(str(PAGE))
    state = {}
    monkeypatch.setattr(st, "session_state", state)
    for number, token in [("2650", "a"), ("2650", "a"), ("2650", "b"), ("9999", "c"), (None, "d")]:
        state["desk"] = {"read": {"id": number, "token": token}}
        page["_ask"]()
    assert not at.exception
    assert asked == ["32026R2650", "32026R2650"]
    assert state["asked"] == {"number": "2650", "token": "b"}
    asked.clear()  # somebody started the older page over, and the read is gone
    state["desk"] = {"read": {"id": "2650", "token": "b"}}
    page["_ask"]()
    page["_ask"]()
    assert asked == ["32026R2650"]


def test_the_about_page_says_what_the_app_is_and_who_made_it():
    html = (desk_data.PAGE / "page.html").read_text(encoding="utf-8")
    about = html.split('<when test="isAbout">')[1].split("</when>")[0]
    for words in [
        "What it is",
        "Who worked on it",
        "What it can't do",
        ">Amin<",
        ">Suma<",
        ">Shiar<",
    ]:
        assert words in about, words
    for profile in ["AminAlAit", "sumalatha0808", "ShiarOs"]:
        assert f'href="https://github.com/{profile}"' in about, profile


def test_no_page_says_who_made_which_part():
    files = [*PAGE.parent.glob("*.py"), *desk_data.PAGE.glob("*.json")]
    for file in files:
        words = file.read_text(encoding="utf-8").replace("AminAlAit", "")
        assert not re.search(r"\b(Amin|Suma|Shiar|teammate)\b", words), file.name


def test_the_template_has_no_plain_table_tags():
    """
    The browser would move the <each> tags out of a real table.
    """
    html = (desk_data.PAGE / "page.html").read_text(encoding="utf-8")
    assert "<x-table" in html and "<table" not in html and "<tr" not in html
