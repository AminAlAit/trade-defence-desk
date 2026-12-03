"""Tests for the ledger (B-06), on the real case of docs/examples/01_ONE_CASE_FOUR_DOCUMENTS.md.

The acts, dates, codes, names and rates are real (registration 2025/2409, provisional
2026/1063, definitive 2026/2393). The download fields of the Act (sha256, bytes, time)
are filler: the ledger does not read them.
"""

from datetime import date, datetime
from decimal import Decimal

import pytest

from trade_defence_desk.contracts.lane_b import Act
from trade_defence_desk.ledger import (
    DEFAULT_BASIS,
    Ledger,
    LedgerError,
    build_card,
    celex_of,
    checks_by_path,
)

PRODUCT = "PET Spunbond originating in the People's Republic of China"


def make_act(celex: str, act_type: str, applies: date | None, title: str = "") -> Act:
    return Act(
        celex=celex,
        kind="regulation",
        title=title or f"Commission Implementing Regulation on imports of {PRODUCT}",
        act_type=act_type,
        type_confidence="high",
        date_document=applies or date(2026, 1, 1),
        applicable_from=applies,
        source_url=f"http://publications.europa.eu/resource/celex/{celex}",
        sha256="0" * 64,
        bytes=1,
        fetched_at=datetime(2026, 11, 26),
    )


def q(value: str) -> dict:
    """A Quoted field as it sits in the payload. The ledger reads only the value."""
    return {"value": value, "quote": value, "section_id": "art_1.1"}


def row(code, category, pct, names=()):
    return {
        "taric_additional_code": code,
        "category": category,
        "rate_pct": pct,
        "rate_text": pct,
        "names": list(names),
        "section_id": "art_1.2",
    }


def green(payload: dict) -> dict[str, str]:
    """Every field of the payload checked green, as the verifier would mark it."""
    checks = {"origin_countries": "checked_by_program"}
    for name in ("stage", "product_text", "previous_act"):
        if name in payload:
            checks[name] = "quote_found"
    for i in range(len(payload.get("cn_codes", []))):
        checks[f"cn_codes[{i}]"] = "quote_found"
    for i in range(len(payload.get("duty_rows", []))):
        checks[f"duty_rows[{i}].rate_pct"] = "checked_by_program"
        checks[f"duty_rows[{i}].names"] = "checked_by_program"
    return checks


def card_of(act, payload):
    """build_card with every field green."""
    return build_card(act, payload, "m1", green(payload))


CODES = [
    q("ex 5603 13 90 (TARIC code 5603 13 90 70)"),
    q("5603 14 20"),
    q("ex 5603 14 80 (TARIC code 5603 14 80 70)"),
]
GROUPED = ["Changde Tiandingfeng Nonwovens Co Ltd", "Tiandingfeng Nonwovens Co Ltd"]

REGISTRATION = (
    make_act("32025R2409", "registration", date(2025, 12, 3)),
    {"stage": q("registration"), "origin_countries": ["CN"], "cn_codes": CODES},
)
PROVISIONAL = (
    make_act("32026R1063", "provisional", date(2026, 5, 14)),
    {
        "stage": q("provisional"),
        "origin_countries": ["CN"],
        "cn_codes": CODES,
        "previous_act": q("Implementing Regulation (EU) 2025/2409"),
        "duty_rows": [
            row("88CB", "individual", "45.6", ["Hubei Unibon nonwovens Co Ltd"]),
            row("88CC", "individual", "50.0", GROUPED),
            row(None, "cooperating_not_sampled", "49.4"),
            row("8999", "residual", "50.0"),
        ],
    },
)
DEFINITIVE = (
    make_act("32026R2393", "definitive", date(2026, 10, 31)),
    {
        "stage": q("definitive"),
        "origin_countries": ["CN"],
        "cn_codes": CODES,
        "previous_act": q("Commission Implementing Regulation (EU) 2026/1063"),
        "duty_rows": [
            row("88CB", "individual", "39.8", ["Hubei Unibon nonwovens Co Ltd"]),
            row("88CC", "individual", "48.1", GROUPED),
            row(None, "cooperating_not_sampled", "47.1"),
            row("8999", "residual", "48.1"),
        ],
    },
)

