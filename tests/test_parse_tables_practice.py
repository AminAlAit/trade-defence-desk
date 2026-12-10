"""
Table layouts found in the practice set, on small made-up tables. Each test names the act
that showed the layout.
"""

from decimal import Decimal

import pytest

from trade_defence_desk.countries import country_code
from trade_defence_desk.parse_tables import parse_duty_rows

START = (
    '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
    '<div id="enc_1"><div id="art_1"><p class="oj-ti-art">Article 1</p><div id="001.002">'
    "<p>2. The rates of the definitive anti-dumping duty shall be as follows:</p>"
)
COMPANY = ["Company", "Definitive anti-dumping duty (%)", "TARIC additional code"]
COUNTRY = [
    "Country of origin",
    "Company",
    "Definitive anti-dumping duty (%)",
    "TARIC additional code",
]


def cell(content: str) -> str:
    return content if content.startswith("<td") else f"<td>{content}</td>"


def table(header: list[str], *rows: list[str]) -> str:
    lines = [header, *rows]
    body = "".join(f"<tr>{''.join(cell(c) for c in row)}</tr>" for row in lines)
    return f'<table class="oj-table"><tbody>{body}</tbody></table>'


def act(*tables: str, annex: str = "", text: str = "") -> bytes:
    return (START + text + "".join(tables) + "</div></div></div>" + annex).encode() + (
        b"</body></html>"
    )


def annex(header: list[str], *rows: list[str], number: str = "1") -> str:
    return f'<div id="anx_{number}"><p>ANNEX</p>{table(header, *rows)}</div>'


def test_a_rate_above_100_percent():  # 2025/1151: 131,1 %
    rows = parse_duty_rows(act(table(COMPANY, ["All other imports", "131,1", "8999"])))
    assert rows[0].rate_pct == Decimal("131.1")


def test_one_paragraph_per_name_in_a_grouped_cell():  # 2026/1823
    names = "<td><p>Fujian Eversun Co., Ltd.</p><p>Fujian Jingfeng Co., Ltd.</p></td>"
    rows = parse_duty_rows(act(table(COMPANY, [names, "60,0", "88BB"])))
    assert rows[0].names == ["Fujian Eversun Co., Ltd.", "Fujian Jingfeng Co., Ltd."]


def test_a_company_whose_name_says_company():  # 2026/347
    rows = parse_duty_rows(act(table(COMPANY, ["Sunsweet Public Company Limited", "11,1", "A792"])))
    assert rows[0].category == "individual"


def test_a_row_of_unknown_kind_still_stops_the_act():
    with pytest.raises(ValueError, match="unknown kind of row"):
        parse_duty_rows(act(table(COMPANY, ["Other companies", "11,1", "A792"])))


def test_all_imports_of_a_country_without_companies():  # 2026/801, Mexico
    rows = parse_duty_rows(
        act(
            table(
                COUNTRY,
                ["Korea", "Samnam Petrochemical Co., Ltd.", "6,2", "88BN"],
                ["Mexico", "All imports originating in country concerned", "25,7", "8999"],
            )
        )
    )
    assert [(r.origin_country, r.category) for r in rows] == [
        ("KR", "individual"),
        ("MX", "residual"),
    ]


def test_see_annex_in_brackets():  # 2026/347
    listed = annex(["Name", "TARIC additional code"], ["Alpha Co., Ltd.", "A001"])
    rows = parse_duty_rows(
        act(table(COMPANY, ["Other cooperating companies", "20,0", "(see annex)"]), annex=listed)
    )
    assert [r.taric_additional_code for r in rows] == ["A001"]


def test_an_empty_code_cell_listed_in_the_annex():  # 2025/261
    listed = annex(["Name", "TARIC additional code"], ["Alpha Co., Ltd.", "A001"])
    row = ["Other cooperating companies listed in the Annex", "21,7", ""]
    rows = parse_duty_rows(act(table(COMPANY, row), annex=listed))
    assert [(r.taric_additional_code, r.category) for r in rows] == [
        ("A001", "cooperating_not_sampled")
    ]


def test_an_empty_code_cell_otherwise_stops_the_act():
    with pytest.raises(ValueError, match="not a TARIC additional code"):
        parse_duty_rows(act(table(COMPANY, ["Beta Co., Ltd.", "21,7", ""])))


