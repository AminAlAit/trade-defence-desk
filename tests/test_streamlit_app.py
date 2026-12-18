"""
The cloud entry file: the stage page when the router answers, else the older page.
"""

from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from trade_defence_desk import demo

ENTRY = Path(__file__).resolve().parents[1] / "streamlit_app.py"


def entry(monkeypatch, router: bool, **params) -> AppTest:
    monkeypatch.delenv("TS_AUTHKEY", raising=False)
    monkeypatch.setenv("TDD_PUBLIC", "0")  # the entry file sets it; undone after the test
    monkeypatch.setattr(demo, "load_env", lambda *_: None)
    monkeypatch.setattr(demo, "router_up", lambda *_, **__: router)
    st.cache_resource.clear()
    st.cache_data.clear()
    at = AppTest.from_file(str(ENTRY), default_timeout=90)
    for name, value in params.items():
        at.query_params[name] = value
    return at.run()


def words(at: AppTest) -> str:
    return " ".join(str(m.value) for m in at.markdown)


def test_router_up_shows_the_stage_page_without_start_over(monkeypatch):
    at = entry(monkeypatch, router=True)
    assert not at.exception
    assert "Does a new EU duty act hit an importer" in words(at)
    assert not [b for b in at.button if b.key == "start-over"]


@pytest.mark.parametrize(("router", "params"), [(False, {}), (True, {"page": "classic"})])
def test_otherwise_the_older_page(monkeypatch, router, params):
    at = entry(monkeypatch, router, **params)
    assert not at.exception
    assert "Does a new EU duty act hit an importer" not in words(at)
    assert "Reads an EU anti-dumping act" in words(at)
