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

from trade_defence_desk import demo, free_reads, stage, stage_reads

PAGE = Path(stage.__file__).with_name("stage_app.py")
ACTS = Path(__file__).parent / "fixtures" / "stage"
TWO_RATES = (
    "Python could not read the table: one TARIC additional code with two rates. "
    "A person reads this act."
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
        reason = "The AI model gave no answer within 3.5 minutes."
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
    monkeypatch.setattr(stage_reads, "Board", lambda *_, **__: board)
    st.cache_resource.clear()
    free_reads.shared_board.cache_clear()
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
    parts += [tab.label for tab in at.tabs]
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
    parts += [tab.label for tab in at.tabs]
    joined = re.sub(r"<style>.*?</style>", " ", "\n".join(parts), flags=re.S)
    return html.unescape(re.sub(r"<[^>]+>", " ", joined))


def flat(at: AppTest) -> str:
    return " ".join(text(at).split())  # a no-break space counts as a space


def param(at: AppTest, name: str) -> str:
    value = at.query_params[name]
    return value[0] if isinstance(value, list) else value


def test_start_asks_the_question_and_has_one_button(monkeypatch):
    at = page(monkeypatch, FakeBoard())
    assert not at.exception
    shown = flat(at)
    assert "Does a new EU duty act hit an importer, and what would it cost?" in shown
    assert "Four German importers. Five recent acts." in shown
    assert at.button(key="read-acts").label == "Read the five acts"
    assert not [b for b in at.button if b.key.startswith("country-")]
    assert "Germany" not in shown and "France" not in shown
    assert "Trade Defence Desk" in shown


def test_the_start_button_starts_the_board_once(monkeypatch):
    board = FakeBoard()
    at = page(monkeypatch, board)
    at.button(key="read-acts").click().run()
    assert board.started == 1
    assert param(at, "view") == "acts"
    board.reads = {c: read(c, "waiting") for c in stage.all_acts()}
    at.run()  # F5 on the watchlist starts nothing
    assert board.started == 1
    shown = text(at)
    assert "Four importers. Five recent acts." in shown
    for company in stage.companies("DE"):
        assert company.name in shown


def test_the_start_button_after_the_reads_goes_to_the_watchlist(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED))
    assert at.button(key="read-acts").label == "Back to the five acts"
    at.button(key="read-acts").click().run()
    assert param(at, "view") == "acts"
    assert "5 of 5 read" in text(at)


def test_the_watchlist_in_mixed_states(monkeypatch):
    at = page(monkeypatch, FakeBoard(MIXED), view="acts")
    assert not at.exception
    shown = flat(at)
    assert "Watchlist" in shown and "2 of 5 read" in shown
    for label in [
        "AI reading",
        "Accepted",
        "Registered",
        "Python read",
        "Read failed",
        "Euros once both reads agree",
        "No change: 15,8 %, already in force",
    ]:
        assert label in shown
    for celex in stage.all_acts():
        assert stage.ACTS[celex].number in shown


def test_the_watchlist_when_every_read_landed(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), view="acts")
    assert not at.exception
    shown = flat(at)
    assert "5 of 5 read" in shown and "AI model: glm-5.3" in shown
    assert "Would cost, at last year's volumes" in shown
    assert "984,000 to 1,755,450 euros" in shown
    assert "Striped: no signed declaration on L01 yet" in shown
    assert "Striped: a person checks the J01 name" in shown
    assert "0 euros more" in shown
    assert "No euros yet Registered: no rate yet" in shown
    assert "No euros yet Python could not read the table: a person reads it" in shown
    assert "0 1,000,000 2,000,000" in shown or "0 500,000 1,000,000" in shown


def test_a_watchlist_row_opens_its_company(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), view="acts")
    at.button(key="go-row-32026R2311").click().run()
    assert not at.exception
    assert param(at, "company") == "lidl" and param(at, "act") == "32026R2311"
    assert "1 of 1 row agrees." in flat(at)


def test_a_company_while_reading(monkeypatch):
    at = page(monkeypatch, FakeBoard(MIXED), company="lidl")
    assert not at.exception
    shown = text(at)
    assert "China" in shown and "Korea" in shown
    for tab in ["Read twice", "Name check", "The act's words", "Five steps"]:
        assert tab in shown
    assert "The duty table, read twice" in shown
    assert "Commission Implementing Regulation (EU) 2026/2656" in flat(at)
    row = stage.python_table(fetched("32026R2656"))[0]
    assert row["company"] in shown and row["rate"] in shown
    assert "AI reading" in shown and "Python's table is ready." in shown
    assert "reading now" in shown and "waits for both reads" in shown
    cards = flat(at)
    assert "Invoice Guangdong Guanhao Hi-Tech Co., Ltd." in cards
    assert "Act Guangdong Guanhao High-Tech Co. ✓ very likely the same" in cards
    marked = " ".join(m.value for m in at.markdown if "ncard" in m.value)
    assert "<mark>Hi-Tech</mark>" in marked and "<mark>High-Tech</mark>" in marked
    assert "<mark>Ltd.</mark>" not in marked
    assert "TARIC code in the act" in cards
    assert "lines on file" not in cards and "not covered." not in cards


