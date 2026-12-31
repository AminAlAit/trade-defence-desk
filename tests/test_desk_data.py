"""
The desk page's data: the numbers of the examples, and the quay with its daily checks.
"""

import gzip
import itertools
import json
import re
import threading
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx
import pytest

from trade_defence_desk import desk_data, desk_feed, free_reads, stage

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
        amounts = [a.replace(",", desk_data.GAP) for a in amounts]
        assert example["eur"] == " to ".join(dict.fromkeys(amounts)) + " euros"
    words = " ".join(s.text for s in f.act.sections)
    for before, marked, after, _ in example["quotes"]:
        for part in (before + marked + after).split(" [...] "):
            assert " ".join(part.split()) in " ".join(words.split())


def test_the_numbers_of_our_test_are_those_of_the_report():
    report = (Path(__file__).parents[1] / "docs/10_EVALUATION.md").read_text(encoding="utf-8")
    right, wrong, person = desk_data.TEST.values()
    assert f"| Combined    | {right} of {right + wrong}  |" in report
    assert f"The other {person} went to a person." in report


def test_every_check_has_one_place_and_every_act_one_container():
    data = desk_data.page(FEED, SOON)
    days = [bay for bay in data["bays"] if not bay["cls"].startswith("tail")]
    assert len(days) == len(FEED["checks"]) == 18
    shown = [n for bay in days for n in bay["acts"]]
    assert sorted(shown) == sorted(a["act"] for a in FEED["acts"])
    assert data["count"] == "8 new acts"
    assert data["ground"].startswith("Each box is one new act, above the day the app found it.")
    assert data["last"] == "Last check: 27 Dec, 14:48"
    json.dumps(data)  # plain data only


def test_an_opened_act_shows_its_dates_codes_and_rates():
    acts = {a["act"]: a for a in desk_data.page(FEED, SOON)["acts"]}
    ended, wire, steel = acts["2026/2713"], acts["2026/2750"], acts["2026/2756"]
    assert ended["over"] and not wire["over"]
    assert ended["facts"] == [
        ["Was in force", "15 December 2026 to 16 December 2026"],
        ["Rates count from", "30 September 2020"],
        ["Refund", "Customs pays back what was paid too much, on request"],
        ["Customs codes", "ex 3905 30 00 (ex = only part of the code)"],
    ]
    assert ended["over"] == "No longer in force, but refunds are possible"
    assert ["Rates count from", "10 May 2026, for registered imports"] in acts["2026/2656"]["facts"]
    assert wire["facts"][0] == ["In force", "Since 18 December 2026"]
    assert steel["facts"][1][1].count(",") == 12
    assert len(wire["table"]) == 13 and len(steel["table"]) == 17
    assert steel["table"][-1] == ["Shipped from Türkiye", "17.3%", "C999"]
    before = desk_data.in_force({"start": "2027-02-01"}, date(2027, 1, 31))
    assert before == ["In force", "From 1 February 2027"]
    # an act of the older record has none of this, and still shows
    old = {k: v for k, v in FEED["acts"][0].items() if k not in ("start", "end", "codes", "table")}
    shown = desk_data.page({**FEED, "acts": [old]}, SOON)["acts"][0]
    assert shown["facts"] == shown["table"] == [] and not shown["over"]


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
    assert data["count"] == "72 new acts"  # the numbers still count them all


def test_the_page_says_when_the_checks_have_stopped():
    data = desk_data.page(FEED, SOON + timedelta(days=5))
    assert data["last"].startswith("Daily checking has paused. Last check: 27 Dec")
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


def test_only_the_first_visitor_waits_for_the_record(monkeypatch):
    go = threading.Event()
    newer = {
        **FEED,
        "checks": [*FEED["checks"], {"day": "2099-01-02", "at": "2099-01-02T13:00:00Z"}],
    }
    monkeypatch.setattr(desk_data, "_online", lambda: FEED)
    record = desk_data.Record()
    first = record.get()
    monkeypatch.setattr(desk_data, "_online", lambda: newer if go.wait(10) else None)
    record._next = 0.001  # ten minutes later
    assert record.get() is first and record.get() is first  # nobody waits
    go.set()
    end = time.monotonic() + 5
    while record.get() is not newer and time.monotonic() < end:
        time.sleep(0.01)
    assert record.get() is newer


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


def test_the_words_on_the_page_are_plain():
    text = " ".join(
        (desk_data.PAGE / name).read_text(encoding="utf-8")
        for name in ("page.html", "feed.json", "examples.json")
    )
    assert chr(0x2014) not in text and chr(0x2013) not in text
    for word in ("tax", "exempt", "final duty", "will cost", "replay", r"\d+\.\d+\.\d+\.\d+"):
        assert not re.search(rf"\b{word}\b", text, re.IGNORECASE), word
