"""
The public page's reads: free models, a daily cap and saved reads. No test here uses the network.
"""

import gzip
import json
from datetime import date
from pathlib import Path

import httpx
import pytest
from openai import AsyncOpenAI

from trade_defence_desk import demo, free_reads, stage, stage_reads

ACTS = Path(__file__).parent / "fixtures" / "stage"
EXPECTED = {
    "32026R2656": "accepted",
    "32026R2311": "accepted",
    "32026R2647": "registered",
    "32026R2393": "accepted",
    "32026R2650": "to_person",
}


def fake_fetch(celex: str) -> bytes:
    return gzip.decompress((ACTS / f"{celex}.xhtml.gz").read_bytes())


def fetched(celex: str) -> stage.Fetched:
    return stage.prepare(celex, fake_fetch(celex))


def run(board: stage_reads.Board) -> dict:
    """
    All five reads, one after the other and without threads.
    """
    for celex in stage.all_acts():
        read = stage_reads.Read(celex, stage.ACTS[celex].company, "waiting", 0.0, 1)
        board._reads[celex] = read
        board._work(read)
    return dict(board._reads)


def test_every_act_has_a_saved_read_that_still_holds():
    for celex, status in EXPECTED.items():
        answer, day = free_reads.saved(celex)
        verdict = stage.verdict(stage.ACTS[celex].company, fetched(celex), answer)
        assert verdict.status == status, celex
        assert verdict.tally.quotes_found == verdict.tally.quotes, celex
        assert day.split()[-1].isdigit() and not day.startswith("0")


def test_saved_files_hold_no_address_and_no_key():
    for path in free_reads.SAVED.glob("*.json"):
        text = path.read_text(encoding="utf-8")
        assert "http" not in text and "100." not in text and "key" not in text.lower()


def test_new_reads_until_the_cap_then_saved_ones():
    asked = []

    def read(f):
        asked.append(f.celex)
        return free_reads.saved(f.celex)[0]

    board = stage_reads.Board(
        read, fake_fetch, saved=free_reads.saved, allowed=free_reads.Allowance(acts=2).take
    )
    reads = run(board)
    assert asked == stage.all_acts()[:2]
    assert [bool(r.saved) for r in reads.values()] == [False, False, True, True, True]
    assert {c: r.status for c, r in reads.items()} == EXPECTED


def test_start_over_does_not_give_new_reads_back():
    allowance = free_reads.Allowance(acts=5)
    board = stage_reads.Board(
        lambda f: free_reads.saved(f.celex)[0],
        fake_fetch,
        saved=free_reads.saved,
        allowed=allowance.take,
    )
    assert not any(r.saved for r in run(board).values())
    board.reset()
    assert all(r.saved for r in run(board).values())


def test_the_cap_starts_again_the_next_day(monkeypatch):
    monkeypatch.setattr(free_reads.Allowance, "_today", staticmethod(lambda: date(2027, 1, 1)))
    allowance = free_reads.Allowance(acts=1)
    assert allowance.take() and not allowance.take()
    monkeypatch.setattr(free_reads.Allowance, "_today", staticmethod(lambda: date(2027, 1, 2)))
    assert allowance.take() and not allowance.take()


def test_a_day_is_five_full_reads():
    assert free_reads.Allowance().acts == 25


def test_a_failed_read_shows_the_saved_one():
    def broken(f):
        raise TimeoutError

    board = stage_reads.Board(broken, fake_fetch, saved=free_reads.saved, allowed=lambda: True)
    reads = run(board)
    assert all(r.stage == "done" and r.saved and not r.reason for r in reads.values())


def test_without_a_saved_read_the_cap_says_why():
    board = stage_reads.Board(
        lambda f: pytest.fail("asked"), fake_fetch, saved=lambda c: None, allowed=lambda: False
    )
    assert run(board)["32026R2656"].reason == "Today's new reads are used up."


@pytest.mark.parametrize("missing", ["OMNIROUTE_URL", "OMNIROUTE_KEY"])
def test_it_never_asks_without_a_key(monkeypatch, missing):
    monkeypatch.setenv("OMNIROUTE_URL", "http://models.test/v1")
    monkeypatch.setenv("OMNIROUTE_KEY", "k")
    monkeypatch.delenv(missing)
    with pytest.raises(demo.LiveFailed, match="no address or key"):
        free_reads.read(fetched("32026R2311"))


def test_what_the_models_are_asked(monkeypatch):
    seen = []
    reading = free_reads.saved("32026R2311")[0]["reading"]

    def server(request: httpx.Request) -> httpx.Response:
        seen.append((request, json.loads(request.content)))
        message = {"role": "assistant", "content": json.dumps(reading)}
        return httpx.Response(
            200,
            json={
                "id": "1",
                "object": "chat.completion",
                "created": 1,
                "model": "particle-ai/particle-1:free",
                "choices": [{"index": 0, "message": message, "finish_reason": "stop"}],
                "usage": {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            },
        )

    def client(**kwargs):
        http = httpx.AsyncClient(transport=httpx.MockTransport(server))
        return AsyncOpenAI(**kwargs, http_client=http)

    monkeypatch.setattr(free_reads, "AsyncOpenAI", client)
    monkeypatch.setenv("OMNIROUTE_URL", "http://models.test/v1")
    monkeypatch.setenv("OMNIROUTE_KEY", "k")
    act = fetched("32026R2311")
    answer = free_reads.read(act)
    [(request, body)] = seen
    assert body["model"] == "tdd-combo" and "tools" not in body
    assert request.headers["X-OmniRoute-No-Cache"] == "true"
    assert request.headers["Authorization"] == "Bearer k"
    assert "check_quotes" not in json.dumps(body["messages"])
    assert [m["role"] for m in body["messages"]].count("system") == 1
    assert answer["model"] == "particle-1" and answer["reading"] == reading
    assert stage.verdict("lidl", act, answer).status == "accepted"
