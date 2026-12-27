"""
Property tests for the text helpers: for_quote, to_decimal, country_code and the CN code
format checks. Inputs are built here; nothing reads data/.
"""

from __future__ import annotations

import re
from decimal import Decimal

import pytest
from hypothesis import given
from hypothesis import strategies as st

from trade_defence_desk import cn_codes
from trade_defence_desk.countries import CODES, country_code
from trade_defence_desk.normalise import for_quote, number_of, to_decimal

CURLY = "‘’“”"
SPACE_CHARS = " \t\n    "

# Text made of the characters for_quote cares about, so the rules are hit often.
quote_text = st.text(
    alphabet=st.sampled_from(list("ab39,.;:)(%'\"") + list(CURLY) + list(SPACE_CHARS)),
    max_size=40,
)


# ---------------------------------------------------------------- for_quote


@given(quote_text)
def test_for_quote_is_idempotent(text):
    once = for_quote(text)
    assert for_quote(once) == once


@given(quote_text)
def test_for_quote_spaces_are_single_and_plain(text):
    out = for_quote(text)
    assert out == out.strip()
    assert "  " not in out
    assert all(c == " " or not c.isspace() for c in out)


@given(quote_text)
def test_for_quote_straightens_curly_quotes(text):
    assert not set(for_quote(text)) & set(CURLY)


@given(quote_text)
def test_for_quote_no_space_before_punctuation(text):
    assert not re.search(r" [,.;:)]", for_quote(text))


@given(quote_text)
def test_for_quote_no_decimal_comma_left(text):
    assert not re.search(r"\d,\d", for_quote(text))


@given(st.text(alphabet=st.characters(categories=["Lu", "Ll"]), min_size=1, max_size=20))
def test_for_quote_keeps_case(word):
    assert for_quote(word) == word


# ---------------------------------------------------------------- to_decimal


@given(
    st.integers(min_value=0, max_value=10**6),
    st.text(alphabet="0123456789", min_size=1, max_size=4),
    st.sampled_from(["", " ", "%", " %", " %"]),
)
def test_to_decimal_reads_a_decimal_comma_exactly(whole, fraction, tail):
    got = to_decimal(f"{whole},{fraction}{tail}")
    assert isinstance(got, Decimal)
    assert got == Decimal(f"{whole}.{fraction}")
    # exact, so the digits written are the digits kept (a float would lose "39,8")
    assert str(got) == f"{whole}.{fraction}"


# ---------------------------------------------------------------- country_code


def _variants(name: str):
    yield name
    yield name.upper()
    yield name.lower()
    yield f"  {name}  "
    yield name.replace(" ", "  ")
    yield f"{name}."
    yield f"the {name}"
    yield f"The {name}."
    yield name.replace("'", "’")
    yield name.replace("'", "`")


@pytest.mark.parametrize(
    ("code", "name"), [(code, name) for code, names in CODES.items() for name in names]
)
def test_country_code_ignores_case_spaces_quotes_dot_and_the(code, name):
    for variant in _variants(name):
        assert country_code(variant) == code, variant


@given(st.text(alphabet="xqz ", max_size=12))
def test_country_code_is_none_for_unknown_names(name):
    assert country_code(name) is None


# ---------------------------------------------------------------- cn_codes


eight_digits = st.text(alphabet="0123456789", min_size=8, max_size=8)


def _written(code: str, style: int) -> str:
    """
    One code, written in one of the ways acts write it.
    """
    spaced = f"{code[:4]} {code[4:6]} {code[6:]}"
    return [
        code,
        spaced,
        f"ex {spaced}",
        f"{code[:4]}.{code[4:6]}.{code[6:]}",
        f" {spaced} ",
    ][style]


@given(eight_digits, st.integers(min_value=0, max_value=4))
def test_digits_drops_every_non_digit(code, style):
    assert cn_codes.digits(_written(code, style)) == code


@given(eight_digits, st.integers(min_value=0, max_value=4), st.sets(eight_digits, max_size=5))
def test_known_tolerates_format(code, style, others):
    written = _written(code, style)
    assert cn_codes.known(written, frozenset(others | {code}))
    assert cn_codes.known(written, frozenset(others)) == (code in others)


@given(eight_digits, st.integers(min_value=1, max_value=7))
def test_known_heading_needs_a_code_under_it(code, length):
    heading = code[:length]
    assert cn_codes.known(heading, frozenset({code}))
    other = ("1" if code[0] == "0" else "0") + code[1:]
    assert not cn_codes.known(heading, frozenset({other}))


@given(eight_digits, st.text(alphabet="0123456789", min_size=1, max_size=2))
def test_known_taric_code_uses_its_first_eight_digits(code, extra):
    assert cn_codes.known(code + extra, frozenset({code}))


@given(st.text(alphabet="ex .", max_size=6), st.sets(eight_digits, max_size=3))
def test_known_is_false_without_digits(code, codes):
    assert not cn_codes.known(code, frozenset(codes))


# ---------------------------------------------------------------- findings


@pytest.mark.xfail(
    strict=True,
    raises=ValueError,
    reason="FINDING: number_of('²') raises ValueError; its docstring promises None "
    "for anything that is not a number or a Roman numeral (str.isdigit is true for "
    "superscripts, int() is not)",
)
def test_number_of_superscript_digit_gives_none():
    assert number_of("²") is None
