"""Tests for the synthetic importer (B-09).

The two Article 1 texts are real, from acts 2026/2393 and 2025/0081 (cut short). The
measures in the generator tests are small made-up ones, so the tests do not need the
stored acts or the exam key.
"""

import csv
import re

import pytest

from trade_defence_desk import synthetic_importer as si
from trade_defence_desk.synthetic_importer import (
    Measure,
    generate,
    invented_names,
    origin_countries,
    product_codes,
    short_product,
)

PET = (
    "HAS ADOPTED THIS REGULATION: Article 1 1. A definitive anti-dumping duty is imposed on "
    "imports of certain non-woven needle-punched sheets of polyester filaments, whether or not "
    "reinforced by glass fibres, currently falling under CN codes ex 5603 13 90 , 5603 14 20 "
    "and ex 5603 14 80 (TARIC codes 5603 13 90 70 and 5603 14 80 70) and originating in the "
    "People’s Republic of China.. 2. The rates of the definitive anti-dumping duty"
)
TIN = (
    "HAS ADOPTED THIS REGULATION: Article 1 1. A provisional anti-dumping duty is imposed on "
    "imports of tin mill flat-rolled products, of iron or non-alloy steel, currently falling "
    "under CN codes 7210 11 00 , 7210 12 , ex 7210 70 , 7210 90 40 , ex 7210 90 80 (TARIC "
    "codes 7210 70 10 15, 7210 90 80 20) and originating in the People's Republic of China. "
    "2. The rates"
)


# ------------------------------------------------------------------ reading the acts


def test_product_codes_of_the_pet_act():
    assert product_codes(PET) == [
        ("56031390", "5603139070", True),
        ("56031420", None, False),
        ("56031480", "5603148070", True),
    ]


def test_six_digit_codes_are_skipped_not_guessed():
    codes = product_codes(TIN)
    assert [c for c, _, _ in codes] == ["72101100", "72109040", "72109080"]
    assert ("72109080", "7210908020", True) in codes


def test_origin_and_product():
    assert origin_countries(PET) == ["CN"]
    assert short_product(PET) == "non-woven needle-punched sheets of polyester filaments"
    assert short_product(TIN) == "tin mill flat-rolled products"


def test_a_comma_inside_a_chemical_name_does_not_cut_the_product():
    text = "is imposed on imports of 1,4-butanediol, currently falling under CN code"
    assert short_product(text) == "1,4-butanediol"


def test_two_origins_are_both_found():
    text = "and originating in the People's Republic of China and Egypt. 2."
    assert origin_countries(text) == ["CN", "EG"]


# ------------------------------------------------------------------ the generator

MEASURES = [
    Measure(
        "32026R2393",
        "PET spunbond",
        ["CN"],
        [("56031390", "5603139070", True), ("56031420", None, False)],
        ["Hubei Unibon Non-Woven Co., Ltd.", "Jiangyin Huasicheng Nonwoven Co., Ltd."],
    ),
    Measure(
        "32025R0081",
        "tin mill flat-rolled products",
        ["CN"],
        [("72101100", None, False), ("72109080", "7210908020", True), ("72107000", None, True)],
        ["Jiangsu Youfu Sheet Technology Co., Ltd.", "Handan Jintai Packing Material Co., Ltd."],
    ),
    # Two countries: the generator must never put these producers on a made line.
    Measure(
        "32026R1203",
        "glass fibre fabrics",
        ["CN", "EG"],
        [("70196100", "7019610081", True)],
        ["Two Country Glass Co., Ltd."],
    ),
]


@pytest.fixture
def lines():
    return generate(MEASURES, 30, seed=1)


def test_the_count_and_the_mix(lines):
    assert 20 <= len(lines) <= 40
    under = [line for line in lines if line.answer["under_act"] == "yes"]
    assert len(under) == 10  # a third
    kinds = {line.answer["kind"] for line in lines}
    assert kinds >= set(si.UNDER_ACT) | set(si.DECOYS) | {"unrelated"}


def test_the_same_seed_gives_the_same_lines():
    first = [line.row for line in generate(MEASURES, 25, seed=7)]
    again = [line.row for line in generate(MEASURES, 25, seed=7)]
    other = [line.row for line in generate(MEASURES, 25, seed=8)]
    assert first == again
    assert first != other


def test_every_line_has_the_fields_the_ticket_asks_for(lines):
    for line in lines:
        row = line.row
        assert re.fullmatch(r"L\d{2}", row["line_id"])
        assert row["producer_name"] and row["origin"] and row["country_of_dispatch"]
        assert row["invoice_declaration_present"] in ("yes", "no")
        assert int(row["annual_customs_value_eur"]) >= 1000
        assert int(row["quantity"]) > 0 and row["quantity_unit"] == "kg"
        assert row["cn_code"] == "" or re.fullmatch(r"\d{8}", row["cn_code"])
        assert row["taric_code"] == "" or row["taric_code"].startswith(row["cn_code"])


def test_lines_under_an_act_use_a_code_that_clearly_falls_under_it(lines):
    by_celex = {m.celex: m for m in MEASURES}
    for line in lines:
        if line.answer["under_act"] != "yes":
            continue
        m = by_celex[line.answer["celex"]]
        cn, taric = line.row["cn_code"], line.row["taric_code"] or None
        assert (cn, taric, False) in m.codes or (cn, taric, True) in m.codes
        assert taric is not None or (cn, None, False) in m.codes  # an ex code needs TARIC
        assert line.row["origin"] in m.origins


def test_kinds_do_what_they_say(lines):
    for line in lines:
        kind, row, answer = line.answer["kind"], line.row, line.answer
        if kind == "hit":
            assert row["producer_name"] == answer["act_name"]
        if kind == "trader":
            assert row["supplier_name"] != row["producer_name"] == answer["act_name"]
        if kind == "dispatched_elsewhere":
            assert row["country_of_dispatch"] != row["origin"]
        if kind == "lookalike":
            assert row["producer_name"] != answer["act_name"]
        if kind == "other_origin":
            assert answer["under_act"] == "no" and row["origin"] not in ("CN", "EG")
        if kind == "ex_code_no_taric":
            assert answer["under_act"] == "unsure" and row["taric_code"] == ""


def test_a_two_country_act_never_gives_a_named_line(lines):
    assert all(line.answer.get("celex") != "32026R1203" for line in lines)


def test_invented_names_are_never_real_names(lines):
    real = {si.clean_key(n) for m in MEASURES for n in m.names}
    for line in lines:
        assert all(si.clean_key(n) not in real for n in invented_names(line))


def test_written_files_have_the_upload_columns(tmp_path, lines):
    si.write(lines, tmp_path)
    with (tmp_path / "purchase_lines.csv").open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        assert reader.fieldnames == si.COLUMNS
        assert len(list(reader)) == len(lines)
    with (tmp_path / "answers.csv").open(encoding="utf-8", newline="") as fh:
        assert csv.DictReader(fh).fieldnames == si.ANSWER_COLUMNS


def test_the_example_lines_come_first_and_unchanged():
    fixed = si.example_lines(si.EXAMPLE_LINES)
    assert [line.row["line_id"] for line in fixed] == [f"L0{i}" for i in range(1, 10)]
    assert fixed[0].row["producer_name"] == "Hubei Unibon Non-Woven Co., Ltd."
    assert all(line.answer["kind"] == "example" for line in fixed)