def test_the_act_chips_switch_the_act(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), company="lidl")
    at.button(key="go-act-32026R2311").click().run()
    assert not at.exception
    assert param(at, "act") == "32026R2311"
    assert "Commission Implementing Regulation (EU) 2026/2311" in flat(at)


def test_a_slow_read_is_taking_longer_not_failed(monkeypatch):
    board = FakeBoard(MIXED)
    slow = dataclasses.replace(board.reads["32026R2656"], stage="ai_reading", slow=True)
    board.reads["32026R2656"] = slow
    at = page(monkeypatch, board, company="lidl")
    assert not at.exception
    shown = text(at)
    assert "Taking longer, still reading" in shown
    assert "This read is taking longer than usual." in shown
    assert "did not come back" not in shown and "Read it again" not in shown


def test_a_name_inside_another_name_is_still_found(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), company="jack_wolfskin")
    assert not at.exception
    shown = text(at)
    assert "Changde Tiandingfeng Nonwovens Co Ltd / Tiandingfeng Nonwovens Co Ltd" in shown
    assert "✓ yes" in shown and "not found" not in shown
    assert "39,8 % Hubei Unibon nonwovens Co Ltd" in flat(at) and "Ltd.." not in shown
    assert "Why a range: J01: the invoice says Hubei Unibon Non-Woven Fabric Co." in flat(at)


def test_accepted_with_euros(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), company="lidl")
    shown = flat(at)
    assert "Accepted" in shown and "2 of 2 rows agree." in shown
    assert "Would cost, at last year's volumes" in shown
    assert "984 000" not in shown
    assert "Extra a year: 984,000 to 1,755,450 euros" in shown
    assert "Last year 0 %, none in 2025" in shown
    assert "With this act 28,8 % to 70,5 %" in shown
    assert "registered imports from 10 May 2026" in shown
    assert "2 purchase lines, worth 2,490,000 euros last year." in shown
    assert "Why a range: L01 gets 28,8 % only with a signed declaration" in shown
    assert "28,8 %, agrees ✓ yes" in shown
    assert "New read, glm-5.3, 50 s" in shown
    assert "The act's words" in shown


def test_no_change_from_last_year(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), company="lidl", act="32026R2311")
    shown = flat(at)
    assert "1 of 1 row agrees." in shown and "15,8 %, agrees ✓ yes" in shown
    assert "No change from last year: 0 euros more a year" in shown
    assert "Last year 15,8 %, already in force" in shown and "66,360 euros" in shown


def test_bmw_goes_to_a_person(monkeypatch):
    assert fetched("32026R2650").refusal  # the real tyres act: the parser refuses its table
    at = page(monkeypatch, FakeBoard(LANDED), company="bmw")
    shown = flat(at)
    assert "! To a person " + TWO_RATES in shown
    assert "Compare the two reads skipped: Python had no table" in shown
    assert "Why a person Python could not read the duty table." in shown
    assert "Shandong Linglong Tyre Co., Ltd. waits for a person" in shown
    assert "one rate for the whole country" not in shown
    assert "euros" not in shown.lower().replace("no euros yet", "")
    assert "The parser" not in shown and "Anything it cannot prove" not in shown
    assert shown.count("a person reads this act") + shown.count("A person reads this act") == 1
    assert "This act sets two duties on the same producers" in shown
    assert "<mark>88DW</mark>" in " ".join(m.value for m in at.markdown if "tdd-quote" in m.value)


def test_the_acts_words_fit_one_screen(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), company="jack_wolfskin")
    shown = flat(at)
    assert "Where these rates stand: Article 1(2), the Annex, part 2." in shown
    assert "the full act on EUR-Lex" in shown
    assert not any('<div class="tdd-quote">' in m.value for m in at.markdown)


@pytest.mark.parametrize(
    ("company", "celex"),
    [
        ("lidl", "32026R2656"),
        ("basf", "32026R2647"),
        ("jack_wolfskin", "32026R2393"),
        ("bmw", "32026R2650"),
    ],
)
def test_the_acts_words_open_the_act(monkeypatch, company, celex):
    at = page(monkeypatch, FakeBoard(LANDED), company=company)
    buttons = [m.value for m in at.markdown if 'class="act-btn"' in m.value]
    assert len(buttons) == 1
    assert f"CELEX:{celex}" in buttons[0] and 'target="_blank"' in buttons[0]
    assert "Open act" in buttons[0]


