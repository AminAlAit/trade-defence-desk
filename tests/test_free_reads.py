"""
The public page's reads: free models, a daily cap and saved reads. No test here uses the network.
"""

import gzip
import json
import threading
import time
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
        read = stage_reads.Read(celex, stage.ACTS[celex].company, "waiting", time.time(), 1)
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
    assert all(r.stage == "done" and r.saved for r in reads.values())
    assert {r.reason for r in reads.values()} == {"the free AI models gave no answer"}


@pytest.mark.parametrize(
    ("fault", "used"), [(TimeoutError(), 5), (stage_reads.NotReached("no network"), 0)]
)
def test_a_read_that_reached_no_model_does_not_count(fault, used):
    def broken(f):
        raise fault

    allowance = free_reads.Allowance(acts=5)
    board = stage_reads.Board(
        broken,
        fake_fetch,
        saved=free_reads.saved,
        allowed=allowance.take,
        give_back=allowance.give_back,
    )
    reads = run(board)
    assert allowance._used == used
    if not used:
        assert {r.reason for r in reads.values()} == {"the AI models can't be reached right now"}


def test_a_read_waits_for_the_network(monkeypatch):
    seen = models(monkeypatch, 200)
    good, tries = free_reads.AsyncOpenAI, []

    def client(**kwargs):
        tries.append(1)
        if len(tries) < 3:  # not joined yet

            def nobody(request):
                raise httpx.ConnectError("refused")

            http = httpx.AsyncClient(transport=httpx.MockTransport(nobody))
            return AsyncOpenAI(**kwargs, http_client=http)
        return good(**kwargs)

    monkeypatch.setattr(free_reads, "AsyncOpenAI", client)
    assert free_reads.read(fetched("32026R2311"), timeout=20)["model"] == "particle-1"
    assert len(tries) == 3 and len(seen) == 1


def test_without_a_network_the_read_gives_up_early(monkeypatch):
    models(monkeypatch, 200)

    def nobody(request):
        raise httpx.ConnectError("refused")

    def client(**kwargs):
        return AsyncOpenAI(
            **kwargs, http_client=httpx.AsyncClient(transport=httpx.MockTransport(nobody))
        )

    monkeypatch.setattr(free_reads, "AsyncOpenAI", client)
    monkeypatch.setattr(free_reads, "JOINING", 0.3)
    with pytest.raises(stage_reads.NotReached, match="no connection"):
        free_reads.read(fetched("32026R2311"), timeout=20)


def test_a_refused_connection_counts_as_not_reached(monkeypatch):
    """
    With the real network library: nothing listens on port 1.
    """
    monkeypatch.setenv("OMNIROUTE_URL", "http://localhost:1/v1")
    monkeypatch.setenv("OMNIROUTE_KEY", "k")
    monkeypatch.setattr(free_reads, "JOINING", 0.1)
    with pytest.raises(stage_reads.NotReached, match="no connection"):
        free_reads.read(fetched("32026R2311"), timeout=20)


def test_the_public_board_keeps_the_daily_limit(monkeypatch):
    """
    The board of the real app, not one built here: one read, then the saved ones and why.
    """
    asked = []

    def read(fetched, timeout, heard):
        asked.append(fetched.celex)
        return free_reads.saved(fetched.celex)[0]

    monkeypatch.setattr(free_reads, "read", read)
    monkeypatch.setattr(free_reads.Acts, "get", lambda _, celex: fake_fetch(celex))
    monkeypatch.setattr(free_reads, "Allowance", lambda real=free_reads.Allowance: real(1))
    reads = run(free_reads.board())
    assert len(asked) == 1
    assert [bool(r.saved) for r in reads.values()] == [False, True, True, True, True]
    assert {r.reason for r in list(reads.values())[1:]} == {"today's new reads are used up"}


