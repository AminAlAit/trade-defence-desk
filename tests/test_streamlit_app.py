"""
The cloud entry file: the desk page with or without keys, and the older pages on request.
"""

from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest

from trade_defence_desk import demo

ENTRY = Path(__file__).resolve().parents[1] / "streamlit_app.py"


def entry(monkeypatch, **params) -> AppTest:
    for name in ("TS_AUTHKEY", "OMNIROUTE_URL", "OMNIROUTE_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("TDD_PUBLIC", "0")  # the entry file sets it; undone after the test
    monkeypatch.setattr(demo, "load_env", lambda *_: None)
    monkeypatch.setattr(demo, "router_up", lambda *_, **__: False)
    st.cache_resource.clear()
    st.cache_data.clear()
    at = AppTest.from_file(str(ENTRY), default_timeout=90)
    for name, value in params.items():
        at.query_params[name] = value
    return at.run()


def words(at: AppTest) -> str:
    return " ".join(str(m.value) for m in at.markdown)


def test_the_desk_page_shows_even_without_keys(monkeypatch):
    at = entry(monkeypatch)
    assert not at.exception
    assert "Does a new EU duty act hit an importer" not in words(at)


def test_the_stage_page_on_request(monkeypatch):
    at = entry(monkeypatch, page="stage")
    assert not at.exception
    assert "Does a new EU duty act hit an importer" in words(at)
    assert "for every visitor" in words(at)


def test_the_older_page_on_request(monkeypatch):
    at = entry(monkeypatch, page="classic")
    assert not at.exception
    assert "Does a new EU duty act hit an importer" not in words(at)
    assert "Reads an EU anti-dumping act" in words(at)


def test_the_public_page_knows_nothing_of_the_private_router():
    code = ENTRY.read_text(encoding="utf-8")
    assert "ROUTER_URL" not in code and "ROUTER_TOKEN" not in code