REGISTRATION = (*REGISTRATION, green(REGISTRATION[1]))
PROVISIONAL = (*PROVISIONAL, green(PROVISIONAL[1]))
DEFINITIVE = (*DEFINITIVE, green(DEFINITIVE[1]))


@pytest.fixture
def ledger() -> Ledger:
    return Ledger.build([REGISTRATION, PROVISIONAL, DEFINITIVE])


# ------------------------------------------------------------------ dates


@pytest.mark.parametrize(
    ("day", "stage"),
    [
        # The table "What the same line looked like on four dates" in example 01.
        (date(2025, 10, 1), None),
        (date(2026, 1, 1), "registration"),
        (date(2026, 7, 1), "provisional"),
        (date(2026, 11, 2), "definitive"),
    ],
)
def test_the_four_dates_of_example_01(ledger, day, stage):
    found = ledger.stage_on("m-32026R2393", day)
    assert (found.stage if found else None) == stage


@pytest.mark.parametrize(
    ("day", "stage"),
    [
        (date(2025, 12, 2), None),  # the day before registration applies
        (date(2025, 12, 3), "registration"),
        (date(2026, 5, 13), "registration"),  # the last day of registration
        (date(2026, 5, 14), "provisional"),
        (date(2026, 10, 30), "provisional"),
        (date(2026, 10, 31), "definitive"),
    ],
)
def test_each_stage_starts_on_its_day_and_ends_the_day_before_the_next(ledger, day, stage):
    found = ledger.stage_on("m-32025R2409", day)
    assert (found.stage if found else None) == stage


def test_only_one_measure_of_the_chain_applies_on_any_day(ledger):
    for day in (date(2026, 1, 1), date(2026, 5, 14), date(2026, 10, 31), date(2031, 1, 1)):
        assert len(ledger.applying_on(day)) == 1


def test_no_end_date_is_ever_computed(ledger):
    # Rule 1: nothing in the acts states an end date, so no measure stores one.
    assert all(c.measure.valid_to is None for c in ledger.cards.values())
    assert ledger.ends_after("m-32026R2393") is None  # open: "expected to run ..."
    assert ledger.measure("m-32026R2393").valid_to_basis == "expected_5y"
    assert ledger.measure("m-32026R1063").valid_to_basis == "provisional_max"
    assert ledger.ends_after("m-32026R1063") == date(2026, 10, 30)  # worked out, not stored


def test_a_stated_end_date_is_the_last_day_in_force(ledger):
    card = ledger.cards["m-32026R2393"]
    card.measure = card.measure.model_copy(
        update={"valid_to": date(2031, 10, 31), "valid_to_basis": "stated"}
    )
    assert ledger.applies_on("m-32026R2393", date(2031, 10, 31))
    assert not ledger.applies_on("m-32026R2393", date(2031, 11, 1))


# ------------------------------------------------------------------ history


def test_a_measure_shows_its_history_from_any_stage(ledger):
    for measure_id in ("m-32025R2409", "m-32026R1063", "m-32026R2393"):
        chain = ledger.history(measure_id)
        assert [m.stage for m in chain] == ["registration", "provisional", "definitive"]
    chain = ledger.history("m-32026R2393")
    assert [m.status for m in chain] == ["superseded", "superseded", "in_force"]
    assert chain[0].superseded_by == "m-32026R1063"
    assert chain[1].superseded_by == "m-32026R2393"


def test_the_order_of_adding_does_not_matter():
    shuffled = Ledger.build([DEFINITIVE, REGISTRATION, PROVISIONAL])
    assert [m.stage for m in shuffled.history("m-32026R2393")] == [
        "registration",
        "provisional",
        "definitive",
    ]


