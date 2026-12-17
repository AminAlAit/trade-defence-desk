"""
The stage page, clicked through with Streamlit's AppTest and a fake board: no fetch, no router.
"""

import dataclasses
import gzip
import html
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
    raw = gzip.decompress((ACTS / f"{celex}.xhtml.gz").read_bytes())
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
    if now == "failed":
        reason = "The AI Router gave no answer within 3.5 minutes."
        return stage_reads.Read(celex, key, now, started, 1, f, None, reason, started + 50)
    if now != "done":
        return stage_reads.Read(celex, key, now, started, 1, f)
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
    return html.unescape(re.sub(r"<[^>]+>", " ", joined))


def ours(at: AppTest) -> str:
    """
    The screen without the act's own words: those are quoted as published.
    """
    parts = [
        re.sub(r'<div class="tdd-quote">.*?</div>', " ", m.value, flags=re.S) for m in at.markdown
    ]
    parts += [b.label for b in at.button] + [e.label for e in at.expander]
    joined = re.sub(r"<style>.*?</style>", " ", "\n".join(parts), flags=re.S)
    return html.unescape(re.sub(r"<[^>]+>", " ", joined))


def test_start_shows_five_countries_and_only_germany_opens(monkeypatch):
    at = page(monkeypatch, FakeBoard())
    assert not at.exception
    countries = {b.label: b.disabled for b in at.button if b.key.startswith("country-")}
    assert countries == {c.name: not c.active for c in stage.COUNTRIES}
    assert [name for name, off in countries.items() if not off] == ["Germany"]
    assert "Not yet" not in text(at)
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
    assert "Four importers. Five recent acts." in shown
    for company in stage.companies("DE"):
        assert company.name in shown and company.imports in shown


def test_the_arrivals_board_in_mixed_states(monkeypatch):
    at = page(monkeypatch, FakeBoard(MIXED), country="DE")
    assert not at.exception
    shown = text(at)
    assert "WATCHLIST" in shown and "2 of 5 read" in shown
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
    assert "China" in shown and "Korea" in shown
    assert "How the desk read this act" in shown and "The duty table, read twice" in shown
    assert "What it would cost" in shown and "Lidl's purchase lines" in shown
    assert "Commission Implementing Regulation (EU) 2026/2656" in flat(at)
    row = stage.python_table(fetched("32026R2656"))[0]
    assert row["company"] in shown and row["rate"] in shown
    assert "The AI model is reading the act." in shown and "reading now" in shown
    assert "waits for both reads" in shown
    assert "Guangdong Guanhao Hi-Tech Co., Ltd." in shown
    assert "very likely the same" in shown and "Name check" in shown
    assert "Product covered?" in shown
    assert "4 lines on file. 3 may be covered by these acts and are listed here" in flat(at)
    assert "Lines these acts do not cover (1)" in shown


def test_a_slow_read_is_taking_longer_not_failed(monkeypatch):
    board = FakeBoard(MIXED)
    slow = dataclasses.replace(board.reads["32026R2656"], stage="ai_reading", slow=True)
    board.reads["32026R2656"] = slow
    at = page(monkeypatch, board, country="DE", company="lidl")
    assert not at.exception
    shown = text(at)
    assert "Taking longer, still reading" in shown
    assert "This read is taking longer than usual." in shown
    assert "did not come back" not in shown and "Read it again" not in shown


def test_a_name_inside_another_name_is_still_found(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), country="DE", company="jack_wolfskin")
    assert not at.exception
    shown = text(at)
    assert "Changde Tiandingfeng Nonwovens Co Ltd / Tiandingfeng Nonwovens Co Ltd" in shown
    assert "✓ yes" in shown and "not found" not in shown
    assert "In short: 39,8 %: Hubei Unibon nonwovens Co Ltd." in flat(at) and "Ltd.." not in shown
    assert "Striped part: J01: the invoice names Hubei Unibon Non-Woven Fabric Co." in flat(at)


def flat(at: AppTest) -> str:
    return " ".join(text(at).split())  # a no-break space counts as a space


def test_accepted_with_euros(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), country="DE", company="lidl")
    shown = flat(at)
    assert "Accepted" in shown and "2 of 2 rows agree" in shown and "1 of 1 row agrees" in shown
    assert "Would cost, at last year's volumes" in shown
    assert "984,000 to 1,755,450 euros" in shown and "66,360 euros" in shown
    assert "984 000" not in shown
    assert "Extra a year, compared with last year: 984,000 to 1,755,450 euros" in shown
    assert "No change from last year: 0 euros more a year" in shown
    assert "at least 984,000 euros up to 1,755,450 euros" in shown
    assert "Last year 0 %: none in 2025" in shown and "15,8 %: already in force" in shown
    assert "With this act 28,8 % to 70,5 %" in shown
    assert "registered imports from 10 May 2026" in shown
    assert "On 2 purchase lines worth 2,490,000 euros last year." in shown
    assert "Striped part: L01: 28,8 % needs a signed declaration on the invoice" in shown
    assert "28,8 %, agrees ✓ yes" in shown and "15,8 %, agrees ✓ yes" in shown
    assert "New read, glm-5.3, 50 s" in shown
    assert "The act's own words" in shown


