"""
The stage page, clicked through with Streamlit's AppTest and a fake board: no fetch, no router.
"""

import dataclasses
import gzip
import re
import time
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from trade_defence_desk import demo, stage, stage_reads

PAGE = Path(stage.__file__).with_name("stage_app.py")
ACTS = Path(__file__).parent / "fixtures" / "stage"
TWO_RATES = (
    "The parser could not read the table: one TARIC additional code with two rates. "
    "A person reads this act. No euros are summed until then."
)


def fetched(celex: str) -> stage.Fetched:
    saved = celex if celex != "32026R2650" else "32026R2656"  # no copy of the tyres act
    raw = gzip.decompress((ACTS / f"{saved}.xhtml.gz").read_bytes())
    return stage.prepare(celex, raw, 0.6)


def answer(f: stage.Fetched) -> dict:
    rows = [
        {
            "taric_additional_code": row.taric_additional_code,
            "category": row.category,
            "rate_text": row.rate_text,
            "names": row.names,
            "section_id": row.section_id,
        }
        for row in f.rows
    ]
    return {
        "celex": f.celex,
        "provider": "ai-router",
        "model": "glm-5.3",
        "prompt_version": "test",
        "tokens_in": 0,
        "tokens_out": 0,
        "latency_ms": 0,
        "reading": {"duty_rows": rows},
    }


def read(celex: str, now: str) -> stage_reads.Read:
    """
    One act's read in a given state: waiting, python_read, ai_reading, done or failed.
    """
    key = stage.ACTS[celex].company
    started = time.time() - 60
    if now in ("waiting",):
        return stage_reads.Read(celex, key, now, started, 1)
    f = fetched(celex)
    if celex == "32026R2650":
        f = dataclasses.replace(f, rows=[], refusal="one TARIC additional code with two rates")
    if now == "failed":
        reason = "The AI Router gave no answer within 3.5 minutes."
        return stage_reads.Read(celex, key, now, started, 1, f, None, reason, started + 50)
    if now != "done":
        return stage_reads.Read(celex, key, now, started, 1, f)
    if celex == "32026R2650":
        verdict = stage.verdict(key, fetched(celex), None)
        verdict = dataclasses.replace(verdict, reason=TWO_RATES)
    else:
        verdict = stage.verdict(key, f, answer(f))
    return stage_reads.Read(celex, key, now, started, 1, f, verdict, "", started + 50)


class FakeBoard:
    def __init__(self, states: dict[str, str] | None = None):
        self.reads = {celex: read(celex, now) for celex, now in (states or {}).items()}
        self.started = 0
        self.retried = []
        self.resets = 0

    def start(self) -> bool:
        self.started += 1
        return self.started == 1

    def retry(self, celex: str) -> bool:
        self.retried.append(celex)
        return True

    def reset(self) -> None:
        self.resets += 1
        self.reads = {}

    def state(self) -> dict:
        return dict(self.reads)

    def get(self, celex: str):
        return self.reads.get(celex)

    def summary(self) -> str:
        done = sum(r.stage == "done" for r in self.reads.values())
        return f"{done} of 5 read"


MIXED = {
    "32026R2656": "ai_reading",
    "32026R2311": "done",
    "32026R2647": "done",
    "32026R2393": "python_read",
    "32026R2650": "failed",
}
LANDED = dict.fromkeys(MIXED, "done")


def page(monkeypatch, board: FakeBoard, **params) -> AppTest:
    monkeypatch.setattr(demo, "load_env", lambda *_: None)
    monkeypatch.setattr(stage_reads, "Board", lambda: board)
    st.cache_resource.clear()
    at = AppTest.from_file(str(PAGE), default_timeout=60)
    for name, value in params.items():
        at.query_params[name] = value
    return at.run()


def text(at: AppTest) -> str:
    """
    Every word on the screen: markdown without tags and styles, buttons and expanders.
    """
    parts = [m.value for m in at.markdown]
    parts += [b.label for b in at.button] + [e.label for e in at.expander]
    joined = re.sub(r"<style>.*?</style>", " ", "\n".join(parts), flags=re.S)
    return re.sub(r"<[^>]+>", " ", joined)


def test_start_shows_five_countries_and_only_germany_opens(monkeypatch):
    at = page(monkeypatch, FakeBoard())
    assert not at.exception
    countries = {b.label: b.disabled for b in at.button if b.key.startswith("country-")}
    assert countries == {c.name: not c.active for c in stage.COUNTRIES}
    assert [name for name, off in countries.items() if not off] == ["Germany"]
    assert text(at).count("Not yet") == 4
    assert "Trade Defence Desk" in text(at)


