"""
The desk page's data: the numbers of the examples, and the quay with its daily checks.
"""

import gzip
import itertools
import json
import re
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from trade_defence_desk import desk_data, desk_feed, free_reads, stage, stage_reads

ACTS = Path(__file__).parent / "fixtures" / "stage"
FEED = json.loads(desk_data.FEED.read_text(encoding="utf-8"))
FEED["checks"] = [c for c in FEED["checks"] if c["day"] <= "2026-12-27"]  # the record grows
FEED["acts"] = [a for a in FEED["acts"] if a["found"] <= "2026-12-27"]
SOON = datetime(2026, 12, 28, tzinfo=UTC)  # the day after the last check in the repository


def fetched(number: str) -> stage.Fetched:
    celex = f"32026R{number}"
    return stage.prepare(celex, gzip.decompress((ACTS / f"{celex}.xhtml.gz").read_bytes()))


def record(quiet: int, acts_a_day: int = 1, times: int = 3) -> dict:
    """
    A made-up record: days with new acts, each followed by quiet days.
    """
    checks, acts, day = [], [], date(2027, 1, 1)
    for _ in range(times):
        for i in range(quiet + 1):
            checks.append({"day": day.isoformat(), "at": f"{day}T13:00:00Z"})
            for k in range(acts_a_day if i == 0 else 0):
                act = {**FEED["acts"][0], "act": f"2027/{len(acts) + k}"}
                acts.append(act | {"found": day.isoformat(), "published": day.isoformat()})
            day += timedelta(days=1)
    return {"checks": checks, "acts": acts}


@pytest.mark.parametrize("number", ["2656", "2393", "2311", "2647", "2650"])
def test_the_examples_say_what_the_saved_reads_give(number):
    example = desk_data.examples()[number]
    celex = f"32026R{number}"
    answer, _ = free_reads.saved(celex)
    kept = json.loads((free_reads.SAVED / f"{celex}.json").read_text(encoding="utf-8"))
    f = fetched(number)
    verdict = stage.verdict(stage.ACTS[celex].company, f, answer)

    assert example["kind"] == desk_data.KIND[verdict.status]
    assert example["model"] == answer["model"]
    assert example["secs"] == round(answer["latency_ms"] / 1000)
    assert example["readOn"] == desk_data.long_day(date.fromisoformat(kept["read_on"]))
    assert example["quotesFound"] == verdict.tally.quotes_found == verdict.tally.quotes
    # the same rates in the same order, so no producer has the rate of another one
    rates = [desk_feed.plain_rate(row["rate"]) for row in stage.python_table(f)]
    assert [rate for _, rate in example["table"]] == [r for r, _ in itertools.groupby(rates)]
    if verdict.low is None:
        assert "eur" not in example
    else:
        amounts = [f"{verdict.low:,.0f}", f"{verdict.high:,.0f}"]
        assert example["eur"] == " to ".join(dict.fromkeys(amounts)) + " euros"
    words = " ".join(s.text for s in f.act.sections)
    for before, marked, after, _ in example["quotes"]:
        for part in (before + marked + after).split(" [...] "):
            assert " ".join(part.split()) in " ".join(words.split())


def test_every_check_has_one_place_and_every_act_one_container():
    data = desk_data.page(FEED, SOON)
    days = [bay for bay in data["bays"] if not bay["cls"].startswith("tail")]
    assert len(days) == len(FEED["checks"]) == 18
    shown = [n for bay in days for n in bay["acts"]]
    assert sorted(shown) == sorted(a["act"] for a in FEED["acts"])
    assert data["count"] == "8 new acts in 18 checks"
    assert data["ground"] == "One place for each daily check. Three ran late, after midnight."
    assert data["lead"].startswith("5 of the 8 new acts")
    assert data["last"].endswith("27 December 2026, 14:48 German time. Nothing new that day.")
    json.dumps(data)  # plain data only


def test_long_quiet_times_share_one_place():
    bays, start = desk_data.quay(**{k: record(20)[k] for k in ("checks", "acts")})
    folded = [bay for bay in bays if bay["cls"].startswith("tail on")]
    assert len(folded) == 3 and folded[0]["day"] == "2 to 21"
    assert start == "2027-01-01"
    assert len([b for b in bays if b["cls"].startswith("none")]) <= desk_data.QUIET


def test_the_quay_never_gets_too_full():
    busy = record(2, acts_a_day=6, times=12)
    data = desk_data.page(busy, datetime(2027, 2, 6, tzinfo=UTC))
    full = [bay for bay in data["bays"] if bay["cls"].startswith("full")]
    assert len(full) == desk_data.FULL
    assert all(len(b["acts"]) == desk_data.STACK and b["more"] == 2 for b in full)
    assert "Older acts are in the list below." in data["ground"]
    assert data["count"] == "72 new acts in 36 checks"  # the numbers still count them all


