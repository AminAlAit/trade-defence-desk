"""
Property tests for rate_fields, parse_sparql_result and triage. Inputs are built here.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from trade_defence_desk.contracts.lane_a import DutyRow
from trade_defence_desk.ingest import clean_title, parse_sparql_result
from trade_defence_desk.parse_tables import rate_fields
from trade_defence_desk.triage import Triage, triage

ascii_digits = st.text(alphabet="0123456789", min_size=1, max_size=4)
plain_rate = st.builds(
    lambda whole, frac, space, pct: whole + (f",{frac}" if frac else "") + space + pct,
    ascii_digits,
    st.one_of(st.none(), ascii_digits),
    st.sampled_from(["", " "]),
    st.sampled_from(["", "%"]),
)
any_rate = st.one_of(
    plain_rate, st.text(alphabet="0123456789,.% EURkgper()-", min_size=1, max_size=15)
)


# ---------------------------------------------------------------- rate_fields


def _row(fields: dict) -> DutyRow:
    return DutyRow(category="individual", section_id="art_1.2", **fields)


@given(any_rate, st.one_of(st.none(), st.sampled_from(["EUR per kg", "EUR/t"])))
def test_rate_fields_is_a_decimal_or_goes_to_a_person(rate_text, unit):
    fields = rate_fields(rate_text, unit)
    row = _row(fields)  # always a valid row
    if row.rate_pct is None:
        assert row.needs_review
        assert row.formula_text
    else:
        assert isinstance(row.rate_pct, Decimal)
        assert not row.needs_review


@given(plain_rate)
def test_rate_fields_reads_a_plain_percentage(rate_text):
    fields = rate_fields(rate_text)
    number = rate_text.removesuffix("%").removesuffix(" ")
    assert "." not in number  # the strategy writes a decimal comma only
    whole, _, frac = number.partition(",")
    # Built by hand, not with to_decimal, so the two cannot be wrong together.
    expected = Decimal(whole) + (Decimal(int(frac)) / 10 ** len(frac) if frac else 0)
    assert fields["rate_pct"] == expected
    assert fields["rate_text"] == number
    assert not fields.get("needs_review", False)


@given(plain_rate, st.sampled_from(["EUR per kg", "EUR per tonne"]))
def test_rate_fields_never_reads_an_amount_as_a_percentage(rate_text, unit):
    fields = rate_fields(rate_text, unit)
    assert "rate_pct" not in fields
    assert fields["needs_review"] is True


# ---------------------------------------------------------------- parse_sparql_result

celexes = st.from_regex(r"3\d{4}[RD]\d{4}|5\d{4}XC\d{4}", fullmatch=True)
days = st.dates(min_value=date(1990, 1, 1), max_value=date(2030, 12, 31))
rows = st.lists(
    st.tuples(
        celexes,
        st.text(alphabet="ab  \t", max_size=10),
        days,
        st.sampled_from(["", "T00:00:00", "+02:00", "T12:30:00Z"]),
    ),
    max_size=12,
)


def _answer(found):
    return {
        "results": {
            "bindings": [
                {
                    "celex": {"value": celex},
                    "title": {"value": title},
                    "date": {"value": day.isoformat() + tail},
                }
                for celex, title, day, tail in found
            ]
        }
    }


@given(rows)
def test_parse_sparql_result_one_sorted_entry_per_celex_first_row_wins(found):
    docs = parse_sparql_result(_answer(found))
    first = {}
    for celex, title, day, _ in found:
        first.setdefault(celex, (title, day))
    assert [d.celex for d in docs] == sorted(first, key=lambda c: (first[c][1], c))
    assert len({d.celex for d in docs}) == len(docs)
    for doc in docs:
        title, day = first[doc.celex]
        assert doc.date_document == day
        assert doc.title == clean_title(title)
        kind = {"5": "notice"}.get(doc.celex[0]) or {"R": "regulation", "D": "decision"}[
            doc.celex[5]
        ]
        assert doc.kind == kind


# ---------------------------------------------------------------- triage

title_words = st.sampled_from(
    [
        "Commission",
        "Implementing",
        "Regulation",
        "(EU)",
        "2026/2393",
        "of",
        "29",
        "October",
        "2026",
        "imposing",
        "a",
        "definitive",
        "provisional",
        "anti-dumping",
        "duty",
        "amending",
        "correcting",
        "Corrigendum",
        "Notice",
        "initiation",
        "expiry",
        "review",
        "safeguard",
        "measure",
        "following",
        "an",
        "undertaking",
    ]
)
titles = st.lists(title_words, max_size=14)
any_celex = st.one_of(celexes, st.text(max_size=12))
gaps = st.lists(st.sampled_from([" ", "  ", "\t", "\n", " ", " \r\n "]), min_size=30)


@given(any_celex, st.one_of(st.text(max_size=60), titles.map(" ".join)))
def test_triage_is_total_and_deterministic(celex, title):
    got = triage(celex, title)
    assert isinstance(got, Triage)
    assert got == triage(celex, title)


@given(celexes, titles.map(" ".join))
def test_triage_routes_notices_to_the_list_and_low_confidence_to_a_person(celex, title):
    got = triage(celex, title)
    if celex.startswith("5"):
        assert got.route == "list_only"
    else:
        assert got.route in {"full_extraction", "person"}
    if got.confidence == "low":
        assert got.to_person


@given(celexes, titles, gaps)
def test_triage_ignores_whitespace_in_the_title(celex, words, gap_list):
    plain = " ".join(words)
    spaced = gap_list[0] + "".join(w + g for w, g in zip(words, gap_list[1:], strict=False))
    assert triage(celex, spaced) == triage(celex, plain)


@pytest.mark.parametrize(
    ("words", "act_type"),
    [
        ("imposing a definitive anti-dumping duty on imports of x", "definitive"),
        ("imposing a provisional anti-dumping duty on imports of x", "provisional"),
        ("", "other"),
    ],
)
def test_triage_reads_the_title(words, act_type):
    """
    Pins that the title decides the type, so a triage that ignores it cannot pass the
    properties above.
    """
    title = f"Commission Implementing Regulation (EU) 2026/1 {words}".strip() if words else ""
    assert triage("32026R0001", title).act_type == act_type
