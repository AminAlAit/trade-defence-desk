"""Tests for the states of a measure over time (B-07), each on real acts.

Every act number, date and quote below was read from the act itself on 2026-12-02:

Each act enters into force the day after it is published, unless it says otherwise.

| act | what | applies from |
|---|---|---|
| 2020/1080 | solar glass, anti-dumping, after an expiry review | 24 Jul 2020 (publ. 23.7.2020) |
| notice 52025XC04011 | expiry review of those measures starts | 22 Jul 2025 |
| 2026/2314 | repeals the solar glass anti-dumping duty | 22 Oct 2026 (published 21.10.2026) |
| 2023/1776 | melamine, anti-dumping | 16 Sep 2023 (published 15.9.2023) |
| 2025/325 | amends 2023/1776 | 20 Feb 2025 (published 19.2.2025) |
| 2025/45 | mobile access equipment, anti-dumping | 10 Jan 2025 (published 9.1.2025) |
| 2025/266 | corrects 2025/45 | 10 Jan 2025 (stated in its Article 2) |
| 2024/2754 | battery electric vehicles, countervailing | 30 Oct 2024 (publ. 29.10.2024) |
| decision 2026/328 | accepts an undertaking under 2024/2754 | 11 Feb 2026 (publ. 10.2.2026) |

The download fields of each Act (sha256, bytes, time) are filler: the ledger does not read
them. None of these acts is in the sealed exam.
"""

from datetime import date, datetime

import pytest

from trade_defence_desk.contracts.lane_b import Act
from trade_defence_desk.ledger import EVENT_OF_TYPE, Ledger, LedgerError, target_of

CN = "the People's Republic of China"


def make_act(celex: str, act_type: str, applies: date, title: str) -> Act:
    return Act(
        celex=celex,
        kind="regulation",
        title=title,
        act_type=act_type,
        type_confidence="high",
        date_document=applies,
        applicable_from=applies,
        source_url=f"http://publications.europa.eu/resource/celex/{celex}",
        sha256="0" * 64,
        bytes=1,
        fetched_at=datetime(2026, 12, 2),
    )


def payload(product: str) -> dict:
    return {"origin_countries": ["CN"], "product_text": {"value": product}}


# Both fields green, as the verifier would mark them (the ledger uses only checked facts).
CHECKED = {"origin_countries": "checked_by_program", "product_text": "quote_found"}


SOLAR = make_act(
    "32020R1080",
    "definitive_expiry_review",
    date(2020, 7, 24),
    "Commission Implementing Regulation (EU) 2020/1080 of 22 July 2020 imposing a definitive "
    f"anti-dumping duty on imports of solar glass originating in {CN}",
)
MELAMINE = make_act(
    "32023R1776",
    "definitive_expiry_review",
    date(2023, 9, 16),
    "Commission Implementing Regulation (EU) 2023/1776 of 14 September 2023 imposing a "
    f"definitive anti-dumping duty on imports of melamine originating in {CN}",
)
MOBILE = make_act(
    "32025R0045",
    "definitive",
    date(2025, 1, 10),
    "Commission Implementing Regulation (EU) 2025/45 of 8 January 2025 imposing a definitive "
    "anti-dumping duty and definitively collecting the provisional duty imposed on imports of "
    f"mobile access equipment originating in {CN}",
)
BEV = make_act(
    "32024R2754",
    "definitive",
    date(2024, 10, 30),
    "Commission Implementing Regulation (EU) 2024/2754 of 29 October 2024 imposing a definitive "
    "countervailing duty on imports of new battery electric vehicles designed for the transport "
    f"of persons originating in {CN}",
)

REPEAL_QUOTE = "are hereby repealed and the proceeding concerning these imports is terminated"
REVIEW_QUOTE = (
    "Notice of initiation of an expiry review of the anti-dumping measures applicable to "
    "imports of solar glass originating in the People’s Republic of China"
)


@pytest.fixture
def ledger() -> Ledger:
    return Ledger.build(
        [
            (SOLAR, payload("solar glass"), CHECKED),
            (MELAMINE, payload("melamine"), CHECKED),
            (MOBILE, payload("mobile access equipment"), CHECKED),
            (BEV, payload("new battery electric vehicles"), CHECKED),
        ]
    )


@pytest.fixture
def solar(ledger) -> Ledger:
    """Solar glass: the review starts on 22 Jul 2025, the repeal applies from 22 Oct 2026."""
    ledger.add_event(
        "52025XC04011", "review_started", "32020R1080", date(2025, 7, 22), REVIEW_QUOTE
    )
    ledger.add_event("32026R2314", "repealed", "32020R1080", date(2026, 10, 22), REPEAL_QUOTE)
    return ledger


# ------------------------------------------------------------------ review and repeal


@pytest.mark.parametrize(
    ("day", "status", "applies"),
    [
        (date(2020, 7, 23), None, False),  # the day before the measure applies
        (date(2024, 1, 1), "in_force", True),
        (date(2025, 7, 21), "in_force", True),  # the day before the review starts
        (date(2025, 7, 22), "under_review", True),
        # Five years after 24 Jul 2020 a definitive duty is expected to end. The review is
        # open, so the measure stays in force (rule 3).
        (date(2025, 7, 25), "under_review", True),
        (date(2026, 10, 21), "under_review", True),  # the last day before the repeal
        (date(2026, 10, 22), "repealed", False),
        (date(2027, 1, 1), "repealed", False),
    ],
)
def test_solar_glass_on_every_date(solar, day, status, applies):
    assert solar.status_on("m-32020R1080", day) == status
    assert solar.applies_on("m-32020R1080", day) is applies


