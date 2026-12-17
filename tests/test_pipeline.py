"""Tests for the daily run and the replay (B-04). None of them uses the internet.

A fake catalogue and a fake download server stand in for the EU Publications Office.
The act text is the sample act 2026/2393 from data/sample_acts.
"""

import gzip
import os
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from trade_defence_desk.exam import MissingKeyError
from trade_defence_desk.ingest import FoundDocument
from trade_defence_desk.pipeline import (
    MemorySink,
    PostgresSink,
    daily,
    hidden,
    replay,
    summary,
)

SAMPLE = Path(__file__).resolve().parents[1] / "data" / "sample_acts" / "32026R2393.xhtml.gz"
RAW = gzip.decompress(SAMPLE.read_bytes())
TODAY = date(2026, 12, 9)
TITLE = (
    "Commission Implementing Regulation (EU) 2026/9999 imposing a definitive anti-dumping "
    "duty on imports of certain widgets originating in the People's Republic of China"
)


def binding(celex: str, day: str, title: str) -> dict:
    return {"celex": {"value": celex}, "date": {"value": day}, "title": {"value": title}}


def fake_eu(found: list[dict], texts: dict[str, bytes]) -> httpx.Client:
    """A client whose server answers the catalogue query and the act downloads."""

    def answer(request: httpx.Request) -> httpx.Response:
        if request.method == "POST":
            return httpx.Response(200, json={"results": {"bindings": found}})
        celex = httpx.URL(str(request.url)).path.rsplit("/", 1)[-1]
        if celex in texts:
            return httpx.Response(200, content=texts[celex])
        return httpx.Response(404)

    return httpx.Client(transport=httpx.MockTransport(answer))


def clock():
    """A clock that moves one second each time it is read."""
    t = [datetime(2026, 12, 9, 6, 30, tzinfo=UTC)]

    def now() -> datetime:
        t[0] += timedelta(seconds=1)
        return t[0]

    return now


def never_sealed(celex: str) -> bool:
    return False


def run_daily(sink, found, texts, tmp_path, now=None):
    with fake_eu(found, texts) as client:
        return daily(
            sink, client, TODAY, 7, tmp_path, now=now or clock(), sealed=never_sealed, pause=0
        )


# ------------------------------------------------------------------ daily


def test_daily_stores_a_new_act_with_its_sections(tmp_path):
    sink = MemorySink()
    found = [binding("32026R9999", "2026-12-08", TITLE)]
    run = run_daily(sink, found, {"32026R9999": RAW}, tmp_path)

    act = sink.acts["32026R9999"]
    assert act.act_type == "definitive"
    assert act.bytes == len(RAW) and not act.is_holdout_hidden
    assert len(sink.sections["32026R9999"]) > 100
    assert (tmp_path / "32026R9999.xhtml.gz").exists()

    steps = [(e.step, e.status) for e in sink.events(run.run_id)]
    assert steps == [
        ("find", "ok"),
        ("download", "ok"),
        ("triage", "ok"),
        ("normalise", "ok"),
        ("store_act", "ok"),
    ]
    assert run.finished_at is not None and run.kind == "daily"


def test_daily_skips_what_is_stored_and_notices(tmp_path):
    sink = MemorySink()
    found = [
        binding("32026R9999", "2026-12-08", TITLE),
        binding("52026XC09999", "2026-12-08", "Notice of initiation of an anti-dumping proceeding"),
    ]
    now = clock()  # one clock for both runs, so they get different run ids
    first = run_daily(sink, found, {"32026R9999": RAW}, tmp_path, now)
    second = run_daily(sink, found, {"32026R9999": RAW}, tmp_path, now)
    assert first.run_id != second.run_id

    events = sink.events(second.run_id)
    assert [(e.step, e.status, e.detail) for e in events[1:]] == [
        ("download", "skipped", "already stored"),
        ("download", "skipped", "a notice: listed, not downloaded"),
    ]


def test_a_failed_download_is_an_event_and_the_run_goes_on(tmp_path):
    sink = MemorySink()
    found = [
        binding("32026R9998", "2026-12-07", TITLE),  # the server answers 404
        binding("32026R9999", "2026-12-08", TITLE),
    ]
    run = run_daily(sink, found, {"32026R9999": RAW}, tmp_path)

    events = sink.events(run.run_id)
    failed = [e for e in events if e.status == "failed"]
    assert [(e.step, e.celex) for e in failed] == [("download", "32026R9998")]
    assert "404" in failed[0].detail
    assert set(sink.acts) == {"32026R9999"}


def test_an_act_that_does_not_parse_is_still_stored(tmp_path):
    sink = MemorySink()
    found = [binding("32026R9999", "2026-12-08", TITLE)]
    run = run_daily(sink, found, {"32026R9999": b"<html><p>not an act"}, tmp_path)

    by_step = {e.step: e.status for e in sink.events(run.run_id)}
    assert by_step["normalise"] == "failed"
    assert by_step["store_act"] == "ok"
    assert sink.sections["32026R9999"] == []


