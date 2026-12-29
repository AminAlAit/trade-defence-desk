"""
The desk page in Streamlit: it shows without a key, and a visitor can only ask for the examples.
"""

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


def test_the_template_has_no_plain_table_tags():
    """
    The browser would move the <each> tags out of a real table.
    """
    html = (desk_data.PAGE / "page.html").read_text(encoding="utf-8")
    assert "<x-table" in html and "<table" not in html and "<tr" not in html