def test_the_public_board_counts_only_reads_that_reached_a_model(monkeypatch):
    asked = []

    def read(fetched, timeout, heard):
        asked.append(fetched.celex)
        raise stage_reads.NotReached("no connection")

    monkeypatch.setattr(free_reads, "read", read)
    monkeypatch.setattr(free_reads.Acts, "get", lambda _, celex: fake_fetch(celex))
    monkeypatch.setattr(free_reads, "Allowance", lambda real=free_reads.Allowance: real(1))
    reads = run(free_reads.board())
    assert len(asked) == len(reads) == 5 and all(r.saved for r in reads.values())


def test_all_pages_share_one_board():
    assert free_reads.shared_board() is free_reads.shared_board()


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


def landed(board: stage_reads.Board, seconds: float = 20) -> dict:
    """
    Start the board with its threads and wait until every act has landed.
    """
    board.start()
    end = time.time() + seconds
    while not board.landed() and time.time() < end:
        time.sleep(0.05)
    return board.state()


def test_at_most_two_acts_are_asked_at_the_same_time():
    lock, now, most = threading.Lock(), [0], [0]

    def read(f, timeout, heard):
        with lock:
            now[0] += 1
            most[0] = max(most[0], now[0])
        time.sleep(0.2)
        with lock:
            now[0] -= 1
        return free_reads.saved(f.celex)[0]

    board = stage_reads.Board(read, fake_fetch, saved=free_reads.saved, at_once=2, patience=30)
    reads = landed(board)
    assert most[0] == 2
    assert {c: r.status for c, r in reads.items()} == EXPECTED
    assert not any(r.saved for r in reads.values())


def test_when_the_time_is_up_every_act_shows_its_saved_read(monkeypatch):
    monkeypatch.setattr(stage_reads, "TOO_LATE", 1.0)
    asked = []

    def slow(f, timeout, heard):
        asked.append(f.celex)
        time.sleep(max(0, timeout))
        raise TimeoutError

    spent = free_reads.Allowance(acts=25)
    board = stage_reads.Board(
        slow, fake_fetch, saved=free_reads.saved, allowed=spent.take, at_once=2, patience=5
    )
    reads = landed(board)
    assert all(r.stage == "done" and r.saved for r in reads.values())
    assert len(asked) == spent._used <= 2  # an act that never got its turn costs nothing


def test_after_start_over_a_waiting_act_is_not_asked():
    go, asked = threading.Event(), []

    def read(f):
        asked.append(f.celex)
        go.wait(10)
        return free_reads.saved(f.celex)[0]

    board = stage_reads.Board(read, fake_fetch, saved=free_reads.saved, at_once=2)
    board.start()
    end = time.time() + 10
    while time.time() < end and (
        len(asked) < 2 or any(not r.fetched for r in board.state().values())
    ):
        time.sleep(0.05)
    board.reset()
    go.set()
    time.sleep(1)
    assert len(asked) == 2


def test_the_public_board_reads_two_at_a_time_for_90_seconds():
    board = free_reads.board()
    assert board.patience == 90 and board._turns._value == 2


def models(monkeypatch, *statuses: int) -> list:
    """
    A fake server that answers with these statuses in turn; 200 gives a right reading.
    """
    seen, left = [], list(statuses)
    reading = free_reads.saved("32026R2311")[0]["reading"]

    def server(request: httpx.Request) -> httpx.Response:
        seen.append((request, json.loads(request.content)))
        status = left.pop(0) if len(left) > 1 else left[0]
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "no"}})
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
    monkeypatch.setattr(free_reads, "ASK_AGAIN", 0.05)
    monkeypatch.setenv("OMNIROUTE_URL", "http://models.test/v1")
    monkeypatch.setenv("OMNIROUTE_KEY", "k")
    return seen


def test_what_the_models_are_asked(monkeypatch):
    seen = models(monkeypatch, 200)
    act = fetched("32026R2311")
    answer = free_reads.read(act)
    [(request, body)] = seen
    assert body["model"] == "tdd-combo" and "tools" not in body
    assert request.headers["X-OmniRoute-No-Cache"] == "true"
    assert request.headers["Authorization"] == "Bearer k"
    assert "check_quotes" not in json.dumps(body["messages"])
    assert [m["role"] for m in body["messages"]].count("system") == 1
    assert answer["model"] == "particle-1"
    assert answer["reading"] == free_reads.saved("32026R2311")[0]["reading"]
    assert stage.verdict("lidl", act, answer).status == "accepted"