def test_a_failed_find_ends_the_run(tmp_path):
    def broken(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)

    sink = MemorySink()
    with httpx.Client(transport=httpx.MockTransport(broken)) as client:
        run = daily(sink, client, TODAY, 7, tmp_path, now=clock(), pause=0)
    events = sink.events(run.run_id)
    assert [(e.step, e.status) for e in events] == [("find", "failed")]
    assert run.finished_at is not None


# ------------------------------------------------------------------ the sealed exam


def doc(day: date) -> FoundDocument:
    return FoundDocument(celex="32026R9999", kind="regulation", title=TITLE, date_document=day)


def test_an_act_newer_than_the_exam_draw_is_never_hidden():
    def no_key(celex: str) -> bool:
        raise MissingKeyError("no key")

    assert hidden(doc(date(2026, 12, 8)), no_key) == (False, "")


def test_an_older_act_without_the_key_is_hidden_to_be_safe():
    def no_key(celex: str) -> bool:
        raise MissingKeyError("no key")

    assert hidden(doc(date(2026, 1, 5)), no_key) == (True, "no exam key: hidden to be safe")


def test_a_sealed_act_is_stored_hidden_and_not_cut_into_sections(tmp_path):
    sink = MemorySink()
    found = [binding("32026R9999", "2026-01-05", TITLE)]
    with fake_eu(found, {"32026R9999": RAW}) as client:
        run = daily(
            sink, client, date(2026, 1, 8), 7, tmp_path, now=clock(), sealed=lambda c: True, pause=0
        )
    assert sink.acts["32026R9999"].is_holdout_hidden
    assert sink.sections["32026R9999"] == []
    normalise = [e for e in sink.events(run.run_id) if e.step == "normalise"]
    assert [(e.status, e.detail) for e in normalise] == [("skipped", "sealed exam act")]


# ------------------------------------------------------------------ replay


def test_replay_prints_every_step_in_order_and_waits_less_at_speed(tmp_path):
    sink = MemorySink()
    run = run_daily(
        sink, [binding("32026R9999", "2026-12-08", TITLE)], {"32026R9999": RAW}, tmp_path
    )
    lines: list[str] = []
    waits: list[float] = []
    assert replay(sink.events(None), speed=10, out=lines.append, wait=waits.append) == 0

    assert lines[0] == f"[replay] run {run.run_id}, 5 steps, speed x10"
    assert all(line.startswith("[replay] ") for line in lines)
    assert [line.split()[2] for line in lines[1:]] == [
        "find",
        "download",
        "triage",
        "normalise",
        "store_act",
    ]
    assert waits and all(0 < w <= 2.0 for w in waits)


def test_replay_at_speed_0_does_not_wait(tmp_path):
    sink = MemorySink()
    run_daily(sink, [binding("32026R9999", "2026-12-08", TITLE)], {"32026R9999": RAW}, tmp_path)
    waits: list[float] = []
    replay(sink.events(None), speed=0, out=lambda _: None, wait=waits.append)
    assert waits == []


def test_replay_of_nothing_says_so():
    lines: list[str] = []
    assert replay([], out=lines.append) == 1
    assert lines == ["[replay] no events for this run"]


def test_summary_counts_the_statuses(tmp_path):
    sink = MemorySink()
    run = run_daily(
        sink, [binding("32026R9999", "2026-12-08", TITLE)], {"32026R9999": RAW}, tmp_path
    )
    assert summary(run, sink.events(run.run_id)).endswith("5 steps (5 ok, 0 failed, 0 skipped)")


# ------------------------------------------------------------------ Postgres


@pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="needs Postgres")
def test_daily_and_replay_against_postgres(tmp_path):
    sink = PostgresSink(os.environ["DATABASE_URL"])
    sink.create_tables()
    sink.conn.execute("DELETE FROM act_section WHERE celex = '32026R9999'")
    sink.conn.execute("DELETE FROM act WHERE celex = '32026R9999'")
    # the fixed clock gives the same run id every time: remove an earlier run of this test
    run_id = f"daily-{clock()():%Y%m%dT%H%M%S%fZ}"
    sink.conn.execute("DELETE FROM run_event WHERE run_id = %s", [run_id])
    sink.conn.execute("DELETE FROM run WHERE run_id = %s", [run_id])
    run = run_daily(
        sink, [binding("32026R9999", "2026-12-08", TITLE)], {"32026R9999": RAW}, tmp_path
    )

    assert run.run_id == run_id
    assert "32026R9999" in sink.known()
    assert [e.step for e in sink.events(run.run_id)][-1] == "store_act"
    assert sink.events(None)[0].run_id == run.run_id
