"""
The record of the desk page: which checks ran, and what a new act looks like in the list.
No test here uses the network.
"""

import copy
import dataclasses
import gzip
import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest

from trade_defence_desk import desk_data, desk_feed, free_reads, ingest, stage, stage_reads
from trade_defence_desk.triage import triage

ACTS = Path(__file__).parent / "fixtures" / "stage"
FEED = json.loads(desk_data.FEED.read_text(encoding="utf-8"))
TITLES = {
    "32026R2656": "Commission Implementing Regulation (EU) 2026/2656 of 3 December 2026 imposing a "
    "definitive countervailing duty on imports of certain lightweight thermal paper originating "
    "in the People’s Republic of China",
    "32026R2647": "Commission Implementing Regulation (EU) 2026/2647 of 1 December 2026 making "
    "imports of furfuryl alcohol originating in the People’s Republic of China subject to "
    "registration",
    "32025R1505": "Commission Implementing Regulation (EU) 2025/1505 of 25 July 2025 imposing a "
    "definitive anti-dumping duty and definitively collecting the provisional duty imposed on "
    "imports of epoxy resins originating in the People’s Republic of China, Taiwan, and Thailand "
    "and terminating the investigation on imports of epoxy resins originating in the Republic of "
    "Korea",
    "32026R2756": "Commission Implementing Regulation (EU) 2026/2756 of 16 December 2026 imposing "
    "a definitive anti-dumping duty on imports of certain hot rolled stainless steel sheets and "
    "coils originating in Indonesia, the People’s Republic of China and Taiwan as extended to "
    "imports of certain hot rolled stainless steel sheets and coils consigned from Türkiye, "
    "whether declared as originating in this country or not, following an expiry review",
    "32024R2219": "Commission Implementing Regulation (EU) 2024/2219 of 6 September 2024 "
    "terminating the partial interim review of the anti-dumping measures applicable to imports of "
    "certain pneumatic tyres originating in the People’s Republic of China",
    "32026R1925": "Commission Implementing Regulation (EU) 2026/1925 of 6 August 2026 initiating "
    "an investigation concerning possible circumvention of the anti-dumping measures on imports "
    "of certain open mesh fabrics of glass fibres originating in the People’s Republic of China "
    "by imports of OMF consigned from Kosovo, Moldova, North Macedonia and Serbia, whether "
    "declared as originating in Kosovo, Moldova, North Macedonia and Serbia or not, and making "
    "such imports subject to registration",
}


def raw(celex: str) -> bytes:
    return gzip.decompress((ACTS / f"{celex}.xhtml.gz").read_bytes())


def saved(fetched: stage.Fetched, timeout: float) -> dict:
    return free_reads.saved(fetched.celex)[0]


def no_answer(fetched: stage.Fetched, timeout: float) -> dict:
    raise TimeoutError


def unreached(fetched: stage.Fetched, timeout: float) -> dict:
    raise stage_reads.NotReached("no key")


def client(runs: list[str], found: list[str]) -> httpx.Client:
    """
    GitHub's list of runs, the EU catalogue and the texts of the acts, all from this folder.
    """

    def answer(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        if url.startswith(desk_feed.RUNS):
            ours = [{"run_started_at": r, "event": "schedule"} for r in runs]
            other = {"run_started_at": "2026-12-24T12:00:00Z", "event": "pull_request"}
            return httpx.Response(200, json={"workflow_runs": [*ours, other]})
        if url.startswith(ingest.SPARQL_URL) and b"entry-into-force" in request.content:
            days = {"start": {"value": "2026-12-05"}, "end": {"value": "2031-12-05"}}
            rows = [{"celex": {"value": "32026R2656"}, **days}]
            return httpx.Response(200, json={"results": {"bindings": rows}})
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
        # the case against Korea ended, so Korea has no duty
        (TITLES["32025R1505"], "Epoxy resins", "China, Taiwan and Thailand"),
        (
            TITLES["32026R2756"],
            "Hot rolled stainless steel sheets and coils",
            "China, Indonesia and Taiwan, or shipped from Türkiye",
        ),
        (
            TITLES["32026R1925"],
            "Open mesh fabrics of glass fibres",
            "China, Kosovo, Moldova, North Macedonia and Serbia",
        ),
        (
            "... safeguard measure on imports of certain new hybrid vehicles",
            "New hybrid vehicles",
            "",
        ),
        ("... accepting an undertaking", "Goods not recognised", ""),
    ],
)
def test_goods_and_origins_come_from_the_title(title, goods, origins):
    assert desk_feed.goods_and_origins(title) == (goods, origins)


