"""Tests for linking notices to measures (B-13), on real notices and acts.

Notice titles and dates are copied from data/acts/index.csv. The measures, read from the
acts on 2026-12-02 and 2026-12-03:

| act | what | applies from |
|---|---|---|
| 2020/1080 | solar glass, anti-dumping | 24 Jul 2020 (publ. 23.7.2020) |
| 2020/1081 | solar glass, countervailing | 24 Jul 2020 (publ. 23.7.2020) |
| 2024/2754 | battery electric vehicles, countervailing | 30 Oct 2024 (publ. 29.10.2024) |

None of these acts is in the sealed exam. The download fields of each Act are filler.
"""

from datetime import date, datetime

import pytest

from trade_defence_desk.contracts.lane_b import Act
from trade_defence_desk.ledger import Ledger
from trade_defence_desk.notices import countries_in, kind_of, link_all, link_notice

PRC = "the People’s Republic of China"


def make_act(celex: str, applies: date, title: str) -> Act:
    return Act(
        celex=celex,
        kind="regulation",
        title=title,
        act_type="definitive_expiry_review",
        type_confidence="high",
        date_document=applies,
        applicable_from=applies,
        source_url=f"http://publications.europa.eu/resource/celex/{celex}",
        sha256="0" * 64,
        bytes=1,
        fetched_at=datetime(2026, 12, 3),
    )


CHECKED = {"origin_countries": "checked_by_program"}
CN = {"origin_countries": ["CN"]}

SOLAR_AD = make_act(
    "32020R1080",
    date(2020, 7, 24),
    "Commission Implementing Regulation (EU) 2020/1080 of 22 July 2020 imposing a definitive "
    f"anti-dumping duty on imports of solar glass originating in {PRC} following an expiry review",
)
SOLAR_CVD = make_act(
    "32020R1081",
    date(2020, 7, 24),
    "Commission Implementing Regulation (EU) 2020/1081 of 22 July 2020 imposing definitive "
    f"countervailing duties on imports of solar glass originating in {PRC} following an expiry "
    "review",
)
BEV = make_act(
    "32024R2754",
    date(2024, 10, 30),
    "Commission Implementing Regulation (EU) 2024/2754 of 29 October 2024 imposing a definitive "
    "countervailing duty on imports of new battery electric vehicles designed for the transport "
    f"of persons originating in {PRC}",
)

# Real notices: (celex, date, type, title).
SOLAR_AD_REVIEW = (
    "52025XC04011",
    date(2025, 7, 22),
    "expiry_review",
    "Notice of initiation of an expiry review of the anti-dumping measures applicable to "
    f"imports of solar glass originating in {PRC}",
)
SOLAR_CVD_REVIEW = (
    "52025XC04010",
    date(2025, 7, 22),
    "expiry_review",
    "Notice of initiation of an expiry review of the anti-subsidy measures applicable to "
    f"imports of solar glass originating in {PRC}",
)
BEV_INTERIM = (
    "52025XC06545",
    date(2025, 12, 4),
    "interim_review",
    "Notice of initiation of a partial interim review of the countervailing measures applicable "
    "to imports of new battery electric vehicles designed for the transport of persons "
    f"originating in {PRC}",
)
SWEETCORN_REVIEW = (
    "52024XC07109",
    date(2024, 11, 29),
    "expiry_review",
    "Notice of initiation of an expiry review of the anti-dumping measures applicable to "
    "imports of certain prepared or preserved sweetcorn in kernels originating in Thailand",
)
IMPENDING = (
    "52025XC00302",
    date(2025, 1, 14),
    "impending_expiry",
    "Notice of the impending expiry of certain anti-dumping measures",
)


@pytest.fixture
def ledger() -> Ledger:
    return Ledger.build([(a, CN, CHECKED) for a in (SOLAR_AD, SOLAR_CVD, BEV)])


def link(ledger, notice):
    celex, day, kind, title = notice
    return link_notice(ledger, celex, title, day, kind)


# ------------------------------------------------------------------ linked


def test_an_expiry_review_links_by_product_country_and_kind(ledger):
    ad = link(ledger, SOLAR_AD_REVIEW)
    cvd = link(ledger, SOLAR_CVD_REVIEW)
    # Same product, same country, same day: only the kind of duty tells them apart.
    assert ad.linked_measure == "m-32020R1080"
    assert cvd.linked_measure == "m-32020R1081"