def test_an_act_cannot_be_added_twice(ledger):
    with pytest.raises(LedgerError, match="already"):
        ledger.add(*DEFINITIVE)


def test_two_acts_replacing_one_measure_go_to_a_person():
    ledger = Ledger.build([REGISTRATION, PROVISIONAL])
    second = make_act("32026R1100", "provisional", date(2026, 6, 1))
    card = ledger.add(second, {**PROVISIONAL[1]}, PROVISIONAL[2])
    assert card.measure.needs_review
    assert ledger.measure("m-32025R2409").superseded_by == "m-32026R1063"


# ------------------------------------------------------------------ one card


def test_registration_is_a_state_with_no_rates():
    act, payload, _checks = REGISTRATION
    card = card_of(act, {**payload, "duty_rows": DEFINITIVE[1]["duty_rows"]})
    assert card.measure.status == "registered_only"
    assert card.rates == [] and card.aliases == []


def test_the_rates_of_the_definitive_act(ledger):
    card = ledger.cards["m-32026R2393"]
    by_code = {r.taric_additional_code: r for r in card.rates}
    assert by_code["88CB"].rate_pct == Decimal("39.8")
    assert by_code["88CC"].rate_pct == Decimal("48.1")
    assert by_code[None].rate_category == "cooperating_not_sampled"
    assert by_code["8999"].rate_category == "residual"
    assert all(r.basis == DEFAULT_BASIS and r.origin_country == "CN" for r in card.rates)
    assert all(r.valid_from == date(2026, 10, 31) for r in card.rates)
    grouped = [a.name for a in card.aliases if a.rate_id == by_code["88CC"].rate_id]
    assert grouped == GROUPED  # a grouped cell gives two names for one row


def test_product_codes_keep_ex_and_taric(ledger):
    products = ledger.cards["m-32025R2409"].products
    assert [(p.cn_code, p.is_ex_code, p.taric_code) for p in products] == [
        ("56031390", True, "5603139070"),
        ("56031420", False, None),
        ("56031480", True, "5603148070"),
    ]


def test_a_model_stage_that_disagrees_with_triage_goes_to_a_person():
    act, payload, _checks = DEFINITIVE
    card = card_of(act, {**payload, "stage": q("provisional")})
    assert card.measure.stage == "definitive"  # triage decides, the model does not
    assert card.measure.needs_review


def test_a_row_without_a_country_in_a_two_country_act_goes_to_a_person():
    act, payload, _checks = DEFINITIVE
    card = card_of(act, {**payload, "origin_countries": ["CN", "VN"]})
    assert all(r.origin_country == "unknown" and r.needs_review for r in card.rates)


def test_a_row_that_names_its_country_keeps_it():
    act, payload, _checks = DEFINITIVE
    rows = [{**r, "origin_country": "VN"} for r in payload["duty_rows"]]
    card = card_of(act, {**payload, "origin_countries": ["CN", "VN"], "duty_rows": rows})
    assert all(r.origin_country == "VN" and not r.needs_review for r in card.rates)


def test_a_rate_that_is_not_a_percentage_goes_to_a_person():
    act, payload, _checks = DEFINITIVE
    odd = {**row("A123", "individual", None), "formula_text": "EUR 12,3 per tonne"}
    card = card_of(act, {**payload, "duty_rows": [odd]})
    assert card.rates[0].needs_review and card.rates[0].rate_pct is None


def test_no_applicable_date_goes_to_a_person():
    _, payload, _checks = DEFINITIVE
    card = card_of(make_act("32026R2393", "definitive", None), payload)
    assert card.measure.valid_from is None and card.measure.needs_review


def test_an_anti_subsidy_title_gives_cvd():
    _, payload, _checks = DEFINITIVE
    act = make_act(
        "32026R0001", "definitive", date(2026, 1, 1), "imposing a definitive countervailing duty"
    )
    assert card_of(act, payload).measure.kind == "CVD"