@pytest.mark.parametrize(
    ("celex", "did"),
    [
        ("32026R2656", "Sets an anti-subsidy duty"),
        ("32026R2647", "Registers imports, sets no rate"),
        ("32026R2756", "Keeps a duty after a review"),
        ("32024R2219", "Ends a review. An older duty can still apply"),
        ("32026R1925", "Opens an investigation and registers imports"),
    ],
)
def test_what_the_eu_did(celex, did):
    sort = triage(celex, TITLES[celex])
    assert desk_feed.what_the_eu_did(sort.act_type, sort.rule, TITLES[celex]) == did


def test_an_act_that_makes_a_provisional_duty_definitive_says_so():
    title = (
        "imposing a definitive countervailing duty and definitively collecting the provisional duty"
    )
    did = desk_feed.what_the_eu_did("definitive", "", title)
    assert did == "Makes the provisional anti-subsidy duty definitive"


def test_a_registration_that_names_a_coming_duty_has_no_rate(monkeypatch):
    """
    The parser finds "duty" in such an act and looks for its rate. That is no fault to report.
    """
    act = stage.read_act("32026R2647", raw("32026R2647"))
    odd = dataclasses.replace(act, refusal="there is a duty but no rate was read")
    monkeypatch.setattr(desk_feed.stage, "read_act", lambda *_: odd)
    result, diary = desk_feed.read_act(act.celex, b"", "registration", saved)
    assert (result["kind"], result["brief"]) == ("reg", "Both found no rate")
    assert "Python found no rate" in diary
    result, _ = desk_feed.read_act(act.celex, b"", "registration", no_answer)
    assert result["kind"] == "person"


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
        ("32026R2656", "definitive", saved, "agree", "28.8% and 70.5%, not checked by a person"),
        ("32026R2647", "registration", saved, "reg", "Both found no rate"),
        ("32026R2650", "definitive", saved, "person", "Two duties in one act"),
        ("32026R2656", "definitive", no_answer, "person", desk_feed.NO_ANSWER),
    ],
)
def test_the_result_of_two_reads(celex, act_type, ask, kind, brief):
    result, diary = desk_feed.read_act(celex, raw(celex), act_type, ask)
    assert (result["kind"], result["brief"]) == (kind, brief)
    assert diary[-1] == ("Marked: needs a person" if kind == "person" else "Python and AI agree")


def test_two_different_reads_go_to_a_person():
    def wrong(fetched, timeout):
        answer = copy.deepcopy(saved(fetched, timeout))
        answer["reading"]["duty_rows"] = answer["reading"]["duty_rows"][:1]
        return answer

    result, _ = desk_feed.read_act("32026R2656", raw("32026R2656"), "definitive", wrong)
    assert result["kind"] == "person" and result["brief"] == "The two results do not match"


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
    assert new["diary"][0] == ["12 Dec, 00:49", "Found by the late check of 11 Dec"]
    assert (new["start"], new["end"]) == ("2026-12-05", "2031-12-05")
    assert new["codes"] == ["ex 4809 90 00", "ex 4811 90 00", "ex 4816 90 00", "ex 4823 90 85"]
    assert new["counts_from"] == "10 May 2026, for registered imports"
    assert new["invoice"] and not new["refund"]
    assert new["table"] == [
        ["Guangdong Guanhao High-Tech Co.", "28.8%", "88FO"],
        ["All other imports", "70.5%", "8999"],
    ]
    desk_data.page(feed)  # the page can show it