def test_a_fixed_amount_is_not_a_percentage():  # 2025/4: EUR per kg
    header = ["Company", "Fixed amount of duty (EUR per kg)", "TARIC additional code"]
    rows = parse_duty_rows(act(table(header, ["Beta Co., Ltd.", "0,74", "89CB"])))
    assert rows[0].rate_pct is None
    assert rows[0].needs_review
    assert rows[0].formula_text == "0,74 EUR per kg"


def test_country_short_names_and_a_backtick():  # 2025/1456 PRC, 2025/36 USA, 2025/4
    assert country_code("PRC") == "CN"
    assert country_code("USA") == "US"
    assert country_code("People`s Republic of China") == "CN"


def test_an_empty_country_cell_repeats_the_one_above():  # 2025/1505
    rows = parse_duty_rows(
        act(
            table(
                COUNTRY,
                ["China", "Jiangsu Sanmu Group Co., Ltd.", "17,3", "89LO"],
                ["", "All other imports originating in China", "33,0", "8999"],
                ["Taiwan", "All other imports originating in Taiwan", "11,0", "8999"],
            )
        )
    )
    assert [r.origin_country for r in rows] == ["CN", "CN", "TW"]


def test_an_annex_country_spanning_rows():  # 2025/1342
    listed = annex(
        ["Country", "Name", "TARIC additional code"],
        ['<td rowspan="2">China</td>', "Alpha Co., Ltd.", "A001"],
        ["Beta Co., Ltd.", "A002"],
    )
    rows = parse_duty_rows(
        act(table(COMPANY, ["Other cooperating companies", "28,0", "See Annex"]), annex=listed)
    )
    assert [r.taric_additional_code for r in rows] == ["A001", "A002"]


def test_an_annex_keeps_only_its_row_s_country():
    listed = annex(
        ["Country", "Name", "TARIC additional code"],
        ["China", "Alpha Co., Ltd.", "A001"],
        ["Taiwan", "Gamma Co., Ltd.", "A003"],
    )
    rows = parse_duty_rows(
        act(
            table(
                COUNTRY,
                ["China", "Other cooperating companies", "28,0", "See Annex"],
                ["Taiwan", "All other imports originating in Taiwan", "11,0", "8999"],
            ),
            annex=listed,
        )
    )
    assert [(r.taric_additional_code, r.origin_country) for r in rows] == [
        ("A001", "CN"),
        ("8999", "TW"),
    ]


def test_an_annex_numbered_in_roman():  # 2025/1985: anx_I
    listed = annex(["Name", "TARIC additional code"], ["Alpha Co., Ltd.", "A001"], number="I")
    rows = parse_duty_rows(
        act(table(COMPANY, ["Other cooperating companies", "4,4", "See Annex I"]), annex=listed)
    )
    assert [r.taric_additional_code for r in rows] == ["A001"]


def test_quote_marks_around_a_code():  # 2025/1985, a table quoted in an amendment
    rows = parse_duty_rows(act(table(COMPANY, ["All other imports", "4,5", "C999" + chr(0xFFFD)])))
    assert rows[0].taric_additional_code == "C999"


def test_one_code_with_two_rates_stops_the_act():  # 2025/1985: anti-dumping and countervailing
    first = table(COMPANY, ["Birla Cable Ltd", "2,9", "89CF"])
    second = table(COMPANY, ["Birla Cable Ltd", "5,4", "89CF"])
    with pytest.raises(ValueError, match="two rates"):
        parse_duty_rows(act(first, second))


def test_a_country_wide_rate_written_as_rates():  # 2025/780
    text = (
        "<p>The rates of the provisional anti-dumping duty applicable to the net, "
        "free-at-Union-frontier price, before duty, shall be 62,5 %.</p>"
    )
    rows = parse_duty_rows(act(text=text))
    assert [(r.category, r.rate_text) for r in rows] == [("country_wide", "62,5")]


# Cases from a review on 8 Dec: each one used to give a wrong row, or stopped for no reason.