def test_bmw_shows_the_two_rates(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), company="bmw")
    shown = " ".join(flat(at).split())
    assert "a countervailing duty and an anti-dumping duty" in shown
    assert "pick one" not in shown
    assert "Article 1(2) Definitive countervailing duty (%)" in shown
    assert "Shandong Linglong Tyre Co., Ltd. 24,01 88DW" in shown
    assert "Article 2 Definitive anti-dumping duty (%)" in shown
    assert "Shandong Linglong Tyre Co., Ltd. 6,87 88DW" in shown
    assert "Jiangsu Hankook Tire Co., Ltd. ... 0,00 88CO" in shown
    quotes = " ".join(m.value for m in at.markdown if "tdd-quote" in m.value)
    assert "<mark>24,01</mark>" in quotes and "<mark>6,87</mark>" in quotes
    assert "<table" not in quotes


def test_two_rates_are_found_only_where_the_act_has_them():
    rates = stage.two_rates(fetched("32026R2650").act)
    first = next(t for t in rates if t.code == "88DW")
    assert [(r.rate, r.place, r.duty) for r in first.rates] == [
        ("24,01", "Article 1(2)", "countervailing duty"),
        ("6,87", "Article 2", "anti-dumping duty"),
    ]
    for celex in ["32026R2656", "32026R2311", "32026R2647", "32026R2393"]:
        assert stage.two_rates(fetched(celex).act) == []


def test_goods_drop_the_sizes(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), company="jack_wolfskin")
    shown = flat(at)
    assert (
        "J01 Needle-punched polyester filament sheet, stiffener for backpack back panels" in shown
    )
    assert "120 g/m2" not in shown


def test_basf_is_registered(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), company="basf")
    shown = text(at)
    assert "Registered Duty may be collected later." in " ".join(shown.split())
    assert "Both reads agree: no duty rows." in shown
    assert " ".join(shown.split()).count("sets no duty rate yet") == 1
    assert "No euros yet" in shown and "No euros summed" not in shown
    assert "This act registers imports. It sets no duty rate yet." in shown
    assert "Producer in the act" not in shown
    assert "The act's words" in shown and "Article 1 of the act, as published." in shown
    marked = " ".join(m.value for m in at.markdown if "tdd-quote" in m.value)
    assert (
        "<mark>registration</mark>" in marked.lower()
        or "<mark>subject to registration</mark>" in marked.lower()
    )
    assert "Qingyun Furan Materials Co. no duty rate yet" in " ".join(shown.split())
    assert "one rate for the whole country" not in shown


def test_a_failed_read_can_be_read_again(monkeypatch):
    board = FakeBoard(MIXED)
    at = page(monkeypatch, board, company="bmw")
    shown = text(at)
    assert "This read did not come back" in shown
    assert "The AI model gave no answer within 3.5 minutes." in shown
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
    shown = text(page(monkeypatch, board, company="bmw"))
    assert why in shown and "Fetch it again" in shown


def test_a_company_before_the_reads_start(monkeypatch):
    board = FakeBoard()
    at = page(monkeypatch, board, company="lidl")
    shown = text(at)
    assert "Not started" in shown and "The AI model is reading the act" not in shown
    assert "reading now" not in shown
    at.button(key="start-reads").click().run()
    assert board.started == 1


@pytest.mark.parametrize("params", [{}, {"view": "acts"}, {"company": "bmw"}])
def test_start_over_is_on_every_screen(monkeypatch, params):
    board = FakeBoard(LANDED)
    at = page(monkeypatch, board, **params)
    assert at.toggle(key="dark-toggle") is not None
    at.button(key="start-over").click().run()
    assert board.resets == 1
    assert "Read the five acts" in text(at)


@pytest.mark.parametrize("params", [{"view": "acts"}, {"company": "lidl"}])
def test_the_public_page_has_start_over(monkeypatch, params):
    monkeypatch.setenv("TDD_PUBLIC", "1")
    board = FakeBoard(LANDED)
    at = page(monkeypatch, board, **params)
    assert not at.exception and "Lidl" in text(at)
    at.button(key="start-over").click().run()
    assert board.resets == 1


def test_the_public_page_warns_that_start_over_is_for_everyone(monkeypatch):
    assert "for every visitor" not in flat(page(monkeypatch, FakeBoard(LANDED)))
    monkeypatch.setenv("TDD_PUBLIC", "1")
    assert "Clears every read for every visitor" in flat(page(monkeypatch, FakeBoard(LANDED)))