def test_an_act_without_an_end_and_an_act_with_two_starts():
    rows = [
        {"celex": {"value": "a"}, "start": {"value": "2026-12-05"}, "end": {"value": "9999-12-31"}},
        {"celex": {"value": "b"}, "start": {"value": "2026-12-15"}, "end": {"value": "2026-12-16"}},
        {"celex": {"value": "b"}, "start": {"value": "2026-12-18"}},
        {"celex": {"value": "c"}},
    ]
    answer = httpx.Response(200, json={"results": {"bindings": rows}})
    with httpx.Client(transport=httpx.MockTransport(lambda _: answer)) as http:
        days = desk_feed.in_force(http, ["a", "b", "c"])
    assert days == {
        "a": {"start": "2026-12-05"},
        "b": {"start": "2026-12-15", "end": "2026-12-16"},
        "c": {},
    }


def test_the_day_the_rates_count_from():
    def article(text):
        return [SimpleNamespace(kind="article", text=text)]

    words = "The rates of the duty shall be as follows, as of 30 September 2020: Company"
    assert desk_feed.counts_from(article(words)) == "30 September 2020"
    assert desk_feed.counts_from(article("It counts as of 30 September 2020.")) == ""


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


def test_an_act_nobody_was_asked_about_keeps_its_tries():
    feed = {"checks": copy.deepcopy(FEED["checks"][:1]), "acts": []}
    with client([], ["32026R2656"]) as http:
        for _ in range(5):
            desk_feed.update(feed, http, unreached)
        [act] = feed["acts"]
        assert act["brief"] == desk_feed.NOT_ASKED and act["tries"] == 0
        assert len(act["diary"]) == 5  # no new line for each try
        desk_feed.update(feed, http, saved)
    assert act["kind"] == "agree" and act["tries"] == 1


def test_the_catalogue_is_asked_for_acts_signed_weeks_ago(monkeypatch):
    """
    Regulation 2025/4 was signed on 17 December and published on 9 January.
    """
    asked = []
    monkeypatch.setattr(ingest, "find_documents", lambda _, a, b: asked.append((a, b)) or [])
    days = ("2026-12-10", "2027-01-30")
    feed = {"checks": [{"day": d, "at": f"{d}T13:00:00Z"} for d in days], "acts": []}
    with client([], []) as http:
        desk_feed.update(feed, http, saved)
    [(start, end)] = asked
    assert (end - start).days >= 40 and end == date(2027, 1, 30)


def test_a_silent_catalogue_is_asked_three_times(monkeypatch):
    pauses, tries = [], []

    def silent(*_):
        tries.append(1)
        if len(tries) < 3:
            raise httpx.ReadTimeout("no answer")
        return []

    monkeypatch.setattr(ingest, "find_documents", silent)
    monkeypatch.setattr(desk_feed.time, "sleep", pauses.append)
    feed = {"checks": copy.deepcopy(FEED["checks"][:1]), "acts": []}
    with client(["2026-12-11T13:00:00Z"], []) as http:
        assert desk_feed.update(feed, http, saved) == "1 new check, 0 new acts"
        assert pauses == [60, 240]
        monkeypatch.setattr(desk_feed, "PAUSES", ())
        tries.clear()
        with pytest.raises(httpx.ReadTimeout):  # the job goes red, and no check is recorded
            desk_feed.update(feed, http, saved)
    assert len(feed["checks"]) == 2


def test_an_act_from_before_the_record_is_not_new():
    feed = {"checks": copy.deepcopy(FEED["checks"][:1]), "acts": []}
    with client([], ["32026R2647"]) as http:
        assert desk_feed.update(feed, http, saved) == "0 new checks, 0 new acts"


def test_the_nightly_program_writes_its_file(monkeypatch, tmp_path):
    path = tmp_path / "feed.json"
    path.write_text(json.dumps({"checks": FEED["checks"][:1], "acts": []}), encoding="utf-8")
    http = client(["2026-12-11T13:00:00Z"], ["32026R2656"])
    monkeypatch.setattr(httpx, "Client", lambda **_: http)
    monkeypatch.setattr(desk_feed.update, "__defaults__", (saved, lambda: None))
    assert desk_feed.main([str(path)]) == 0
    kept = json.loads(path.read_text(encoding="utf-8"))
    assert len(kept["checks"]) == 2 and [a["act"] for a in kept["acts"]] == ["2026/2656"]
    assert [p.name for p in tmp_path.iterdir()] == ["feed.json"]


