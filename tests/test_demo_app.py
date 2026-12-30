"""
The demo page, clicked through with Streamlit's AppTest. The AI Router is never asked: the
live read is replaced by the recorded answer, a different answer, or a failure.
"""

import threading
import time
from pathlib import Path

import pytest
import streamlit as st
from streamlit.testing.v1 import AppTest

from trade_defence_desk import demo

PAGE = Path(demo.__file__).with_name("demo_app.py")
LIVE = "Read it live with the AI Router"


@pytest.fixture
def recorded() -> demo.Reading:
    found = demo.recorded(demo.load(demo.DEFAULT_ACT))
    assert found is not None
    return found


@pytest.fixture
def page(monkeypatch) -> AppTest:
    """
    The page with no .env and no router: nothing leaves this laptop.
    """
    monkeypatch.setattr(demo, "load_env", lambda *_: None)
    monkeypatch.setattr(demo, "router_up", lambda *_: True)  # read_live is always faked
    st.cache_data.clear()
    st.cache_resource.clear()  # the live reads are shared by every session: start clean
    at = AppTest.from_file(str(PAGE), default_timeout=60)
    return at.run()


def texts(at: AppTest) -> list[str]:
    """
    Every text on the page: messages, metrics and each cell of every table.
    """
    parts = [*at.markdown, *at.caption, *at.info, *at.warning, *at.error, *at.success]
    out = [str(p.value) for p in parts]
    out += [f"{m.label} {m.value}" for m in at.metric]
    for table in [*at.table, *at.dataframe]:
        frame = table.value
        out += [str(c) for c in frame.columns]
        out += [str(v) for v in frame.to_numpy().ravel()]
    return out


def button(at: AppTest, label: str):
    return next(b for b in at.button if b.label == label)


def wait_for_live(at: AppTest) -> AppTest:
    """
    Run the page again until no live read is running. A fast fake may be done already.
    """
    deadline = time.time() + 30
    at = at.run()
    while at.get("progress") and time.time() < deadline:
        time.sleep(0.05)
        at = at.run()
    return at


# ------------------------------------------------------------------ the first view


def test_the_page_opens_with_the_recorded_answer(page):
    assert not page.exception
    assert [t.label for t in page.tabs] == [
        ":material/description: 1. Read the act",
        ":material/bug_report: 2. Plant a slip",
        ":material/upload_file: 3. The importer",
        ":material/euro: 4. What is at stake",
    ]
    metrics = {m.label: m.value for m in page.metric}
    assert metrics["Duty rows, parser and model agree"] == "8 of 8"
    assert metrics["Quotes found word for word"] == "11 of 11"
    assert metrics["The table"] == "Accepted"
    assert any("Recorded answer" in t for t in texts(page))
    assert any("AI Router reachable" in t for t in texts(page))
    assert button(page, LIVE).disabled is False


def test_away_from_the_laptop_the_live_read_is_off(monkeypatch):
    monkeypatch.setattr(demo, "load_env", lambda *_: None)
    monkeypatch.setattr(demo, "router_up", lambda *_: False)
    st.cache_data.clear()
    st.cache_resource.clear()
    at = AppTest.from_file(str(PAGE), default_timeout=60).run()
    assert not at.exception
    assert any("AI Router offline" in t for t in texts(at))
    assert button(at, LIVE).disabled is True
    assert any(t.startswith("The AI Router is private") for t in texts(at))
    assert {m.label: m.value for m in at.metric}["The table"] == "Accepted"


def test_the_public_page_never_reads_with_the_ai_router(monkeypatch):
    monkeypatch.setenv("TDD_PUBLIC", "1")
    monkeypatch.setattr(demo, "load_env", lambda *_: None)
    monkeypatch.setattr(demo, "router_up", lambda *_: True)  # an old secret is still there
    monkeypatch.setattr(demo, "read_live", lambda *_: pytest.fail("asked the AI Router"))
    st.cache_data.clear()
    st.cache_resource.clear()
    at = AppTest.from_file(str(PAGE), default_timeout=60).run()
    assert button(at, LIVE).disabled is True
    assert any(t.startswith("The AI Router is private") for t in texts(at))