def test_repeal_states_the_end_and_needs_no_person(solar):
    m = solar.measure("m-32020R1080")
    assert m.status == "repealed"
    assert m.valid_to == date(2026, 10, 21) and m.valid_to_basis == "stated"
    assert m.has_open_event and not m.needs_review


def test_events_keep_their_order_and_quotes(solar):
    events = solar.events_of("m-32020R1080")
    assert [(e.celex, e.event_type) for e in events] == [
        ("52025XC04011", "review_started"),
        ("32026R2314", "repealed"),
    ]
    assert events[1].quote == REPEAL_QUOTE


# ------------------------------------------------------------------ for a person (rule 5)


def test_amendment_marks_the_melamine_measure_for_a_person(ledger):
    title = (
        "Commission Implementing Regulation (EU) 2025/325 of 18 February 2025 amending "
        "Implementing Regulation (EU) 2023/1776 imposing a definitive anti-dumping duty on "
        f"imports of melamine originating in {CN}"
    )
    target = target_of(title)
    assert target == "32023R1776"
    event = ledger.add_event(
        "32025R0325",
        EVENT_OF_TYPE["amendment"],
        target,
        date(2025, 2, 20),
        "A definitive anti-dumping duty is imposed on imports of melamine currently falling "
        "under CN code 2933 61 00",
    )
    m = ledger.measure("m-32023R1776")
    assert event.needs_review and m.needs_review and m.has_open_event
    assert ledger.status_on("m-32023R1776", date(2025, 3, 1)) == "in_force"  # shown, not applied


def test_correction_marks_the_mobile_access_measure_for_a_person(ledger):
    title = (
        "Commission Implementing Regulation (EU) 2025/266 of 11 February 2025 correcting "
        "Implementing Regulation (EU) 2025/45 imposing a definitive anti-dumping duty"
    )
    ledger.add_event(
        "32025R0266",
        EVENT_OF_TYPE["correction"],
        target_of(title),
        date(2025, 1, 10),
        "In Implementing Regulation (EU) 2025/45, the text set out in the Annex to this "
        "Regulation is added as the Annex.",
    )
    assert ledger.measure("m-32025R0045").needs_review


def test_undertaking_marks_the_vehicle_measure_for_a_person(ledger):
    ledger.add_event(
        "32026D0328",
        EVENT_OF_TYPE["undertaking"],
        "32024R2754",
        date(2026, 2, 11),
        "The undertaking offered by the company listed below together with its related "
        "importer SEAT S.A.",
    )
    m = ledger.measure("m-32024R2754")
    assert m.kind == "CVD" and m.needs_review and m.has_open_event
    assert ledger.events_of("m-32024R2754")[0].event_type == "undertaking_accepted"


def test_suspension_and_reinstatement_on_their_dates(ledger):
    # [INVENTED] events: we hold no real suspension act. The measure (2024/2754) is real.
    ledger.add_event("SUSPENSION-INVENTED", "suspended", "32024R2754", date(2026, 3, 1), "x")
    ledger.add_event("REINSTATE-INVENTED", "reinstated", "32024R2754", date(2026, 9, 1), "y")
    assert ledger.status_on("m-32024R2754", date(2026, 2, 28)) == "in_force"
    assert ledger.status_on("m-32024R2754", date(2026, 3, 1)) == "suspended"
    assert ledger.status_on("m-32024R2754", date(2026, 9, 1)) == "in_force"
    assert ledger.measure("m-32024R2754").needs_review


# ------------------------------------------------------------------ rules and refusals


def test_no_end_date_is_ever_computed(ledger):
    # Six years after the melamine measure began, with no repeal or expiry stated: still
    # in force, no valid_to (rule 1).
    assert ledger.status_on("m-32023R1776", date(2029, 9, 16)) == "in_force"
    assert all(c.measure.valid_to is None for c in ledger.cards.values())


def test_an_event_for_a_measure_we_do_not_hold_is_refused(ledger):
    with pytest.raises(LedgerError, match="no measure from 32015R1394"):
        ledger.add_event("32026R9999", "amended", "32015R1394", date(2026, 1, 1), "q")


def test_the_same_event_twice_is_refused(solar):
    with pytest.raises(LedgerError, match="already"):
        solar.add_event("32026R2314", "repealed", "32020R1080", date(2026, 10, 22), REPEAL_QUOTE)


def test_an_undated_event_goes_to_a_person(ledger):
    event = ledger.add_event("52025XC04011", "review_started", "32020R1080", None, REVIEW_QUOTE)
    assert event.needs_review and ledger.measure("m-32020R1080").needs_review


def test_the_repeal_title_names_no_act_so_the_target_comes_from_the_extraction():
    title = (
        "Commission Implementing Regulation (EU) 2026/2314 of 19 October 2026 repealing "
        f"definitive anti-dumping duty on imports of solar glass originating in {CN}"
    )
    assert target_of(title) is None


def test_registration_and_stages_keep_their_states():
    # The registration act of example 01 (2025/2409), real, applies from 3 Dec 2025.
    reg = make_act(
        "32025R2409", "registration", date(2025, 12, 3), "registration of imports of PET Spunbond"
    )
    ledger = Ledger.build([(reg, payload("PET Spunbond"), CHECKED)])
    assert ledger.status_on("m-32025R2409", date(2025, 12, 2)) is None
    assert ledger.status_on("m-32025R2409", date(2026, 1, 1)) == "registered_only"