def test_the_page_says_when_the_checks_have_stopped():
    data = desk_data.page(FEED, SOON + timedelta(days=5))
    assert data["last"].startswith("Daily checking has paused. Last check: 27 December 2026")
    assert "every day" not in data["looks"]
    assert data["board"] == "Found up to 27 December 2026"


def test_the_newer_record_wins(monkeypatch):
    kept = json.loads(desk_data.FEED.read_text(encoding="utf-8"))
    newer = {
        **FEED,
        "checks": [*FEED["checks"], {"day": "2099-01-02", "at": "2099-01-02T13:00:00Z"}],
    }
    request = httpx.Request("GET", desk_data.ONLINE)
    answers = {
        "newer": lambda *_, **__: httpx.Response(200, json=newer, request=request),
        "older": lambda *_, **__: httpx.Response(
            200, json={**FEED, "checks": FEED["checks"][:-1]}, request=request
        ),
        "missing": lambda *_, **__: httpx.Response(404, request=request),
        "broken": lambda *_, **__: httpx.Response(200, text="<html>", request=request),
    }
    for name, answer in answers.items():
        monkeypatch.setattr(httpx, "get", answer)
        record = desk_data.Record()
        assert record.get() == (newer if name == "newer" else kept), name
        assert record.reached == (name in ("newer", "older")), name


def test_a_failed_request_keeps_the_last_good_record(monkeypatch):
    newer = {
        **FEED,
        "checks": [*FEED["checks"], {"day": "2099-01-02", "at": "2099-01-02T13:00:00Z"}],
    }
    request = httpx.Request("GET", desk_data.ONLINE)
    monkeypatch.setattr(
        httpx, "get", lambda *_, **__: httpx.Response(200, json=newer, request=request)
    )
    record = desk_data.Record()
    assert record.get() == newer
    monkeypatch.setattr(httpx, "get", lambda *_, **__: pytest.fail("asked again too soon"))
    assert record.get() == newer

    def gone(*_, **__):
        raise httpx.ConnectTimeout("no answer")

    monkeypatch.setattr(httpx, "get", gone)
    record._next = 0
    assert record.get() == newer and record.reached


@pytest.mark.parametrize("fault", [[], {"checks": None}, {"checks": [{"day": "2099-01-01"}]}])
def test_an_odd_online_record_is_not_used(monkeypatch, fault):
    request = httpx.Request("GET", desk_data.ONLINE)
    monkeypatch.setattr(
        httpx, "get", lambda *_, **__: httpx.Response(200, json=fault, request=request)
    )
    record = desk_data.Record()
    assert record.get()["acts"] and not record.reached


def test_the_page_does_not_say_paused_when_it_only_has_the_old_copy():
    data = desk_data.page(FEED, SOON + timedelta(days=5), reached=False)
    assert "paused" not in data["last"]
    assert data["last"].startswith("This list ends on 27 December 2026.")


def test_a_new_read_is_told_step_by_step():
    example = desk_data.examples()["2656"]
    f = fetched("2656")
    read = stage_reads.Read("32026R2656", "lidl", "ai_reading", 0.0, 1, fetched=f, finished=12.0)
    half = desk_data.new_steps(read, example)
    assert half["done"] == 2 and half["steps"][1]["said"] == "2 rates found"

    answer, _ = free_reads.saved("32026R2656")
    verdict = stage.verdict("lidl", f, answer)
    done = desk_data.new_steps(
        stage_reads.Read("32026R2656", "lidl", "done", 0.0, 1, f, verdict, finished=12.0), example
    )
    assert done["done"] == 5 and done["kind"] == "agree" and done["model"] == "intellect-4"
    assert done["steps"][3]["said"] == "13 of 13 found, word for word"

    none = stage.verdict("lidl", f, None)
    lost = desk_data.new_steps(
        stage_reads.Read("32026R2656", "lidl", "done", 0.0, 1, f, none, finished=12.0), example
    )
    assert lost["kind"] == "person" and lost["steps"][2]["said"] == "Gave no usable answer"


def test_the_words_on_the_page_are_plain():
    text = " ".join(
        (desk_data.PAGE / name).read_text(encoding="utf-8")
        for name in ("page.html", "feed.json", "examples.json")
    )
    assert chr(0x2014) not in text and chr(0x2013) not in text
    for word in ("tax", "exempt", "final duty", "will cost", "replay", r"\d+\.\d+\.\d+\.\d+"):
        assert not re.search(rf"\b{word}\b", text, re.IGNORECASE), word
