"""
The five background reads, with a fake fetch and a fake AI Router: no test here uses the network.
"""

import gzip
import threading
import time
from pathlib import Path

import httpx
import pytest

from trade_defence_desk import demo, extract, stage, stage_reads

ACTS = Path(__file__).parent / "fixtures" / "stage"


def fake_fetch(celex: str) -> bytes:
    saved = celex if celex != "32026R2650" else "32026R2656"  # no copy of the tyres act
    return gzip.decompress((ACTS / f"{saved}.xhtml.gz").read_bytes())


def answer(f: stage.Fetched, rate: str | None = None) -> dict:
    """
    An answer that reads the table as Python does, or with the first rate changed.
    """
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
    if rate is not None:
        rows[0]["rate_text"] = rate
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


def wait_for(test, seconds=20.0):
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return
        time.sleep(0.02)
    raise AssertionError("waited too long")


def test_five_fast_reads_land():
    board = stage_reads.Board(answer, fake_fetch)
    assert board.summary() == "0 of 5 read" and not board.landed()
    assert board.start()
    wait_for(board.landed)
    reads = board.state()
    assert list(reads) == stage.all_acts()
    assert all(r.stage == "done" and r.finished and r.reason == "" for r in reads.values())
    assert reads["32026R2656"].status == "accepted"
    assert reads["32026R2656"].verdict.low is not None
    assert reads["32026R2647"].status == "registered"
    assert reads["32026R2311"].company == "lidl"
    assert board.summary() == "5 of 5 read"


def test_a_second_click_starts_nothing():
    calls = []

    def read(f):
        calls.append(f.celex)
        return answer(f)

    board = stage_reads.Board(read, fake_fetch)
    assert board.start()
    assert not board.start()
    wait_for(board.landed)
    assert not board.start()
    assert sorted(calls) == sorted(stage.all_acts())


def test_pythons_table_shows_while_the_ai_reads():
    go = threading.Event()

    def slow(f):
        go.wait(10)
        return answer(f)

    board = stage_reads.Board(slow, fake_fetch)
    board.start()
    try:
        wait_for(lambda: board.get("32026R2393").stage == "ai_reading")
        now = board.get("32026R2393")
        assert now.status == "reading" and now.verdict is None and now.finished is None
        assert len(now.fetched.rows) == 8
        assert board.summary() == "0 of 5 read"
    finally:
        go.set()
    wait_for(board.landed)


def test_too_slow_fails_then_a_late_answer_is_still_used():
    go = threading.Event()

    def slow(f):
        go.wait(10)
        return answer(f)

    board = stage_reads.Board(slow, fake_fetch, limit=0.3)
    board.start()
    try:
        wait_for(lambda: board.get("32026R2656").stage == "failed")
        now = board.get("32026R2656")
        assert now.status == "failed"
        assert now.reason == "The AI Router gave no answer within 0.3 seconds."
        assert now.finished == now.started + 0.3
    finally:
        go.set()
    wait_for(lambda: board.get("32026R2656").stage == "done")
    assert board.get("32026R2656").status == "accepted"


def test_the_limit_reads_like_the_design():
    assert stage_reads.too_slow(210) == "The AI Router gave no answer within 3.5 minutes."


def test_the_limit_from_the_environment(monkeypatch):
    monkeypatch.setenv("STAGE_READ_LIMIT", "20")
    assert stage_reads.Board(answer, fake_fetch).limit == 20
    monkeypatch.delenv("STAGE_READ_LIMIT")
    assert stage_reads.Board(answer, fake_fetch).limit == 600


def test_a_late_answer_never_overwrites_a_retry():
    go = threading.Event()
    first = {}

    def read(f):
        if f.celex == "32026R2656" and not first:
            first["done"] = True
            go.wait(10)
            return answer(f, rate="99%")  # differs from Python: to a person
        return answer(f)

    board = stage_reads.Board(read, fake_fetch, limit=0.3)
    board.start()
    try:
        wait_for(lambda: first)  # the first attempt is the slow one
        wait_for(lambda: board.get("32026R2656").stage == "failed")
        before = board.get("32026R2656").attempt
        assert board.retry("32026R2656")
        wait_for(lambda: board.get("32026R2656").stage == "done")
    finally:
        go.set()
    time.sleep(0.3)  # the old thread has answered by now
    now = board.get("32026R2656")
    assert now.attempt > before and now.status == "accepted"


def test_a_retry_only_after_a_failure():
    board = stage_reads.Board(answer, fake_fetch)
    assert not board.retry("32026R2656")  # nothing started
    board.start()
    wait_for(board.landed)
    assert not board.retry("32026R2656")  # done already
    with pytest.raises(ValueError):
        board.retry("32025R0261")


