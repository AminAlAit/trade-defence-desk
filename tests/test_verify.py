"""
The verifier on 2026/2393: the recorded model answer, and the planted errors of example 03.
"""

import json
from pathlib import Path

from trade_defence_desk import cn_codes
from trade_defence_desk.extract import to_extraction
from trade_defence_desk.normalise import load_sample, normalise, to_decimal
from trade_defence_desk.parse_tables import parse_duty_rows
from trade_defence_desk.verify import compare_rows, quote_gate, same_names, to_person

RECORDED = Path(__file__).parent / "fixtures" / "model_answers" / "32026R2393.json"
SECTIONS = normalise(load_sample("32026R2393"), "32026R2393")
PARSER_ROWS = parse_duty_rows(load_sample("32026R2393"))


def answer() -> dict:
    return json.loads(RECORDED.read_text(encoding="utf-8"))


def gate(change: dict | None = None) -> dict[str, tuple[str, str]]:
    """Run the quote gate on the recorded answer, with some fields replaced."""
    recorded = answer()
    recorded["reading"].update(change or {})
    checks = quote_gate(to_extraction(recorded), SECTIONS)
    return {c.field_path: (c.status, c.detail) for c in checks}


def test_every_quoted_field_gets_a_status():
    statuses = gate()
    assert statuses["stage"] == ("quote_found", "")
    assert statuses["cn_codes[1]"] == ("quote_found", "")
    assert {"origins[0]", "applies_from_rule", "previous_act"} <= set(statuses)


def test_a_swapped_act_number_is_not_verified():
    quote = "under Commission Implementing Regulation (EU) 2026/1063"
    previous = {"value": "2026/1036", "quote": quote, "section_id": "art_2.1"}
    assert gate({"previous_act": previous})["previous_act"] == (
        "not_verified",
        "the value is not inside its quote",
    )


def test_a_stitched_quote_is_not_verified():
    quote = "of a thickness exceeding 0,5 mm but not exceeding 1,8 mm and coated"
    product = {"value": "not exceeding 1,8 mm", "quote": quote, "section_id": "art_1.1"}
    status, detail = gate({"product_text": product})["product_text"]
    assert (status, detail) == ("not_verified", "the quote is not word for word in art_1.1")


def test_a_changed_origin_with_the_old_quote_is_not_verified():
    recorded = answer()["reading"]["origins"][0]
    planted = [dict(recorded, value="Republic of Korea")]
    assert gate({"origins": planted})["origins[0]"][0] == "not_verified"


def test_a_shortened_quote_still_passes():
    stage = {"value": "definitive", "quote": "definitive anti-dumping", "section_id": "art_1.1"}
    assert gate({"stage": stage})["stage"] == ("quote_found", "")


def test_a_quote_from_the_recitals_is_not_verified():
    stage = {"value": "definitive", "quote": "definitive", "section_id": "rct_5"}
    assert "was not given" in gate({"stage": stage})["stage"][1]


def test_a_value_that_is_not_a_code():
    cn = [{"value": "5603 14", "quote": "5603 14 20", "section_id": "art_1.1"}]
    assert gate({"cn_codes": cn})["cn_codes[0]"] == ("quote_found", "")
    cn = [{"value": "CN codes", "quote": "CN codes ex 5603 13 90", "section_id": "art_1.1"}]
    assert gate({"cn_codes": cn})["cn_codes[0]"][0] == "not_verified"


CN_1_1 = [{"value": "5603 14 20", "quote": "5603 14 20", "section_id": "art_1.1"}]


def test_a_code_missing_from_the_list_of_its_year_goes_to_a_person(monkeypatch):
    seen = []
    monkeypatch.setattr(cn_codes, "load", lambda year: seen.append(year) or {"56031390"})
    assert gate({"cn_codes": CN_1_1})["cn_codes[0]"] == (
        "not_verified",
        "'5603 14 20' is not in the CN 2026 list, nor in CN 2025",
    )
    assert seen == [2026, 2025]


def test_a_code_of_the_year_before_still_passes(monkeypatch):
    # 2026/99 of 15 January 2026 names "ex 2842 90 80", a code of CN 2025 only
    lists = {2026: {"56031390"}, 2025: {"56031420"}}
    monkeypatch.setattr(cn_codes, "load", lists.get)
    assert gate({"cn_codes": CN_1_1})["cn_codes[0]"] == ("quote_found", "")


def test_without_a_list_for_the_year_only_the_shape_is_checked(monkeypatch):
    monkeypatch.setattr(cn_codes, "load", lambda year: None)
    assert gate({"cn_codes": CN_1_1})["cn_codes[0]"] == ("quote_found", "")