def test_a_sentence_with_two_rates_is_not_one_country_wide_rate():
    text = (
        "<p>The rates of the definitive anti-dumping duty applicable shall be 10 % for Foo "
        "and 20 % for all others.</p>"
    )
    with pytest.raises(ValueError, match="several rates"):
        parse_duty_rows(act(text=text))


@pytest.mark.parametrize(
    "label",
    [
        "Others",
        "Any other exporter",
        "Remaining exporting producers",
        "Non-sampled exporters",
        "Cooperating exporters not sampled",
        "The other cooperating exporters",
    ],
)
def test_rows_that_stand_for_a_group_stop_the_act(label):
    with pytest.raises(ValueError, match="unknown kind of row"):
        parse_duty_rows(act(table(COMPANY, [label, "11,1", "A792"])))


def test_an_address_line_is_not_a_second_company():
    names = "<td><p>Foo Co., Ltd.</p><p>Street 5, Beijing</p></td>"
    with pytest.raises(ValueError, match="not all company names"):
        parse_duty_rows(act(table(COMPANY, [names, "12,0", "A001"])))


@pytest.mark.parametrize("place", ["Monterrey, Mexico", "Jalisco", "Houston, Texas"])
def test_a_place_that_ends_like_a_company_is_not_one(place):
    names = f"<td><p>Foo Co., Ltd.</p><p>{place}</p></td>"
    with pytest.raises(ValueError, match="not all company names"):
        parse_duty_rows(act(table(COMPANY, [names, "12,0", "A001"])))


def test_a_legal_form_written_with_full_stops():
    names = "<td><p>Acerinox S.A.</p><p>Roldan S.p.A.</p></td>"
    rows = parse_duty_rows(act(table(COMPANY, [names, "12,0", "A001"])))
    assert rows[0].names == ["Acerinox S.A.", "Roldan S.p.A."]


def test_a_footnote_line_is_not_a_name():
    names = "<td><p>Foo Ltd</p><p>(*)</p></td>"
    rows = parse_duty_rows(act(table(COMPANY, [names, "12,0", "A001"])))
    assert rows[0].names == ["Foo Ltd"]


@pytest.mark.parametrize(
    ("header", "unit"),
    [
        ("Duty (euro per tonne)", "euro per tonne"),
        ("Duty (\N{EURO SIGN}/tonne)", "\N{EURO SIGN}/tonne"),
        ("Duty (EUR per 1 000 kg)", "EUR per 1 000 kg"),
    ],
)
def test_amounts_in_other_words_are_not_percentages(header, unit):
    head = ["Company", header, "TARIC additional code"]
    rows = parse_duty_rows(act(table(head, ["Beta Co., Ltd.", "12,5", "A001"])))
    assert (rows[0].rate_pct, rows[0].formula_text) == (None, f"12,5 {unit}")


def test_a_column_with_both_percent_and_an_amount_stops_the_act():
    head = ["Company", "Duty (% / EUR per tonne)", "TARIC additional code"]
    with pytest.raises(ValueError, match="both % and an amount"):
        parse_duty_rows(act(table(head, ["Beta Co., Ltd.", "12", "A001"])))


@pytest.mark.parametrize("which", ["XI", "11"])
def test_annex_eleven(which):
    listed = annex(["Name", "TARIC additional code"], ["Alpha Co., Ltd.", "A001"], number="XI")
    row = ["Other cooperating companies", "4,4", f"See Annex {which}"]
    rows = parse_duty_rows(act(table(COMPANY, row), annex=listed))
    assert [r.taric_additional_code for r in rows] == ["A001"]


def test_the_same_rate_written_two_ways_is_one_rate():
    first = table(COMPANY, ["Birla Cable Ltd", "10,0", "89CF"])
    second = table(COMPANY, ["Birla Cable Ltd", "10", "89CF"])
    assert len(parse_duty_rows(act(first, second))) == 2


def test_a_country_with_a_footnote_marker():
    rows = parse_duty_rows(
        act(
            table(
                COUNTRY,
                ["China (1)", "Alpha Co., Ltd.", "17,3", "89LO"],
                ["Taiwan", "Beta Co., Ltd.", "11,0", "89LQ"],
            )
        )
    )
    assert [r.origin_country for r in rows] == ["CN", "TW"]