@pytest.mark.parametrize("params", [{}, {"view": "acts"}, {"company": "bmw"}])
def test_every_screen_says_the_purchases_are_invented(monkeypatch, params):
    at = page(monkeypatch, FakeBoard(LANDED), **params)
    assert "Their purchases and every euro amount are invented." in flat(at)


def test_a_saved_read_says_so_with_its_date(monkeypatch):
    board = FakeBoard(LANDED)
    old = board.reads["32026R2656"]
    board.reads["32026R2656"] = dataclasses.replace(old, saved="27 Dec 2026")
    lidl = flat(page(monkeypatch, board, company="lidl", act="32026R2656"))
    assert "Saved read of 27 Dec 2026, glm-5.3" in lidl and "New read" not in lidl
    assert "saved, 27 Dec 2026" in lidl  # the AI step
    acts = flat(page(monkeypatch, board, view="acts"))
    assert "Accepted saved" in acts and acts.count("saved") == 2  # the row and the note
    assert "Reads marked saved are from 27 Dec 2026" in acts
    other = flat(page(monkeypatch, board, company="jack_wolfskin"))
    assert "New read, glm-5.3" in other


def test_the_old_addresses_still_open(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), screen="next")
    assert not at.exception and "Does a new EU duty act hit an importer" in text(at)
    at = page(monkeypatch, FakeBoard(LANDED), country="DE")
    assert not at.exception and "Watchlist" in text(at)
    at = page(monkeypatch, FakeBoard(LANDED), country="DE", company="basf", act="nonsense")
    assert not at.exception and "Registered Duty may be collected later" in flat(at)


def test_every_act_links_to_eur_lex(monkeypatch):
    for params in ({"view": "acts"}, {"company": "lidl"}):
        page_html = " ".join(
            m.value for m in page(monkeypatch, FakeBoard(LANDED), **params).markdown
        )
        # on a company page only the act shown links out: its chips switch the act
        celexes = stage.all_acts() if "company" not in params else stage.company("lidl").acts[:1]
        for celex in celexes:
            assert (
                f'href="https://eur-lex.europa.eu/legal-content/EN/TXT/?uri=CELEX:{celex}"'
                in page_html
            )
        assert 'target="_blank" rel="noopener"' in page_html


def test_dark_mode_stays_on(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), company="lidl")
    assert "--paper: #F6F4EE" in at.markdown[0].value
    at.toggle(key="dark-toggle").set_value(True).run()
    assert not at.exception
    assert at.query_params["theme"] in ("dark", ["dark"])
    at.button(key="go-strip-32026R2650").click().run()
    assert not at.exception
    assert at.query_params["theme"] in ("dark", ["dark"])
    assert "--paper: #0D1220" in at.markdown[0].value
    assert "BMW Car tyres" in flat(at)
    at.toggle(key="dark-toggle").set_value(False).run()
    assert "theme" not in at.query_params
    assert "--paper: #F6F4EE" in at.markdown[0].value


def test_a_refresh_in_dark_mode_stays_dark(monkeypatch):
    at = page(monkeypatch, FakeBoard(LANDED), company="basf", theme="dark")
    assert not at.exception
    assert "--paper: #0D1220" in at.markdown[0].value
    assert at.toggle(key="dark-toggle").value is True


SCREENS = [
    ({}, MIXED),
    ({"view": "acts"}, MIXED),
    ({"view": "acts"}, LANDED),
    ({"screen": "next"}, MIXED),
    ({"company": "lidl", "act": "32026R2311"}, LANDED),
    *[({"company": c.key}, s) for c in stage.companies("DE") for s in (MIXED, LANDED)],
]


@pytest.mark.parametrize(("params", "states"), SCREENS)
def test_no_forbidden_words(monkeypatch, params, states):
    at = page(monkeypatch, FakeBoard(states), **params)
    assert not at.exception
    shown = ours(at)
    for name in ["Amin", "Suma", "Shiar"]:
        assert name not in text(at), name
    for word in [
        "live",
        "tax",
        "exempt",
        "final",
        "will cost",
        "recorded",
        "simulated",
        "new duty",
    ]:
        assert not re.search(rf"\b{word}\b", shown, re.I), word
    assert not any(dash in text(at) for dash in (chr(0x2014), chr(0x2013), " -" + "- "))


def test_tdd_demo_opens_the_older_pages_on_request(monkeypatch):
    from trade_defence_desk import cli

    started = {}
    monkeypatch.setattr(demo, "load_env", lambda *_: None)
    monkeypatch.setattr(cli.subprocess, "call", lambda command, cwd: started.update(c=command) or 0)
    assert cli.main(["demo"]) == 0
    assert Path(started["c"][4]).name == "desk_app.py"
    assert cli.main(["demo", "--page", "stage"]) == 0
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
