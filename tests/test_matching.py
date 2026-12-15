"""
C-04: product code and country matching, on Bergmann's nine lines and act 2026/2393.
Expected answers come from docs/examples/05_IN_SCOPE_OR_NOT.md and 07.
"""

import csv
import json
from datetime import date
from pathlib import Path

import pytest

from trade_defence_desk import cn_codes
from trade_defence_desk.contracts.lane_b import Measure, MeasureProduct
from trade_defence_desk.contracts.lane_c import PurchaseLine
from trade_defence_desk.matching import SCREEN_TEXT, match_all, match_line

ROOT = Path(__file__).resolve().parents[1]
CSV = ROOT / "docs" / "examples" / "bergmann_purchase_lines.csv"
PRODUCTS = ROOT / "tests" / "fixtures" / "lane_c" / "measure_products_32026R2393.json"


def _lines() -> dict[str, PurchaseLine]:
    with CSV.open(encoding="utf-8") as f:
        rows = [{k: v for k, v in r.items() if v != ""} for r in csv.DictReader(f)]
    return {r["line_id"]: PurchaseLine.model_validate(r) for r in rows}


def _products() -> list[MeasureProduct]:
    data = json.loads(PRODUCTS.read_text(encoding="utf-8"))
    return [MeasureProduct.model_validate(p) for p in data["products"]]


FLEECE = Measure(
    measure_id="32026R2393",
    kind="AD",
    stage="definitive",
    product_text="certain non-woven needle-punched sheets of polyester filaments",
    origin_countries=["CN"],
    legal_act_celex="32026R2393",
    valid_from=date(2026, 10, 31),
    status="in_force",
)

# Example 07, all invented: a duty on steel tent pegs from China, extended to goods sent
# from Viet Nam.
PEGS_EXTENDED = Measure(
    measure_id="32026R9901",
    kind="AD",
    stage="definitive",
    product_text="steel tent pegs",
    origin_countries=["VN"],
    liability_basis="consignment",
    extends_measure_id="32020R0001",
    legal_act_celex="32026R9901",
    status="in_force",
    needs_review=True,
)
PEG_PRODUCTS = [MeasureProduct(measure_id="32026R9901", cn_code="73269098", is_ex_code=True)]


@pytest.mark.parametrize(
    ("line_id", "status", "reason", "route"),
    [
        ("L01", "in_scope", "taric_listed", "decided"),
        ("L02", "in_scope", "taric_listed", "decided"),
        ("L03", "unsure", "ex_code_needs_taric", "scope_judge"),
        ("L04", "out_of_scope", "cn_not_listed", "decided"),
        ("L05", "out_of_scope", "country_not_listed", "decided"),
        ("L06", "unsure", "no_product_code", "person"),
        ("L07", "out_of_scope", "country_not_listed", "decided"),
        ("L08", "unsure", "no_product_code", "person"),
        ("L09", "unsure", "ex_code_needs_taric", "scope_judge"),
    ],
)
def test_bergmann_against_2393(line_id, status, reason, route):
    result = match_line(_lines()[line_id], FLEECE, _products())
    assert (result.status, result.reason, result.route) == (status, reason, route)
    assert result.country_tested == "origin"


def test_l01_points_at_the_taric_code_it_matched():
    result = match_line(_lines()["L01"], FLEECE, _products())
    assert result.product is not None
    assert result.product.taric_code == "5603148070"


def test_a_whole_code_decides_without_the_judge():
    line = _lines()["L04"].model_copy(update={"cn_code": "56031420"})
    result = match_line(line, FLEECE, _products())
    assert (result.status, result.reason) == ("in_scope", "cn_listed")


def test_a_different_taric_code_under_an_ex_code_is_out():
    line = _lines()["L01"].model_copy(update={"taric_code": "5603148090"})
    result = match_line(line, FLEECE, _products())
    assert (result.status, result.reason) == ("out_of_scope", "taric_not_listed")


def test_taric_alone_is_enough():
    line = _lines()["L01"].model_copy(update={"cn_code": None})
    assert match_line(line, FLEECE, _products()).reason == "taric_listed"


def test_codes_that_disagree_go_to_a_person():
    line = _lines()["L01"].model_copy(update={"taric_code": "5603139070"})
    result = match_line(line, FLEECE, _products())
    assert (result.status, result.route) == ("unsure", "person")


def test_ex_code_without_any_taric_in_the_act_goes_to_the_judge():
    products = [MeasureProduct(measure_id="32026R2393", cn_code="56031480", is_ex_code=True)]
    line = _lines()["L01"]  # has a TARIC code, but the act names none to compare
    result = match_line(line, FLEECE, products)
    assert (result.reason, result.route) == ("ex_code_without_taric", "scope_judge")


def test_origin_not_dispatch_for_a_normal_measure():
    # Made in China, shipped from Viet Nam: the normal test reads the origin.
    line = _lines()["L01"].model_copy(update={"country_of_dispatch": "VN"})
    assert match_line(line, FLEECE, _products()).status == "in_scope"


def test_extended_measure_sends_l07_to_a_person():
    result = match_line(_lines()["L07"], PEGS_EXTENDED, PEG_PRODUCTS)
    assert (result.status, result.reason, result.route) == ("unsure", "extended_measure", "person")
    assert result.country_tested == "dispatch"