def test_a_router_failure_says_so_plainly():
    def fail(f):
        raise demo.LiveFailed("the AI Router gave no answer (ReadTimeout)")

    board = stage_reads.Board(fail, fake_fetch)
    board.start()
    wait_for(board.landed)
    for read in board.state().values():
        assert read.stage == "failed" and read.fetched is not None
        assert read.reason == "The AI Router gave no answer (ReadTimeout)."
    assert board.summary() == "0 of 5 read"
    assert board.retry("32026R2650")


def test_a_fetch_failure_says_so_plainly():
    def offline(celex):
        raise httpx.ConnectError("secret address")

    board = stage_reads.Board(answer, offline)
    board.start()
    wait_for(board.landed)
    read = board.get("32026R2656")
    assert read.fetched is None
    assert read.reason == "The act could not be fetched (ConnectError)."


def test_a_broken_answer_cannot_crash_the_verdict(monkeypatch):
    def broken(key, fetched, answer):
        raise KeyError("reading")

    monkeypatch.setattr(stage, "verdict", broken)
    board = stage_reads.Board(answer, fake_fetch)
    board.start()
    wait_for(board.landed)
    assert board.get("32026R2311").reason == "The verdict could not be worked out (KeyError)."


def test_no_key_on_the_laptop(monkeypatch):
    monkeypatch.delenv("ROUTER_URL", raising=False)
    monkeypatch.delenv("ROUTER_TOKEN", raising=False)
    board = stage_reads.Board(fetch=fake_fetch)
    board.start()
    wait_for(board.landed)
    assert board.get("32026R2647").reason == "No AI Router address or token on this laptop."


def test_wrong_model_does_not_count(monkeypatch):
    def other(*args, **kwargs):
        raise extract.WrongModel(["other-model"])

    monkeypatch.setattr(extract, "ask", other)
    board = stage_reads.Board(fetch=fake_fetch)
    board.start()
    wait_for(board.landed)
    reason = board.get("32026R2393").reason
    assert reason.startswith("The AI Router answered by other-model")
    assert reason.endswith("so the answer does not count.")


def test_the_real_read_is_fresh(monkeypatch):
    seen = {}

    def ask(celex, sections, cache, exam):
        seen.update(cache=cache, exam=exam, empty=not any(cache.iterdir()))
        return {"celex": celex}, False

    monkeypatch.setattr(extract, "ask", ask)
    fetched = stage.prepare("32026R2311", fake_fetch("32026R2311"))
    assert stage_reads.read_now(fetched) == {"celex": "32026R2311"}
    assert seen["exam"] is False and seen["empty"]
    assert seen["cache"] != extract.CACHE and not seen["cache"].exists()


def test_reset_forgets_and_ignores_old_threads():
    go, second = threading.Event(), threading.Event()
    waiting, writes = [], []

    def read(f):
        if second.is_set():
            return answer(f)
        waiting.append(f.celex)
        go.wait(10)
        return answer(f, "99,9") if f.rows else answer(f)

    class Watched(stage_reads.Board):
        def _set(self, read, **changes):
            ok = super()._set(read, **changes)
            writes.append((read.attempt, changes.get("stage"), ok))
            return ok

    board = Watched(read, fake_fetch)
    board.start()
    wait_for(lambda: len(waiting) == 5)
    board.reset()
    assert board.state() == {} and board.summary() == "0 of 5 read"
    second.set()
    assert board.start()
    wait_for(board.landed)
    go.set()
    wait_for(lambda: len([w for w in writes if w[0] <= 5 and w[1] in ("done", "failed")]) == 5)
    old = [w for w in writes if w[0] <= 5 and w[1] in ("done", "failed")]
    assert not any(ok for _, _, ok in old)
    reads = board.state()
    assert all(r.attempt > 5 and r.stage == "done" for r in reads.values())
    assert reads["32026R2656"].status == "accepted"


def test_a_slow_read_says_so_and_keeps_reading():
    go = threading.Event()

    def slow(fetched):
        go.wait(5)
        return answer(fetched)

    board = stage_reads.Board(slow, fake_fetch, limit=5, slow=0.2)
    board.start()
    time.sleep(0.5)
    read = board.get("32026R2656")
    assert read.status == "reading" and read.slow
    assert not board.retry("32026R2656")
    go.set()
    for _ in range(100):
        if board.landed():
            break
        time.sleep(0.05)
    assert board.get("32026R2656").stage == "done"