def test_acts_that_set_no_stage_are_refused():
    _, payload, _checks = DEFINITIVE
    with pytest.raises(LedgerError, match="sets no duty stage"):
        card_of(make_act("32026R0002", "correction", date(2026, 1, 1)), payload)


def test_no_origin_is_refused():
    act, payload, _checks = DEFINITIVE
    with pytest.raises(LedgerError, match="no origin"):
        card_of(act, {**payload, "origin_countries": []})


# ------------------------------------------------------------------ act numbers


@pytest.mark.parametrize(
    ("text", "celex"),
    [
        ("Commission Implementing Regulation (EU) 2026/1063", "32026R1063"),
        ("Regulation (EU) 2025/2409 of 1 December 2025", "32025R2409"),
        ("(EU) 2025/36", "32025R0036"),
        ("32026R2393", "32026R2393"),
        ("the provisional Regulation", None),
    ],
)
def test_celex_of(text, celex):
    assert celex_of(text) == celex


# ------------------------------------------------------------------ only checked facts


def with_status(checks: dict[str, str], path: str, status: str | None) -> dict[str, str]:
    """A copy of the checks with one field set to a status, or removed (None)."""
    changed = {k: v for k, v in checks.items() if k != path}
    if status is not None:
        changed[path] = status
    return changed


def test_unchecked_origin_refuses_the_card():
    act, payload, checks = DEFINITIVE
    for status in ("failed", "not_verified", None):
        with pytest.raises(LedgerError, match="origin countries are not checked"):
            build_card(act, payload, "m1", with_status(checks, "origin_countries", status))


@pytest.mark.parametrize("field", ["rate_pct", "names"])
def test_an_unchecked_rate_or_name_list_is_shown_not_applied(field):
    act, payload, checks = DEFINITIVE
    card = build_card(act, payload, "m1", with_status(checks, f"duty_rows[0].{field}", "failed"))
    assert card.rates[0].needs_review  # 88CB, the row whose check failed
    assert not any(r.needs_review for r in card.rates[1:])
    assert [a.name for a in card.aliases if a.rate_id == card.rates[0].rate_id] == [
        "Hubei Unibon nonwovens Co Ltd"  # the names stay, for matching
    ]


def test_an_unchecked_product_code_is_left_out():
    act, payload, checks = REGISTRATION
    card = build_card(act, payload, "m1", with_status(checks, "cn_codes[1]", "not_verified"))
    assert [p.cn_code for p in card.products] == ["56031390", "56031480"]
    assert card.measure.needs_review


def test_an_unchecked_previous_act_does_not_link_the_chain():
    ledger = Ledger.build([REGISTRATION, PROVISIONAL])
    act, payload, checks = DEFINITIVE
    card = ledger.add(act, payload, with_status(checks, "previous_act", "failed"))
    assert card.measure.needs_review
    assert ledger.measure("m-32026R1063").superseded_by is None  # not replaced
    assert [m.stage for m in ledger.history("m-32026R2393")] == ["definitive"]


def test_an_unchecked_product_text_falls_back_to_the_title():
    act, payload, checks = DEFINITIVE
    payload = {**payload, "product_text": {"value": "a misread product"}}
    card = build_card(act, payload, "m1", {**checks, "product_text": "failed"})
    assert card.measure.product_text == act.title


def test_an_unchecked_stage_is_not_compared():
    act, payload, checks = DEFINITIVE
    payload = {**payload, "stage": q("provisional")}  # disagrees with triage
    card = build_card(act, payload, "m1", with_status(checks, "stage", "not_verified"))
    assert card.measure.stage == "definitive" and not card.measure.needs_review


def test_checks_by_path_reads_the_verifier_rows():
    rows = [
        {"field_path": "origin_countries", "status": "checked_by_program", "detail": ""},
        {"field_path": "duty_rows[0].rate_pct", "status": "failed", "detail": "parser 39,8"},
    ]
    assert checks_by_path(rows) == {
        "origin_countries": "checked_by_program",
        "duty_rows[0].rate_pct": "failed",
    }