def test_the_answer_is_followed_while_it_is_written(monkeypatch):
    """
    The model thinks first, then writes. Only what it writes shows, and only the end of it.
    """
    reading = json.dumps(free_reads.saved("32026R2311")[0]["reading"])
    parts = [{"reasoning_content": "Let me see"}]
    parts += [{"content": reading[i : i + 200]} for i in range(0, len(reading), 200)]

    def server(request: httpx.Request) -> httpx.Response:
        assert json.loads(request.content)["stream"] is True
        chunk = {"id": "1", "object": "chat.completion.chunk", "created": 1, "model": "a/one:free"}
        lines = [chunk | {"choices": [{"index": 0, "delta": p}]} for p in parts]
        lines.append(chunk | {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]})
        text = "".join(f"data: {json.dumps(line)}\n\n" for line in lines) + "data: [DONE]\n\n"
        return httpx.Response(200, text=text, headers={"content-type": "text/event-stream"})

    def client(**kwargs):
        http = httpx.AsyncClient(transport=httpx.MockTransport(server))
        return AsyncOpenAI(**kwargs, http_client=http)

    clock = iter(range(1, 10_000))  # each look at the clock is a second later
    monkeypatch.setattr(free_reads, "AsyncOpenAI", client)
    monkeypatch.setattr(free_reads.time, "monotonic", lambda: float(next(clock)))
    monkeypatch.setenv("OMNIROUTE_URL", "http://models.test/v1")
    monkeypatch.setenv("OMNIROUTE_KEY", "k")
    heard = []
    answer = free_reads.read(fetched("32026R2311"), heard=heard.append)
    assert answer["model"] == "one" and json.dumps(answer["reading"]) == reading
    assert heard[0] == {"writing": False, "letters": 10, "tail": ""}
    assert heard[-1]["writing"] and heard[-1]["letters"] == len(reading)
    assert heard[-1]["tail"] == reading[-free_reads.TAIL :]


def test_busy_models_are_asked_again(monkeypatch):
    seen = models(monkeypatch, 429, 503, 200)
    assert free_reads.read(fetched("32026R2311"), timeout=20)["model"] == "particle-1"
    assert len(seen) == 3


def test_asking_again_stops_when_the_time_is_up(monkeypatch):
    models(monkeypatch, 429)
    start = time.time()
    with pytest.raises(TimeoutError):
        free_reads.read(fetched("32026R2311"), timeout=1)
    assert time.time() - start < 5


@pytest.mark.parametrize("status", [401, 403])
def test_a_refused_key_is_not_asked_again(monkeypatch, status):
    seen = models(monkeypatch, status)
    with pytest.raises(stage_reads.NotReached, match="refused"):
        free_reads.read(fetched("32026R2311"), timeout=20)
    assert len(seen) == 1


def test_an_act_is_fetched_once_in_ten_minutes(monkeypatch):
    fetches = []

    def fetch(celex):
        fetches.append(celex)
        return b"act"

    acts = free_reads.Acts(fetch)
    assert [acts.get("32026R2656") for _ in range(3)] == [b"act"] * 3
    assert acts.get("32026R2650") == b"act" and fetches == ["32026R2656", "32026R2650"]
    monkeypatch.setattr(free_reads, "KEEP", -1.0)
    acts.get("32026R2656")
    assert len(fetches) == 3


def test_start_over_waits_for_the_reads_on_the_public_page():
    go = threading.Event()

    def slow(f, timeout, heard):
        go.wait(20)
        raise TimeoutError

    board = stage_reads.Board(slow, fake_fetch, saved=free_reads.saved, patience=60)
    for _ in range(5):  # a loop of clicks
        board.start()
        board.reset()
    assert next(board._attempts) == 6  # five reads, not twenty-five
    go.set()
    end = time.time() + 20
    while not board.landed() and time.time() < end:
        time.sleep(0.05)
    board.reset()
    assert board.state() == {}