def test_the_page_never_shows_a_dash(page):
    for text in texts(page):
        assert "\u2014" not in text and "\u2013" not in text, text[:80]


def test_the_page_never_shows_the_router_address(monkeypatch):
    monkeypatch.setenv("ROUTER_URL", "http://secret-router.test:20128/v1")
    monkeypatch.setenv("ROUTER_TOKEN", "secret-token")
    monkeypatch.setattr(demo, "load_env", lambda *_: None)
    monkeypatch.setattr(demo, "router_up", lambda *_: True)
    st.cache_data.clear()
    st.cache_resource.clear()
    at = AppTest.from_file(str(PAGE), default_timeout=60).run()
    assert any("AI Router reachable" in t for t in texts(at))
    for text in texts(at):
        assert "secret-router" not in text and "secret-token" not in text


def test_the_page_says_what_ran_in_each_step(page):
    shown = " ".join(texts(page))
    for step in ("Reading and checks", "Purchase lines", "Name matcher", "Row check"):
        assert f"**{step}:**" in shown
    assert "**Product check:**" in shown


# ------------------------------------------------------------------ the live read


def test_a_live_read_that_agrees(page, monkeypatch, recorded):
    monkeypatch.setattr(demo, "read_live", lambda act: demo.Reading(recorded.answer, True, 12.0))
    at = button(page, LIVE).click().run()
    at = wait_for_live(at)
    assert not at.exception
    assert any("Live answer" in t and "in 12 s" in t for t in texts(at))
    assert any("agrees with the recorded one" in t for t in texts(at))
    assert button(at, LIVE).disabled is False


def test_while_the_model_reads_the_recorded_answer_stays(page, monkeypatch, recorded):
    go, calls = threading.Event(), []

    def slow(act):
        calls.append(act.celex)
        go.wait(timeout=30)
        return demo.Reading(recorded.answer, True, 95.0)

    monkeypatch.setattr(demo, "read_live", slow)
    at = button(page, LIVE).click().run()
    assert button(at, LIVE).disabled is True
    [bar] = at.get("progress")
    assert "The model is reading Regulation (EU) 2026/2393 now" in bar.proto.text
    assert {m.label: m.value for m in at.metric}["The table"] == "Accepted"

    refreshed = AppTest.from_file(str(PAGE), default_timeout=60).run()  # F5 mid-read
    assert refreshed.get("progress"), "a refresh shows the running read"
    assert button(refreshed, LIVE).disabled is True

    go.set()
    at = wait_for_live(at)
    assert calls == ["32026R2393"]
    assert not at.get("progress")
    assert any("Live answer" in t and "in 95 s" in t for t in texts(at))
    refreshed = refreshed.run()
    assert any("Live answer" in t for t in texts(refreshed)), "a refresh keeps the live answer"


def test_a_live_read_that_differs(page, monkeypatch, recorded):
    other = demo.plant(recorded.answer, "88CB", "38,9")
    monkeypatch.setattr(demo, "read_live", lambda act: demo.Reading(other, True, 9.0))
    at = wait_for_live(button(page, LIVE).click().run())
    assert any("differs from the recorded one: duty rows: 1 differ" in t for t in texts(at))
    metrics = {m.label: m.value for m in at.metric}
    assert metrics["Duty rows, parser and model agree"] == "7 of 8"
    assert metrics["The table"] == "To a person"


@pytest.mark.parametrize(
    "why",
    [
        "the AI Router answered by gpt-oss-120b, not glm-5.3; ask again later, "
        "so the answer does not count",
        "no AI Router address or token on this laptop",
    ],
)
def test_a_live_read_that_fails_keeps_the_recorded_answer(page, monkeypatch, why):
    def fail(act):
        raise demo.LiveFailed(why)

    monkeypatch.setattr(demo, "read_live", fail)
    at = wait_for_live(button(page, LIVE).click().run())
    assert not at.exception
    assert any(t.startswith("The live read did not work: " + why) for t in texts(at))
    assert any("Recorded answer" in t for t in texts(at))
    assert {m.label: m.value for m in at.metric}["The table"] == "Accepted"


