"""
Acts with several origins, on small made-up tables: each row gets its country, or the act
goes to a person. An act with one origin keeps the country empty, as before.
"""

import pytest

from trade_defence_desk.parse_tables import parse_duty_rows
from trade_defence_desk.store import to_ledger

HEAD = (
    '<html xmlns="http://www.w3.org/1999/xhtml"><body>'
    '<div id="enc_1"><div id="art_1"><p class="oj-ti-art">Article 1</p><div id="001.002">'
    "<p>2. The rates of the definitive anti-dumping duty shall be as follows:</p>"
)
WITH_COUNTRY = ["Country", "Company", "Duty rate (%)", "TARIC additional code"]
COMPANY_ONLY = ["Company", "Duty rate (%)", "TARIC additional code"]
CHINA = '<td rowspan="2">People’s Republic of China</td>'
ANNEX = (
    '<div id="anx_1"><p>ANNEX</p><table class="oj-table"><tbody>'
    "<tr><td>Name</td><td>TARIC additional code</td></tr>"
    "<tr><td>Gamma Co., Ltd.</td><td>A002</td></tr>"
    "</tbody></table></div>"
)


def table(header: list[str], *rows: list[str]) -> str:
    def cell(text: str) -> str:
        return text if text.startswith("<td") else f"<td>{text}</td>"

    lines = [header, *rows]
    body = "".join(f"<tr>{''.join(cell(c) for c in line)}</tr>" for line in lines)
    return f'<table class="oj-table"><tbody>{body}</tbody></table>'


def act(*parts: str, annex: str = "") -> bytes:
    return (HEAD + "".join(parts) + "</div></div></div>" + annex + "</body></html>").encode()


def read(raw: bytes) -> list[tuple]:
    return [(r.origin_country, r.taric_additional_code, r.rate_text) for r in parse_duty_rows(raw)]


def test_a_country_column_spanning_rows():
    raw = act(
        table(
            WITH_COUNTRY,
            [CHINA, "Alpha Co Ltd", "12,5", "A001"],
            ["All other imports", "30,0", "8999"],
            ['<td rowspan="2">Indonesia</td>', "PT Beta", "5,0", "B001"],
            ["All other imports", "15,0", "8999"],
        )
    )
    assert read(raw) == [
        ("CN", "A001", "12,5"),
        ("CN", "8999", "30,0"),
        ("ID", "B001", "5,0"),
        ("ID", "8999", "15,0"),
    ]
    # the company name comes from the company column, not the country column
    assert parse_duty_rows(raw)[0].names == ["Alpha Co Ltd"]


def test_one_table_per_country():
    raw = act(
        "<p>(a) for the product originating in the People’s Republic of China:</p>",
        table(
            COMPANY_ONLY, ["Alpha Co Ltd", "12,5", "A001"], ["All other imports", "30,0", "8999"]
        ),
        "<p>(b) for the product originating in Indonesia:</p>",
        table(COMPANY_ONLY, ["PT Beta", "5,0", "B001"], ["All other imports", "15,0", "8999"]),
    )
    assert read(raw) == [
        ("CN", "A001", "12,5"),
        ("CN", "8999", "30,0"),
        ("ID", "B001", "5,0"),
        ("ID", "8999", "15,0"),
    ]


def test_one_table_per_country_inside_a_list():
    china = table(COMPANY_ONLY, ["All other imports", "30,0", "8999"])
    indonesia = table(COMPANY_ONLY, ["All other imports", "15,0", "8999"])
    raw = act(
        '<table width="100%"><tbody>'
        f"<tr><td>(a)</td><td><p>China:</p>{china}</td></tr>"
        f"<tr><td>(b)</td><td><p>Indonesia:</p>{indonesia}</td></tr>"
        "</tbody></table>"
    )
    assert read(raw) == [("CN", "8999", "30,0"), ("ID", "8999", "15,0")]


def test_annex_rows_take_their_country():
    raw = act(
        table(
            WITH_COUNTRY,
            [CHINA, "Other cooperating companies", "20,0", "See Annex"],
            ["All other imports", "30,0", "8999"],
            ["Indonesia", "All other imports", "15,0", "8999"],
        ),
        annex=ANNEX,
    )
    assert read(raw) == [("CN", "A002", "20,0"), ("CN", "8999", "30,0"), ("ID", "8999", "15,0")]


def test_one_origin_keeps_the_country_empty():
    by_column = act(
        table(
            WITH_COUNTRY,
            [CHINA, "Alpha Co Ltd", "12,5", "A001"],
            ["All other imports", "30,0", "8999"],
        )
    )
    by_line = act(
        "<p>for the product originating in the People’s Republic of China:</p>",
        table(COMPANY_ONLY, ["Alpha Co Ltd", "12,5", "A001"]),
    )
    assert read(by_column) == [(None, "A001", "12,5"), (None, "8999", "30,0")]
    assert read(by_line) == [(None, "A001", "12,5")]


def test_an_unknown_country_stops_the_act():
    with pytest.raises(ValueError, match="not a country we know"):
        parse_duty_rows(act(table(WITH_COUNTRY, ["Atlantis", "Alpha Co Ltd", "12,5", "A001"])))


def test_a_table_without_its_country_stops_the_act():
    raw = act(
        "<p>(a) China:</p>",
        table(COMPANY_ONLY, ["All other imports", "30,0", "8999"]),
        "<p>(b) the other origin:</p>",
        table(COMPANY_ONLY, ["All other imports", "15,0", "8999"]),
        "<p>(c) Indonesia:</p>",
        table(COMPANY_ONLY, ["PT Beta", "5,0", "B001"]),
    )
    with pytest.raises(ValueError, match="some rows have no country"):
        parse_duty_rows(raw)


class TwoOrigins:
    """
    Just the parts of lane B's Measure that to_ledger reads.
    """

    measure_id = "32099R0001"
    origin_countries = ["CN", "ID"]
    valid_from = None


BASIS = "net, free-at-Union-frontier price, before duty"


def test_a_line_naming_two_countries_is_not_guessed():
    raw = act(
        "<p>originating in China and Indonesia:</p>",
        table(COMPANY_ONLY, ["Alpha Co Ltd", "12,5", "A001"]),
        "<p>Indonesia:</p>",
        table(COMPANY_ONLY, ["PT Beta", "5,0", "B001"]),
    )
    rows = parse_duty_rows(raw)
    assert [r.origin_country for r in rows] == [None, None]
    # the ledger then refuses to give both rows the first country
    with pytest.raises(ValueError, match="without its country"):
        to_ledger(TwoOrigins(), rows, BASIS)  # ty: ignore[invalid-argument-type]


def test_two_countries_two_rate_ids():
    raw = act(
        table(
            WITH_COUNTRY,
            ["People’s Republic of China", "All other imports", "30,0", "8999"],
            ["Indonesia", "All other imports", "15,0", "8999"],
        )
    )
    rates, _ = to_ledger(TwoOrigins(), parse_duty_rows(raw), BASIS)  # ty: ignore[invalid-argument-type]
    assert [(r.rate_id, r.origin_country) for r in rates] == [
        ("32099R0001-CN-8999", "CN"),
        ("32099R0001-ID-8999", "ID"),
    ]
