"""
The record of the desk page: which checks ran, and what a new act looks like in the list.
No test here uses the network.
"""

import copy
import gzip
import json
from pathlib import Path

import httpx
import pytest

from trade_defence_desk import desk_data, desk_feed, free_reads, ingest, stage

ACTS = Path(__file__).parent / "fixtures" / "stage"
FEED = json.loads(desk_data.FEED.read_text(encoding="utf-8"))
TITLES = {
    "32026R2656": "Commission Implementing Regulation (EU) 2026/2656 of 3 December 2026 imposing a "
    "definitive countervailing duty on imports of certain lightweight thermal paper originating "
    "in the People’s Republic of China",
    "32026R2647": "Commission Implementing Regulation (EU) 2026/2647 of 1 December 2026 making "
    "imports of furfuryl alcohol originating in the People’s Republic of China subject to "
    "registration",
}


def raw(celex: str) -> bytes:
    return gzip.decompress((ACTS / f"{celex}.xhtml.gz").read_bytes())


def saved(fetched: stage.Fetched, timeout: float) -> dict:
    return free_reads.saved(fetched.celex)[0]


def no_answer(fetched: stage.Fetched, timeout: float) -> dict:
    raise TimeoutError


def client(runs: list[str], found: list[str]) -> httpx.Client:
    """
    GitHub's list of runs, the EU catalogue and the texts of the acts, all from this folder.
    """

    def answer(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith(desk_feed.RUNS):
            return httpx.Response(
                200, json={"workflow_runs": [{"run_started_at": r} for r in runs]}
            )
        if url.startswith(ingest.SPARQL_URL):
            rows = [
                {
                    "celex": {"value": celex},
                    "title": {"value": TITLES.get(celex, "Notice of initiation")},
                    "date": {"value": "2026-12-03"},
                }
                for celex in found
            ]
            return httpx.Response(200, json={"results": {"bindings": rows}})
        return httpx.Response(200, content=raw(url.split("/")[-1]))

    return httpx.Client(transport=httpx.MockTransport(answer))


@pytest.mark.parametrize(
    ("started", "day"),
    [
        ("2026-12-11T23:49:00Z", "2026-12-11"),
        ("2026-12-15T02:26:00Z", "2026-12-14"),  # 20 hours late
        ("2026-12-16T02:30:00Z", "2026-12-15"),
        ("2026-12-16T17:27:00Z", "2026-12-16"),
    ],
)
def test_a_late_run_counts_for_the_day_it_was_planned_for(started, day):
    assert desk_feed.planned_day(started) == day


@pytest.mark.parametrize(
    ("title", "goods", "origins"),
    [
        (TITLES["32026R2656"], "Lightweight thermal paper", "China"),
        (TITLES["32026R2647"], "Furfuryl alcohol", "China"),
        (
            "... duty on imports of certain hot rolled stainless steel sheets and coils "
            "originating in Indonesia, the People’s Republic of China and Taiwan as extended to",
            "Hot rolled stainless steel sheets and coils",
            "China, Indonesia and Taiwan",
        ),
        ("... accepting an undertaking", "An act without a product in its title", ""),
    ],
)
def test_goods_and_origins_come_from_the_title(title, goods, origins):
    assert desk_feed.goods_and_origins(title) == (goods, origins)


def test_rates_in_short():
    assert desk_feed.plain_rate("28,8" + chr(0xA0) + "%") == "28.8%"
    assert desk_feed.plain_rate("0 %") == "0%"
    assert desk_feed.plain_rate("1 536 euros per tonne") == "1 536 euros per tonne"
    assert desk_feed.rates_in_short(["15.8%"]) == "15.8%"
    assert desk_feed.rates_in_short(["28.8%", "70.5%", "70.5%"]) == "28.8% and 70.5%"
    assert desk_feed.rates_in_short(["102.4%", "9.5%", "75.2%"]) == "9.5% to 102.4%"


@pytest.mark.parametrize(
    ("celex", "act_type", "ask", "kind", "brief"),
    [
        ("32026R2656", "definitive", saved, "agree", "28.8% and 70.5%, not yet checked"),
        ("32026R2647", "registration", saved, "reg", "Both found no rate"),
        ("32026R2650", "definitive", saved, "person", "Two duties in one act"),
        ("32026R2656", "definitive", no_answer, "person", desk_feed.NO_ANSWER),
    ],
)
def test_the_result_of_two_reads(celex, act_type, ask, kind, brief):
    result, diary = desk_feed.read_act(celex, raw(celex), act_type, ask)
    assert (result["kind"], result["brief"]) == (kind, brief)
    assert diary[-1] == ("Marked: needs a person" if kind == "person" else "Both reads agree")


def test_two_different_reads_go_to_a_person():
    def wrong(fetched, timeout):
        answer = copy.deepcopy(saved(fetched, timeout))
        answer["reading"]["duty_rows"] = answer["reading"]["duty_rows"][:1]
        return answer

    result, _ = desk_feed.read_act("32026R2656", raw("32026R2656"), "definitive", wrong)
    assert result["kind"] == "person" and result["brief"] == "The two reads do not match"


def test_an_update_adds_the_new_checks_and_acts_once():
    feed = {
        "checks": copy.deepcopy(FEED["checks"][:1]),
        "acts": [a for a in copy.deepcopy(FEED["acts"]) if a["act"] == "2026/2650"],
    }
    runs = ["2026-12-10T13:15:00Z", "2026-12-11T23:49:00Z", "2026-12-12T22:35:00Z"]
    found = ["32026R2656", "32026R2650", "52026XC06543", "32026R0074R(01)"]
    with client(runs, found) as http:
        assert desk_feed.update(feed, http, saved) == "2 new checks, 1 new act"
        assert desk_feed.update(feed, http, saved) == "0 new checks, 0 new acts"
    assert [c["day"] for c in feed["checks"]] == ["2026-12-10", "2026-12-11", "2026-12-12"]
    new = feed["acts"][0]
    assert new["act"] == "2026/2656" and new["published"] == "2026-12-04"
    assert new["did"] == "Sets an anti-subsidy duty"
    assert new["diary"][0] == ["12 Dec, 00:49", "Found and downloaded"]
    desk_data.page(feed)  # the page can show it


def test_an_act_newer_than_the_last_check_waits_for_the_next_one():
    feed = {"checks": [{"day": "2026-12-03", "at": "2026-12-04T02:30:00Z"}], "acts": []}
    with client([], ["32026R2656"]) as http:
        assert desk_feed.update(feed, http, saved) == "0 new checks, 0 new acts"
    with client(["2026-12-04T14:00:00Z"], ["32026R2656"]) as http:
        assert desk_feed.update(feed, http, saved) == "1 new check, 1 new act"
    assert feed["acts"][0]["found"] == feed["acts"][0]["published"] == "2026-12-04"


def test_an_act_without_an_ai_answer_is_read_again():
    feed = {"checks": copy.deepcopy(FEED["checks"][:1]), "acts": []}
    with client([], ["32026R2656"]) as http:
        desk_feed.update(feed, http, no_answer)
        assert feed["acts"][0]["brief"] == desk_feed.NO_ANSWER
        desk_feed.update(feed, http, saved)
    assert feed["acts"][0]["kind"] == "agree" and feed["acts"][0]["tries"] == 2