def test_extended_measure_tests_dispatch_not_origin():
    # Declared as made in China but sent from Viet Nam: the extension still applies.
    line = _lines()["L07"].model_copy(update={"origin": "CN", "cn_code": "73269098"})
    assert match_line(line, PEGS_EXTENDED, PEG_PRODUCTS).reason == "extended_measure"


def test_extended_measure_with_a_code_that_clearly_differs_is_out():
    line = _lines()["L07"].model_copy(update={"cn_code": "56031480"})
    result = match_line(line, PEGS_EXTENDED, PEG_PRODUCTS)
    assert (result.status, result.reason) == ("out_of_scope", "cn_not_listed")


def test_products_of_other_measures_are_ignored():
    other = [p.model_copy(update={"measure_id": "32026R2311"}) for p in _products()]
    assert match_line(_lines()["L01"], FLEECE, other).reason == "cn_not_listed"


def test_match_all_is_ordered_and_complete():
    results = match_all(_lines().values(), [PEGS_EXTENDED, FLEECE], _products() + PEG_PRODUCTS)
    assert len(results) == 18
    assert [r.line_id for r in results[:2]] == ["L01", "L01"]
    assert [r.measure_id for r in results[:2]] == ["32026R2393", "32026R9901"]
    hits = {(r.line_id, r.measure_id) for r in results if r.hits}
    assert ("L07", "32026R9901") in hits and ("L04", "32026R2393") not in hits


# ------------------------------------------------------------------ the code list (B-08)

# Act 2026/99 (persulphates, China) names "ex 2842 90 80". CN 2026 split that code into
# 2842 90 20 and 2842 90 70. The two lists below are short copies of the real ones.
PERSULPHATES = FLEECE.model_copy(
    update={"measure_id": "32026R0099", "legal_act_celex": "32026R0099", "product_text": "x"}
)
PERSULPHATE_CODE = MeasureProduct(measure_id="32026R0099", cn_code="28429080", is_ex_code=True)
LISTS = {
    2026: {"28429010", "28429020", "28429070", "56031480"},
    2025: {"28429010", "28429080", "56031480"},
}


@pytest.fixture
def code_lists(monkeypatch):
    monkeypatch.setattr(cn_codes, "load", LISTS.get)


def _persulphate_line(cn: str):
    return _lines()["L04"].model_copy(update={"cn_code": cn, "taric_code": None, "origin": "CN"})


def test_a_code_in_neither_list_goes_to_a_person(code_lists):
    line = _lines()["L04"].model_copy(update={"cn_code": "56031499", "origin": "CN"})
    result = match_line(line, FLEECE, _products(), 2026)
    assert (result.status, result.reason, result.route) == ("unsure", "code_not_in_list", "person")


def test_a_code_of_last_year_is_still_checked_as_usual(code_lists):
    # bought last year, under the code of last year: the act's own code
    result = match_line(_persulphate_line("28429080"), PERSULPHATES, [PERSULPHATE_CODE], 2026)
    assert result.reason == "ex_code_needs_taric" or result.reason == "ex_code_without_taric"


def test_a_line_under_the_new_code_of_a_renumbered_act_code_goes_to_a_person(code_lists):
    result = match_line(_persulphate_line("28429020"), PERSULPHATES, [PERSULPHATE_CODE], 2026)
    assert (result.status, result.reason, result.route) == (
        "unsure",
        "act_code_renumbered",
        "person",
    )
    assert result.product == PERSULPHATE_CODE


def test_without_the_list_the_same_line_is_out_of_scope(code_lists):
    # what the desk said before B-08: a measure in force, missed without a word
    line = _persulphate_line("28429020")
    assert match_line(line, PERSULPHATES, [PERSULPHATE_CODE]).reason == "cn_not_listed"
    assert match_line(line, PERSULPHATES, [PERSULPHATE_CODE], 2019).reason == "cn_not_listed"


def test_an_act_code_still_in_the_list_is_not_renumbered(code_lists):
    # 2842 90 10 is in both lists: a line under it is simply not listed
    line = _persulphate_line("28429010")
    assert match_line(line, PERSULPHATES, [PERSULPHATE_CODE], 2026).reason == "cn_not_listed"


def test_for_an_act_older_than_our_lists_the_line_goes_to_a_person(code_lists):
    # no list holds the act's code: we cannot tell, so a person looks
    old = PERSULPHATES.model_copy(update={"legal_act_celex": "32021R0001"})
    line = _persulphate_line("28429010")
    assert match_line(line, old, [PERSULPHATE_CODE], 2026).reason == "act_code_renumbered"


def test_another_subheading_is_not_renumbered(code_lists):
    line = _lines()["L04"].model_copy(update={"cn_code": "56031480", "origin": "CN"})
    assert match_line(line, PERSULPHATES, [PERSULPHATE_CODE], 2026).reason == "cn_not_listed"


def test_match_all_passes_the_year_on(code_lists):
    results = match_all([_persulphate_line("28429020")], [PERSULPHATES], [PERSULPHATE_CODE], 2026)
    assert [r.reason for r in results] == ["act_code_renumbered"]


def test_screen_text_follows_the_wording_rules():
    for text in SCREEN_TEXT.values():
        assert "exempt" not in text.lower()
        assert "no duty" not in text.lower()