def test_a_live_read_that_crashes_never_breaks_the_page(page, monkeypatch):
    def crash(act):
        raise RuntimeError("boom")

    monkeypatch.setattr(demo, "read_live", crash)
    at = wait_for_live(button(page, LIVE).click().run())
    assert not at.exception
    assert any("the live read stopped (RuntimeError)" in t for t in texts(at))


# ------------------------------------------------------------------ the planted slip


def test_planting_the_slip_is_caught_and_undone(page):
    assert page.text_input[0].value == "38,9"
    at = button(page, "Plant the slip").click().run()
    assert not at.exception
    [caught] = [e.value for e in at.error]
    assert caught.startswith("**Caught.**") and "39,8" in caught and "38,9" in caught
    at = button(at, "Undo the slip").click().run()
    assert not at.error


def test_the_right_rate_is_nothing_to_catch(page):
    page.text_input[0].set_value("39,8")
    at = button(page, "Plant the slip").click().run()
    assert not at.error
    assert any("nothing to catch" in t for t in texts(at))


def test_an_empty_slip_is_ignored(page):
    page.text_input[0].set_value("  ")
    at = button(page, "Plant the slip").click().run()
    assert not at.exception and not at.error


# ------------------------------------------------------------------ the importer and the sums


def test_the_importer_and_the_sums(page):
    metrics = {m.label: m.value for m in page.metric}
    assert int(metrics["Purchase lines read"]) > 0
    assert metrics["Rows rejected"] == "0"
    shown = " ".join(texts(page))
    assert "Would cost, at last year's volumes" in shown
    assert "will cost" not in shown.lower()
    assert len(page.table) == 3  # the lines, the sums and the decisions


def test_a_registration_act_sums_nothing(page):
    page.sidebar.selectbox[0].set_value("32025R2409")
    at = page.run()
    assert not at.exception
    assert any("No duty table in this act" in t for t in texts(at))
    registered = "Imports are registered: duty may be collected later"
    assert any(t.startswith(registered) for t in texts(at))
    assert any("no coded duty rows" in t for t in texts(at))
    assert not at.table or all("Would cost" not in t.value.columns for t in at.table)


def test_a_provisional_act_points_to_the_definitive_one(page):
    page.sidebar.selectbox[0].set_value("32026R1063")
    at = page.run()
    assert not at.exception
    follows = "Regulation (EU) 2026/2393 follows it with a definitive duty"
    assert any(follows in t for t in texts(at))
    assert "Would cost, at last year's volumes" not in " ".join(texts(at))


@pytest.mark.parametrize("celex", ["32026R2393", "32026R1063", "32026R2311", "32025R2409"])
def test_no_act_shows_a_dash_anywhere(page, celex):
    dashes = (chr(0x2014), chr(0x2013))
    page.sidebar.selectbox[0].set_value(celex)
    at = page.run()
    for text in texts(at):
        assert not any(d in text for d in dashes), text[:80]


@pytest.mark.parametrize("celex", ["32026R1063", "32026R2311"])
def test_every_sample_act_opens(page, celex):
    page.sidebar.selectbox[0].set_value(celex)
    at = page.run()
    assert not at.exception
    assert {m.label: m.value for m in at.metric}["The table"] in ("Accepted", "To a person")


# ------------------------------------------------------------------ tdd demo


def test_tdd_demo_starts_the_page_on_this_laptop_only(monkeypatch):
    from trade_defence_desk import cli

    started = {}

    def call(command, cwd):
        started.update(command=command, cwd=cwd)
        return 0

    monkeypatch.setattr(demo, "load_env", lambda *_: None)
    monkeypatch.setattr(cli.subprocess, "call", call)
    assert cli.main(["demo", "--page", "m2", "--port", "8600"]) == 0
    command = started["command"]
    assert command[1:4] == ["-m", "streamlit", "run"]
    assert Path(command[4]) == PAGE
    assert command[command.index("--server.address") + 1] == "localhost"
    assert command[command.index("--server.port") + 1] == "8600"
    assert started["cwd"] == demo.REPO
