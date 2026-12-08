"""
C-13: the row check. The good rows come through as the frozen PurchaseLine, every bad row is
listed with a reason, and nothing is repaired by guessing.
"""

from decimal import Decimal
from pathlib import Path

import pytest

from trade_defence_desk.contracts.lane_c import PurchaseLine
from trade_defence_desk.importer.csv_upload import parse_importer_csv

ROOT = Path(__file__).resolve().parents[1]
EXAMPLE = ROOT / "docs" / "examples" / "bergmann_purchase_lines.csv"
SYNTHETIC = ROOT / "data" / "synthetic"


def _example() -> str:
    return EXAMPLE.read_text(encoding="utf-8")


def _with_row(row: str, header: str | None = None) -> str:
    head = header or _example().splitlines()[0]
    return f"{head}\n{row}\n"


GOOD = (
    'L99,"Root-barrier fleece",56031480,5603148070,"Hubei Unibon Non-Woven Co., Ltd.",CN,'
    '"Hubei Unibon Non-Woven Co., Ltd.",CN,CN,yes,400000,36000,FOB'
)


def test_the_nine_example_lines_all_import():
    report = parse_importer_csv(_example(), "bergmann")
    assert [line.line_id for line in report.lines] == [f"L0{i}" for i in range(1, 10)]
    assert all(isinstance(line, PurchaseLine) for line in report.lines)
    assert report.rejected_rows == []
    assert report.summary() == "9 of 9 rows imported, 0 left out, 4 warnings"


def test_codes_stay_text_and_money_is_decimal():
    line = parse_importer_csv(_example(), "bergmann").lines[0]
    assert line.cn_code == "56031480"
    assert line.taric_code == "5603148070"
    assert line.annual_customs_value_eur == Decimal("400000")
    assert line.invoice_declaration_present is True


def test_lines_without_a_code_get_a_warning_not_a_block():
    report = parse_importer_csv(_example(), "bergmann")
    assert {p.line_id for p in report.warnings} == {"L05", "L06", "L07", "L08"}
    assert all(p.column == "cn_code" for p in report.warnings)


@pytest.mark.parametrize(
    ("change", "column", "words"),
    [
        ((",yes,", ",maybe,"), "invoice_declaration_present", "yes or no"),
        ((",400000,", ',"400.000,00",'), "annual_customs_value_eur", "plain number"),
        ((",CN,CN,yes", ",China,CN,yes"), "origin", "two-letter"),
        ((",56031480,", ",5603148,"), "cn_code", "8 digits"),
        ((",5603148070,", ",5603139070,"), "taric_code", "does not start"),
        ((",36000,", ",500000,"), "in_transit_value_eur", "larger than"),
        (('"Root-barrier fleece"', '""'), "description", "is empty"),
    ],
)
def test_a_bad_cell_is_refused_with_its_reason(change, column, words):
    report = parse_importer_csv(_with_row(GOOD.replace(*change, 1)), "bergmann")
    assert report.lines == []
    (problem,) = [p for p in report.problems if p.blocking]
    assert (problem.row, problem.line_id, problem.column) == (2, "L99", column)
    assert words in problem.reason


def test_spaces_in_codes_are_fine():
    report = parse_importer_csv(_with_row(GOOD.replace(",56031480,", ",5603 14 80,")), "x")
    assert report.lines[0].cn_code == "56031480"


def test_one_bad_row_never_stops_the_good_ones():
    lines = _example().splitlines()
    bad = lines[1].replace(",yes,", ",maybe,")
    text = "\n".join([lines[0], bad, *lines[2:]])
    report = parse_importer_csv(text, "bergmann")
    assert len(report.lines) == 8
    assert report.rejected_rows == [2]


def test_duplicate_line_id_keeps_the_first():
    lines = _example().splitlines()
    report = parse_importer_csv("\n".join([lines[0], lines[1], lines[1]]), "bergmann")
    assert [line.line_id for line in report.lines] == ["L01"]
    assert "already used in row 2" in report.problems[-1].reason


def test_missing_columns_stop_everything():
    report = parse_importer_csv("line_id,description\nL01,x\n", "bergmann")
    assert report.lines == []
    assert report.problems[0].row == 1 and "producer_name" in report.problems[0].reason


def test_unknown_columns_are_a_warning():
    head = _example().splitlines()[0] + ",colour"
    report = parse_importer_csv(_with_row(GOOD + ",green", head), "bergmann")
    assert len(report.lines) == 1
    assert report.problems[0].row == 1 and "colour" in report.problems[0].reason
    assert report.problems[0].blocking is False


def test_too_many_cells_is_refused():
    report = parse_importer_csv(_with_row(GOOD + ",extra"), "bergmann")
    assert report.lines == [] and "more cells" in report.problems[0].reason


def test_excel_semicolons_and_byte_order_mark():
    head = "\ufeff" + _example().splitlines()[0].replace(",", ";")
    row = (
        'L99;"Root-barrier fleece";56031480;5603148070;"Hubei Unibon Non-Woven Co., Ltd.";CN;'
        '"Hubei Unibon Non-Woven Co., Ltd.";CN;CN;yes;400000;36000;FOB'
    )
    report = parse_importer_csv(f"{head}\n{row}\n", "bergmann")
    assert report.lines[0].supplier_name == "Hubei Unibon Non-Woven Co., Ltd."


def test_blank_lines_are_not_rows():
    report = parse_importer_csv(_example() + "\n\n", "bergmann")
    assert report.rows_read == 9


def test_problem_table_is_plain_dicts_in_row_order():
    lines = _example().splitlines()
    text = "\n".join([lines[0], lines[5], lines[1].replace(",yes,", ",maybe,")])
    table = parse_importer_csv(text, "bergmann").problem_table()
    assert [r["row"] for r in table] == [2, 3]
    assert set(table[0]) == {"row", "line_id", "column", "reason", "blocking"}


@pytest.mark.parametrize(("importer", "rows"), [("bergmann", 30), ("muster_import", 25)])
def test_lane_b_synthetic_importers(importer, rows):
    path = SYNTHETIC / importer / "purchase_lines.csv"
    if not path.exists():
        pytest.skip("the synthetic importers (#85) are not in this checkout")
    report = parse_importer_csv(path.read_text(encoding="utf-8"), importer)
    assert len(report.lines) == rows
    assert report.rejected_rows == []