def test_the_germany_click_starts_the_board_once(monkeypatch):
    board = FakeBoard()
    at = page(monkeypatch, board)
    at.button(key="country-DE").click().run()
    assert board.started == 1
    assert at.query_params["country"] == ["DE"] or at.query_params["country"] == "DE"
    board.reads = {c: read(c, "waiting") for c in stage.all_acts()}
    at.run()  # F5 on Germany starts nothing
    assert board.started == 1
    shown = text(at)
    assert "Four importers. Five acts" in shown
    for company in stage.companies("DE"):
        assert company.name in shown and company.imports in shown


def test_the_arrivals_board_in_mixed_states(monkeypatch):
    at = page(monkeypatch, FakeBoard(MIXED), country="DE")
    assert not at.exception
    shown = text(at)
    assert "ARRIVALS" in shown and "2 of 5 read" in shown
    for label in [
        "AI reading",
        "Accepted",
        "Registered: duty may be collected later",
        "Python read the table",
        "Read failed: try again",
    ]:
        assert label in shown
    for celex in stage.all_acts():
        assert stage.ACTS[celex].number in shown


def test_a_company_while_reading(monkeypatch):
    at = page(monkeypatch, FakeBoard(MIXED), country="DE", company="lidl")
    assert not at.exception
    shown = text(at)
    assert "From China" in shown and "From Korea" in shown
    assert "Commission Implementing Regulation (EU) 2026/2656" in shown
    row = stage.python_table(fetched("32026R2656"))[0]
    assert row["company"] in shown and row["rate"] in shown
    assert "The AI model is reading the act." in shown and "reading now" in shown
    assert "waits for both reads" in shown
    assert "Guangdong Guanhao Hi-Tech Co., Ltd." in shown
    assert "very likely the same" in shown and "Name check (Suma)" in shown
    assert "Product covered? (Shiar)" in shown and "Row check (Shiar): 0 rejected" in shown
    assert "Lines these acts do not cover (1)" in shown


def test_accepted_with_euros(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), country="DE", company="lidl")
    shown = text(at)
    verdict = read("32026R2656", "done").verdict
    assert "Accepted" in shown and "2 of 2 rows agree" in shown
    assert "Would cost, at last year's volumes" in shown
    assert verdict.euros in shown
    assert "New read, glm-5.3, 50 s" in shown
    assert "The act's own words" in shown


def test_bmw_goes_to_a_person(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), country="DE", company="bmw")
    shown = text(at)
    assert "To a person" in shown and TWO_RATES in shown
    assert "Python could not read the table" in shown
    assert "euros" not in shown.replace("No euros are summed", "")


def test_basf_is_registered(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), country="DE", company="basf")
    shown = text(at)
    assert "Registered: duty may be collected later" in shown
    assert "Both reads agree: no duty rows. No euros summed." in shown


def test_a_failed_read_can_be_read_again(monkeypatch):
    board = FakeBoard(MIXED)
    at = page(monkeypatch, board, country="DE", company="bmw")
    shown = text(at)
    assert "This read did not come back" in shown
    assert "The AI Router gave no answer within 3.5 minutes." in shown
    again = [b for b in at.button if b.label == "Read it again"]
    assert len(again) == 1
    again[0].click().run()
    assert board.retried == ["32026R2650"]


def test_start_over_and_the_hand_over(monkeypatch):
    board = FakeBoard(LANDED)
    at = page(monkeypatch, board, country="DE", company="bmw")
    at.button(key="next").click().run()
    shown = text(at)
    assert "Suma" in shown and "the purchase lines and the name matcher" in shown
    assert "Shiar" in shown and "the row check and the product check" in shown
    at.button(key="start-over").click().run()
    assert board.resets == 1
    assert "Choose a country" in text(at)


SCREENS = [
    ({}, MIXED),
    ({"country": "DE"}, MIXED),
    ({"screen": "next"}, MIXED),
    *[
        ({"country": "DE", "company": c.key}, s)
        for c in stage.companies("DE")
        for s in (MIXED, LANDED)
    ],
]


@pytest.mark.parametrize(("params", "states"), SCREENS)
def test_no_forbidden_words(monkeypatch, params, states):
    at = page(monkeypatch, FakeBoard(states), **params)
    assert not at.exception
    shown = text(at)
    for word in ["live", "tax", "exempt", "final", "will cost", "recorded", "simulated"]:
        assert not re.search(rf"\b{word}\b", shown, re.I), word
    assert not any(dash in shown for dash in (chr(0x2014), chr(0x2013), " -" + "- "))


def test_tdd_demo_opens_the_stage_page_by_default(monkeypatch):
    from trade_defence_desk import cli

    started = {}
    monkeypatch.setattr(demo, "load_env", lambda *_: None)
    monkeypatch.setattr(cli.subprocess, "call", lambda command, cwd: started.update(c=command) or 0)
    assert cli.main(["demo"]) == 0
    assert Path(started["c"][4]) == PAGE
    assert started["c"][started["c"].index("--server.address") + 1] == "localhost"
    assert cli.main(["demo", "--page", "m2"]) == 0
    assert Path(started["c"][4]).name == "demo_app.py"