def test_bmw_goes_to_a_person(monkeypatch):
    assert fetched("32026R2650").refusal  # the real tyres act: the parser refuses its table
    at = page(monkeypatch, FakeBoard(LANDED), country="DE", company="bmw")
    shown = flat(at)
    assert "! To a person " + TWO_RATES in shown
    assert "Compare the two reads skipped: Python had no table" in shown
    assert "Python could not read the table" in shown
    assert "Shandong Linglong Tyre Co., Ltd. a person reads the act" in shown
    assert "one rate for the whole country" not in shown
    assert "euros" not in shown.replace("No euros are summed", "").replace("No euros summed", "")


def test_basf_is_registered(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), country="DE", company="basf")
    shown = text(at)
    assert "Registered: duty may be collected later" in shown
    assert "Both reads agree: no duty rows. No euros summed." in shown
    assert "This act registers imports. It sets no duty rate yet." in shown
    assert "Producer in the act" not in shown
    assert "The act's own words" in shown and "Article 1 of the act, as published." in shown
    marked = " ".join(m.value for m in at.markdown if "tdd-quote" in m.value)
    assert (
        "<mark>registration</mark>" in marked.lower()
        or "<mark>subject to registration</mark>" in marked.lower()
    )
    assert "Qingyun Furan Materials Co. no duty rate yet" in " ".join(shown.split())
    assert "one rate for the whole country" not in shown


def test_a_failed_read_can_be_read_again(monkeypatch):
    board = FakeBoard(MIXED)
    at = page(monkeypatch, board, country="DE", company="bmw")
    shown = text(at)
    assert "This read did not come back" in shown
    assert "The AI Router gave no answer within 3.5 minutes." in shown
    again = [b for b in at.button if b.label == "Read it again"]
    assert len(again) == 1
    assert "no answer yet" in shown and "waits for both reads" not in shown
    again[0].click().run()
    assert board.retried == ["32026R2650"]


def test_a_failed_fetch_says_why(monkeypatch):
    board = FakeBoard()
    why = "The act could not be fetched (ConnectError)."
    board.reads = {
        "32026R2650": stage_reads.Read("32026R2650", "bmw", "failed", 0, 1, None, None, why, 1)
    }
    shown = text(page(monkeypatch, board, country="DE", company="bmw"))
    assert why in shown and "Fetch it again" in shown


def test_a_company_before_the_reads_start(monkeypatch):
    board = FakeBoard()
    at = page(monkeypatch, board, country="DE", company="lidl")
    shown = text(at)
    assert "Not started" in shown and "The AI model is reading the act" not in shown
    assert "reading now" not in shown
    at.button(key="start-reads").click().run()
    assert board.started == 1


@pytest.mark.parametrize("params", [{}, {"country": "DE"}, {"country": "DE", "company": "bmw"}])
def test_start_over_is_on_every_screen(monkeypatch, params):
    board = FakeBoard(LANDED)
    at = page(monkeypatch, board, **params)
    assert at.toggle(key="dark-toggle") is not None
    at.button(key="start-over").click().run()
    assert board.resets == 1
    assert "Choose a country" in text(at)


def test_the_public_page_has_no_start_over(monkeypatch):
    monkeypatch.setenv("TDD_PUBLIC", "1")
    at = page(monkeypatch, FakeBoard(LANDED), country="DE")
    assert not at.exception and "Lidl" in text(at)
    assert not [b for b in at.button if b.key == "start-over"]


def test_the_old_hand_over_address_opens_the_start(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), screen="next")
    assert not at.exception and "Choose a country" in text(at)


def test_every_act_links_to_eur_lex(monkeypatch):
    for params in ({"country": "DE"}, {"country": "DE", "company": "lidl"}):
        page_html = " ".join(
            m.value for m in page(monkeypatch, FakeBoard(LANDED), **params).markdown
        )
        celexes = stage.all_acts() if "company" not in params else stage.company("lidl").acts
        for celex in celexes:
            assert (
                f'href="https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{celex}"'
                in page_html
            )


def test_dark_mode_stays_on(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), country="DE", company="lidl")
    assert "--paper: #F6F4EE" in at.markdown[0].value
    at.toggle(key="dark-toggle").set_value(True).run()
    assert not at.exception
    assert at.query_params["theme"] in ("dark", ["dark"])
    at.button(key="bar-bmw").click().run()
    assert not at.exception
    assert at.query_params["theme"] in ("dark", ["dark"])
    assert "--paper: #0D1220" in at.markdown[0].value
    assert "BMW · car tyres" in flat(at)
    at.toggle(key="dark-toggle").set_value(False).run()
    assert "theme" not in at.query_params
    assert "--paper: #F6F4EE" in at.markdown[0].value


def test_a_refresh_in_dark_mode_stays_dark(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), country="DE", company="basf", theme="dark")
    assert not at.exception
    assert "--paper: #0D1220" in at.markdown[0].value
    assert at.toggle(key="dark-toggle").value is True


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
    shown = ours(at)
    for name in ["Amin", "Suma", "Shiar"]:
        assert name not in text(at), name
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


def test_the_key_words_of_an_act_are_marked_and_kept_safe():
    marks = stage.mark_key
    assert marks("shall be registered") == "<mark>shall be registered</mark>"
    assert marks("unregistered imports") == "unregistered imports"
    assert (
        marks("CN code 4811 90 00 and 15,8 %")
        == "CN code <mark>4811 90 00</mark> and <mark>15,8 %</mark>"
    )
    assert marks("in 2024 12 producers") == "in 2024 12 producers"
    assert marks("O'Brien & <Co>") == "O&#x27;Brien &amp; &lt;Co&gt;"