def test_an_expiry_review_changes_the_status_and_shows_in_the_history(ledger):
    link(ledger, SOLAR_AD_REVIEW)
    assert ledger.status_on("m-32020R1080", date(2025, 7, 21)) == "in_force"
    assert ledger.status_on("m-32020R1080", date(2025, 7, 22)) == "under_review"
    # Rule 3: five years after 24 Jul 2020, still in force while the review runs.
    assert ledger.applies_on("m-32020R1080", date(2025, 7, 25))
    events = ledger.events_of("m-32020R1080")
    assert [(e.celex, e.event_type) for e in events] == [("52025XC04011", "review_started")]
    assert events[0].quote == SOLAR_AD_REVIEW[3]  # the case page shows the notice's title
    # The other kind of duty is untouched.
    assert ledger.status_on("m-32020R1081", date(2025, 7, 22)) == "in_force"


def test_an_interim_review_puts_the_vehicle_measure_under_review(ledger):
    result = link(ledger, BEV_INTERIM)
    assert result.linked_measure == "m-32024R2754"
    assert ledger.status_on("m-32024R2754", date(2025, 12, 4)) == "under_review"


# ------------------------------------------------------------------ not linked


def test_no_measure_for_the_product_and_country(ledger):
    result = link(ledger, SWEETCORN_REVIEW)
    assert result.linked_measure is None
    assert result.reason == "no matching measure found in the acts we read"


def test_impending_expiry_names_no_product(ledger):
    result = link(ledger, IMPENDING)
    assert result.linked_measure is None and "names no product" in result.reason


def test_a_new_investigation_is_not_linked(ledger):
    result = link_notice(
        ledger,
        "52025XC05010",
        "Notice of initiation of an anti-dumping proceeding concerning imports of PET Spunbond "
        f"originating in {PRC}",
        date(2025, 9, 15),
        "initiation",
    )
    assert result.linked_measure is None and "not a notice about a measure" in result.reason


def test_a_notice_before_the_measure_applies_is_not_linked(ledger):
    celex, _, kind, title = BEV_INTERIM
    result = link_notice(ledger, celex, title, date(2024, 10, 29), kind)  # the day before
    assert result.linked_measure is None


def test_two_fitting_measures_go_to_a_person():
    twin = make_act("32020R9999", date(2020, 7, 24), SOLAR_AD.title.replace("2020/1080", "x"))
    ledger = Ledger.build([(a, CN, CHECKED) for a in (SOLAR_AD, twin)])
    result = link(ledger, SOLAR_AD_REVIEW)
    assert result.linked_measure is None and "2 measures fit" in result.reason
    assert ledger.events_of("m-32020R1080") == []


# ------------------------------------------------------------------ helpers


def test_countries_and_kind_from_titles():
    assert countries_in(SOLAR_AD_REVIEW[3]) == {"CN"}
    assert countries_in(SWEETCORN_REVIEW[3]) == {"TH"}
    assert countries_in("imports of x originating in India and Indonesia") == {"IN", "ID"}
    assert kind_of(SOLAR_CVD_REVIEW[3]) == "CVD" and kind_of(BEV_INTERIM[3]) == "CVD"
    assert kind_of(SOLAR_AD_REVIEW[3]) == "AD"


def test_link_all_reads_the_store_oldest_first(ledger, tmp_path):
    notices = [SOLAR_AD_REVIEW, SWEETCORN_REVIEW]
    index = ["celex,kind,title,date_document"] + [
        f'{c},notice,"{t}",{d.isoformat()}' for c, d, _, t in notices
    ]
    triage = ["celex,kind,act_type"] + [f"{c},notice,{k}" for c, _, k, _ in notices]
    (tmp_path / "index.csv").write_text("\n".join(index) + "\n", encoding="utf-8")
    (tmp_path / "triage.csv").write_text("\n".join(triage) + "\n", encoding="utf-8")
    results = link_all(ledger, tmp_path)
    assert [(r.celex, r.linked_measure) for r in results] == [
        ("52024XC07109", None),
        ("52025XC04011", "m-32020R1080"),
    ]