def rows(**changes) -> dict[str, tuple[str, str]]:
    model = to_extraction(answer()).duty_rows
    for code, update in changes.items():
        i = next(i for i, r in enumerate(model) if r.taric_additional_code == code)
        model[i] = model[i].model_copy(update=update) if update else None
    checks = compare_rows("x", PARSER_ROWS, [r for r in model if r is not None])
    return {f"{c.field_path} {c.detail}".strip(): c.status for c in checks}


def test_the_recorded_model_agrees_on_every_rate():
    statuses = rows()
    rates = {k: v for k, v in statuses.items() if k.endswith("rate_pct")}
    assert len(rates) == 8 and set(rates.values()) == {"checked_by_program"}


def test_a_grouped_cell_read_as_one_name_goes_to_a_person():
    # the recorded answer has only one of the two names of 88CC
    failed = [k for k, v in rows().items() if v == "failed"]
    assert len(failed) == 1 and failed[0].startswith("duty_rows[1].names")


def test_a_planted_rate_is_caught():
    from decimal import Decimal

    statuses = rows(**{"88CB": {"rate_pct": Decimal("38.9"), "rate_text": "38,9"}})
    key = "duty_rows[0].rate_pct parser 39,8; the model's reading, not verified: 38,9"
    assert statuses[key] == "failed"


def test_a_row_only_one_side_reads_is_caught():
    statuses = rows(**{"88CH": None})
    assert statuses["duty_rows[6].rate_pct the model reads 0 rows for 88CH"] == "failed"
    extra = compare_rows("x", PARSER_ROWS[:-1], to_extraction(answer()).duty_rows)
    assert "the model reads a row for 8999 that the parser does not" in [c.detail for c in extra]
    assert len({c.check_id for c in extra}) == len(extra)


def test_names_compared_as_written_give_or_take_a_dot():
    assert same_names(["Hubei Bushi Nonwovens Co., Ltd."], ["hubei bushi nonwovens co., ltd"])
    assert same_names(["The Foo Co", "Bar Co"], ["Bar Co", "Foo Co"])
    assert not same_names(["Hubei Bushi Nonwovens"], ["Hubei Bushi Nonwoven"])
    assert not same_names(["Foo Co", "Bar Co"], ["Foo Co", "Foo Co"])


def test_a_swapped_name_with_the_right_count_goes_to_a_person():
    swapped = rows(**{"88CB": {"names": ["Hubei Unibon Paper Co Ltd"]}})
    failed = [k for k, v in swapped.items() if v == "failed" and k.startswith("duty_rows[0]")]
    assert failed == [
        "duty_rows[0].names parser ['Hubei Unibon nonwovens Co Ltd'], "
        + "model ['Hubei Unibon Paper Co Ltd']"
    ]
    model = to_extraction(answer()).duty_rows
    model[0] = model[0].model_copy(update={"names": ["Hubei Unibon Paper Co Ltd"]})
    checks = compare_rows("x", PARSER_ROWS, model)
    assert "x:duty_rows[0].names" in [c.check_id for c in to_person(checks)]


def test_an_empty_value_is_not_verified():
    stage = {"value": "", "quote": "definitive", "section_id": "art_1.1"}
    assert gate({"stage": stage})["stage"] == ("not_verified", "the value or its quote is empty")
    stage = {"value": " ", "quote": " ", "section_id": "art_1.1"}
    assert gate({"stage": stage})["stage"][0] == "not_verified"


def test_the_same_code_for_two_countries_is_two_rows():
    def fallback(country, rate):
        update = {"origin_country": country, "rate_text": rate, "rate_pct": to_decimal(rate)}
        return PARSER_ROWS[-1].model_copy(update=update)

    parser = [fallback("CN", "48,1"), fallback("VN", "30,0")]
    model = [fallback("VN", "30,0"), fallback("CN", "48,1")]
    assert {c.status for c in compare_rows("x", parser, model)} == {"checked_by_program"}
    model = [fallback("VN", "48,1"), fallback("CN", "30,0")]  # the rates swapped
    assert "failed" in {c.status for c in compare_rows("x", parser, model)}


def test_a_label_on_the_all_other_imports_row_is_not_a_name():
    label = ["All other imports originating in the People\u2019s Republic of China"]
    statuses = rows(**{"8999": {"names": label}})
    names = {k: v for k, v in statuses.items() if k.startswith("duty_rows[7].names")}
    assert list(names.values()) == ["checked_by_program"]