def test_an_act_without_a_text_and_an_old_act_that_fails_are_reported(monkeypatch, capsys):
    """
    The rest of the update goes on.
    """
    old = {**copy.deepcopy(FEED["acts"][-1]), "brief": desk_feed.NOT_ASKED}
    feed = {"checks": copy.deepcopy(FEED["checks"][:1]), "acts": [old]}

    def broken(*_):
        raise KeyError("celex")

    def no_text(*_):
        raise httpx.ReadTimeout("slow")

    monkeypatch.setattr(desk_feed, "ask_again", broken)
    monkeypatch.setattr(ingest, "download_text", no_text)
    with client(["2026-12-11T13:00:00Z"], ["32026R2656"]) as http:
        assert desk_feed.update(feed, http, saved) == "1 new check, 0 new acts"
    said = capsys.readouterr().out
    assert "::warning::32026R2656 not downloaded: ReadTimeout" in said
    assert f"::warning::{old['celex']} not read again: KeyError" in said


def test_after_a_failed_connection_the_update_stops_asking(monkeypatch):
    asked = []

    def ask(fetched, timeout):
        asked.append(fetched.celex)
        raise stage_reads.NotReached("no network")

    monkeypatch.setattr(desk_feed, "SINCE", date(2026, 12, 1))
    feed = {"checks": copy.deepcopy(FEED["checks"][:1]), "acts": []}
    with client([], ["32026R2656", "32026R2647"]) as http:
        desk_feed.update(feed, http, ask)
    assert len(feed["acts"]) == 2 and len(asked) == 1


def test_a_correction_sends_the_act_to_a_person():
    feed = {"checks": copy.deepcopy(FEED["checks"][:1]), "acts": []}
    with client([], ["32026R2656"]) as http:
        desk_feed.update(feed, http, saved)
    assert feed["acts"][0]["kind"] == "agree"
    with client([], ["32026R2656R(01)", "32026R9999R(01)"]) as http:
        desk_feed.update(feed, http, saved)
        again = copy.deepcopy(feed)
        desk_feed.update(feed, http, saved)
    [act] = feed["acts"]
    assert (act["kind"], act["brief"]) == ("person", desk_feed.CORRECTED)
    assert "3 December 2026" in act["why"] and feed == again
    desk_data.page(feed)


def test_an_act_that_breaks_the_program_is_still_listed(monkeypatch):
    def broken(*_):
        raise ValueError("odd title")

    monkeypatch.setattr(desk_feed, "goods_and_origins", broken)
    feed, saves = {"checks": copy.deepcopy(FEED["checks"][:1]), "acts": []}, []
    with client([], ["32026R2656"]) as http:
        desk_feed.update(feed, http, saved, save=lambda: saves.append(len(feed["acts"])))
    assert feed["acts"][0]["goods"] == "Goods not recognised" and saves[0] == 1
    desk_data.page(feed)


def test_an_impossible_date_in_the_header_is_ignored():
    day = desk_feed.date(2027, 2, 1)
    assert desk_feed.published_on(b"<p>2027/77</p> <p>31.2.2027</p>", "2027/77", day) == day


@pytest.mark.parametrize(
    ("change", "brief"),
    [
        ({"origin_country": "ID"}, desk_feed.SEVERAL),
        ({"rate_pct": None, "needs_review": True}, "Not a plain percentage"),
        ({}, "The two results do not match"),
    ],
)
def test_the_page_gives_the_real_reason(change, brief):
    act = stage.read_act("32026R2656", raw("32026R2656")).act
    rows = desk_feed.demo.check(act, saved(stage.read_act(act.celex, act.raw), 1)).extraction
    first, *others = rows.duty_rows
    assert others
    found, why = desk_feed._no_match([first.model_copy(update=change), *others], "2 lines of rates")
    assert found == brief and why.endswith(".")
