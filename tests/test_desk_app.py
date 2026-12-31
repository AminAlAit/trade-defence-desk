"""
The desk page in Streamlit: it shows without a key, and a visitor can only ask for the examples.
"""

import re
import runpy
from pathlib import Path

import streamlit as st
from streamlit.testing.v1 import AppTest
from test_desk_runs import finished

from trade_defence_desk import desk_data, desk_feed, desk_runs, free_reads, stage_reads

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
    The page repeats its question every second, and a window that opens again shows the last read.
    Only "Read it again" starts a new one.
    """
    asked = []

    def read(celex, asked):
        return stage_reads.Read(celex, "bmw", "fetched", 0.0, len(asked))

    monkeypatch.setattr(stage_reads.Board, "ask", lambda _, celex: asked.append(celex))
    monkeypatch.setattr(stage_reads.Board, "get", lambda _, c: read(c, asked) if asked else None)
    monkeypatch.setattr(desk_data, "ONLINE", "http://localhost:1/none")
    at = AppTest.from_file(str(PAGE), default_timeout=60).run()
    page = runpy.run_path(str(PAGE))
    state = {}
    monkeypatch.setattr(st, "session_state", state)
    questions = [("2650", "a"), ("2650", "a"), ("2650", "b"), ("9999", "d"), (None, "e")]
    for number, token in questions:
        state["desk"] = {"read": {"id": number, "token": token}}
        page["_ask"]()
    assert not at.exception
    assert asked == ["32026R2650"]
    for _ in range(2):
        state["desk"] = {"read": {"id": "2650", "token": "c", "new": True}}
        page["_ask"]()
    assert asked == ["32026R2650", "32026R2650"]
    assert state["asked"] == {"number": "2650", "token": "c", "run": "2", "full": False}
    asked.clear()  # somebody started the older page over, and the read is gone
    state["desk"] = {"read": {"id": "2650", "token": "c"}}
    page["_ask"]()
    page["_ask"]()
    assert asked == ["32026R2650"]


def test_each_visitor_sees_the_read_they_asked_for(monkeypatch):
    """
    Another visitor starts a new read of the same act. The first one keeps their own result, and
    can still open the newer one from the list.
    """
    monkeypatch.setattr(desk_data, "ONLINE", "http://localhost:1/none")
    page = runpy.run_path(str(PAGE))
    board, runs = stage_reads.Board(fetch=lambda _: b""), desk_runs.Runs()
    board._work = lambda _: None  # no thread does any work here
    monkeypatch.setitem(page["_ask"].__globals__, "_board", lambda: board)
    monkeypatch.setitem(page["_ask"].__globals__, "_runs", lambda: runs)

    def visit(state, **question):
        monkeypatch.setattr(st, "session_state", state)
        if question:
            state["desk"] = {"read": question}
            page["_ask"]()
        return page["_read"]()

    def ends():
        f = finished("2311")
        board._set(
            board.get(f.celex),
            stage="done",
            fetched=f.fetched,
            verdict=f.verdict,
            answer=f.answer,
            finished=1.0,
        )

    first, second = {}, {}
    assert visit(first, id="2311", token="a")["run"]["done"] < 5
    ends()  # and the second visitor is faster than the first one's next question
    assert visit(second, id="2311", token="b")["run"]["done"] < 5
    seen = visit(first, id="2311", token="a")
    assert seen["run"]["done"] == 5 and seen["run"]["id"] == "1" and seen["token"] == "a"
    ends()
    assert visit(second)["run"]["id"] == "2"
    assert [r["id"] for r in visit(first)["past"]] == ["2", "1"]
    assert visit(first, id="2311", token="c", run="2")["run"]["id"] == "2"
    assert visit(first, id="2311", token="d", run="saved")["run"]["id"] == "saved"
    # the window opens again with the visitor's own last read, not with a newer one of others
    assert visit(first, id="2311", token="e")["run"]["id"] == "1"
    # an address with a read the server no longer has gives the newest one
    assert visit(first, id="2311", token="f", run="77")["run"]["id"] == "2"
    assert visit(first, id="2656", token="g", run="77")["run"]["id"] == "saved"


def test_a_read_that_ends_behind_a_closed_window_is_in_the_list(monkeypatch):
    monkeypatch.setattr(desk_data, "ONLINE", "http://localhost:1/none")
    page = runpy.run_path(str(PAGE))
    board, runs = stage_reads.Board(fetch=lambda _: b""), desk_runs.Runs()
    board._work = lambda _: None
    monkeypatch.setitem(page["_ask"].__globals__, "_board", lambda: board)
    monkeypatch.setitem(page["_ask"].__globals__, "_runs", lambda: runs)
    state = {"desk": {"read": {"id": "2311", "token": "a"}}}
    monkeypatch.setattr(st, "session_state", state)
    page["_ask"]()
    f = finished("2311", saved="27 Dec 2026", reason="the free AI models gave no answer")
    done = {k: getattr(f, k) for k in ("fetched", "verdict", "answer", "saved", "reason")}
    board._set(board.get(f.celex), stage="done", started=0.0, finished=90.0, **done)
    state["desk"] = {"read": {"id": "2311", "token": "b", "run": "saved"}}
    page["_ask"]()
    assert [(r["how"], r["kind"]) for r in page["_read"]()["past"]] == [
        ("No answer after 90 s", "")
    ]


def test_one_visit_starts_only_a_few_new_reads(monkeypatch):
    """
    All visitors share the new reads of a day, so nobody uses them up alone.
    """
    monkeypatch.setattr(desk_data, "ONLINE", "http://localhost:1/none")
    page = runpy.run_path(str(PAGE))
    asked = []
    monkeypatch.setattr(stage_reads.Board, "ask", lambda _, celex: asked.append(celex) or True)
    read = stage_reads.Read("32026R2650", "bmw", "fetched", 0.0, 1)
    monkeypatch.setattr(stage_reads.Board, "get", lambda *_: read if asked else None)
    state = {}
    monkeypatch.setattr(st, "session_state", state)
    for i in range(page["NEW_READS"] + 2):
        state["desk"] = {"read": {"id": "2650", "token": str(i), "new": True}}
        page["_ask"]()
        assert page["_read"]()["full"] == (i >= page["NEW_READS"])
    assert len(asked) == page["NEW_READS"]
    assert page["_read"]()["run"]["id"] == "saved"
    script = (desk_data.PAGE / "page.js").read_text(encoding="utf-8")
    assert f"You have started {page['NEW_READS']} new reads" in script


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


def test_what_the_page_on_how_it_is_built_says_is_in_the_code():
    root = PAGE.parents[2]
    html = (desk_data.PAGE / "page.html").read_text(encoding="utf-8")
    built = html.split('<when test="isBuilt">')[1].split("</when>")[0]
    daily = (root / ".github/workflows/daily.yaml").read_text(encoding="utf-8")
    minute, hour = re.search(r'cron: "(\d+) (\d+) ', daily).groups()
    days = re.search(r'default: "(\d+)"', daily)[1]
    for words in [
        f"Planned for {hour:0>2}:{minute:0>2} UTC",
        f"catalogue, last {days} days",
        f"The same query, last {desk_feed.LOOK_BACK} days",
        f"job 1 by {days} days and job 2 by {desk_feed.LOOK_BACK}",
        f"up to {desk_feed.TRIES} tries in total",
        f"stops after {free_reads.PATIENCE:.0f} seconds",
        f"there are {free_reads.Allowance().acts} of those a day",
    ]:
        assert words in built, words
    tables = "".join(f.read_text(encoding="utf-8") for f in (root / "sql").glob("*.sql"))
    model = built.split("<h2>Data model</h2>")[1].split("</ul>")[0]
    made = re.findall(r"CREATE TABLE IF NOT EXISTS (\w+)", tables)
    assert set(re.findall(r"<code>(\w+)</code>", model)) == set(made)
    for path in re.findall(r"trade-defence-desk/(?:blob|tree)/main/([^\"]+)", built):
        assert (root / path.split("#")[0]).exists(), path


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
