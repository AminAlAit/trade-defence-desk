"""
C-13: read the importer's CSV, check it row by row, and say what is wrong with each bad row.

    report = parse_importer_csv(text, "bergmann")
    report.lines            # the good rows, as the frozen PurchaseLine (contracts/lane_c.py)
    report.problems         # every problem, with row, line_id, column, reason, blocking
    report.problem_table()  # the same, as a list of dicts, for a table on the page

Rules (issue C-13):
- One bad row never stops the good ones. A blocking problem keeps only that row out.
- Nothing is guessed to repair a row. "400.000,00" or "China" are refused with a reason, not
  turned into 400000 or CN.
- A row that is imported but that the desk cannot check alone gets a warning, not a block:
  no product code at all.
- Cells are read as text, never as numbers, so 56031480 never becomes 56031480.0.

Plain Python, no pandas, no database: the same text always gives the same report.
"""

from __future__ import annotations

import csv
import io
import re
from dataclasses import asdict, dataclass, field
from decimal import Decimal, InvalidOperation

from pydantic import ValidationError

from trade_defence_desk.contracts.lane_c import PurchaseLine

REQUIRED = (
    "line_id",
    "description",
    "supplier_name",
    "supplier_country",
    "producer_name",
    "origin",
    "country_of_dispatch",
    "invoice_declaration_present",
    "annual_customs_value_eur",
)
OPTIONAL = (
    "cn_code",
    "taric_code",
    "in_transit_value_eur",
    "incoterm",
    "quantity",
    "quantity_unit",
    "net_weight_kg",
)
KNOWN = REQUIRED + OPTIONAL
MONEY = ("annual_customs_value_eur", "in_transit_value_eur", "quantity", "net_weight_kg")
COUNTRIES = ("supplier_country", "origin", "country_of_dispatch")

_YES = {"yes", "y", "true", "1", "ja", "j"}
_NO = {"no", "n", "false", "0", "nein"}
_PLAIN_NUMBER = re.compile(r"^\d+(\.\d+)?$")
_COUNTRY = re.compile(r"^[A-Z]{2}$")


@dataclass(frozen=True)
class RowProblem:
    row: int  # as a spreadsheet shows it: 1 is the header, 2 the first data row
    line_id: str | None
    column: str | None
    reason: str
    blocking: bool  # True: the row was left out. False: imported, with a warning.


@dataclass
class UploadReport:
    importer: str
    lines: list[PurchaseLine] = field(default_factory=list)
    problems: list[RowProblem] = field(default_factory=list)
    rows_read: int = 0

    @property
    def rejected_rows(self) -> list[int]:
        return sorted({p.row for p in self.problems if p.blocking and p.row > 1})

    @property
    def warnings(self) -> list[RowProblem]:
        return [p for p in self.problems if not p.blocking]

    def problem_table(self) -> list[dict]:
        """One dict per problem, in row order: blocking first within a row."""
        ordered = sorted(self.problems, key=lambda p: (p.row, not p.blocking, p.column or ""))
        return [asdict(p) for p in ordered]

    def summary(self) -> str:
        bad = len(self.rejected_rows)
        return (
            f"{len(self.lines)} of {self.rows_read} rows imported, {bad} left out, "
            f"{len(self.warnings)} warnings"
        )


def _dialect(text: str) -> str:
    """Comma, or semicolon when the header has semicolons and no commas (Excel in Germany)."""
    header = text.split("\n", 1)[0]
    return ";" if ";" in header and "," not in header else ","


def _cell(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    return value or None


def _check_cells(row_no: int, line_id: str | None, row: dict) -> list[RowProblem]:
    """The checks with a clearer message than the contract would give. All are blocking."""
    out: list[RowProblem] = []

    def bad(column: str, reason: str) -> None:
        out.append(RowProblem(row_no, line_id, column, reason, True))

    declared = row.get("invoice_declaration_present")
    if declared is not None:
        low = declared.lower()
        if low in _YES:
            row["invoice_declaration_present"] = True
        elif low in _NO:
            row["invoice_declaration_present"] = False
        else:
            bad("invoice_declaration_present", f"must be yes or no, not {declared!r}")

    for column in MONEY:
        value = row.get(column)
        if value is None:
            continue
        if not _PLAIN_NUMBER.match(value):
            bad(column, f"must be a plain number like 400000 or 1234.50, not {value!r}")
            continue
        try:
            row[column] = Decimal(value)
        except InvalidOperation:  # pragma: no cover - the pattern already refuses these
            bad(column, f"not a number: {value!r}")

    for column in COUNTRIES:
        value = row.get(column)
        if value is not None and not _COUNTRY.match(value):
            bad(column, f"must be a two-letter country code in capitals like CN, not {value!r}")

    for column, size in (("cn_code", 8), ("taric_code", 10)):
        value = row.get(column)
        if value is None:
            continue
        digits = re.sub(r"[\s .]", "", value)
        if not re.fullmatch(rf"\d{{{size}}}", digits):
            bad(column, f"must be {size} digits, not {value!r}")
        else:
            row[column] = digits

    cn, taric = row.get("cn_code"), row.get("taric_code")
    if (
        isinstance(cn, str)
        and isinstance(taric, str)
        and len(cn) == 8
        and len(taric) == 10
        and not taric.startswith(cn)
    ):
        bad("taric_code", f"{taric} does not start with the cn_code {cn}")

    for column in REQUIRED:
        if row.get(column) is None and not any(p.column == column for p in out):
            bad(column, "is empty")

    year, transit = row.get("annual_customs_value_eur"), row.get("in_transit_value_eur")
    if isinstance(year, Decimal) and isinstance(transit, Decimal) and transit > year:
        bad("in_transit_value_eur", "is larger than the whole year's value")
    return out


def parse_importer_csv(text: str, importer_id: str) -> UploadReport:
    """
    Read one importer's CSV. `importer_id` names the importer, for the page and the log.
    """
    report = UploadReport(importer=importer_id)
    text = text.lstrip("﻿")  # Excel's byte order mark
    reader = csv.DictReader(io.StringIO(text), delimiter=_dialect(text))
    header = [h.strip() for h in (reader.fieldnames or [])]
    reader.fieldnames = header

    missing = [c for c in REQUIRED if c not in header]
    if missing:
        reason = "missing columns: " + ", ".join(missing) + ". Nothing was imported."
        report.problems.append(RowProblem(1, None, None, reason, True))
        return report
    unknown = [h for h in header if h and h not in KNOWN]
    if unknown:
        reason = "unknown columns, not read: " + ", ".join(unknown)
        report.problems.append(RowProblem(1, None, None, reason, False))

    seen: dict[str, int] = {}
    for row_no, raw in enumerate(reader, start=2):
        if not any((v or "").strip() for v in raw.values() if isinstance(v, str)):
            continue  # a blank line at the end of a file is not a row
        report.rows_read += 1
        if None in raw:  # more cells than columns
            report.problems.append(
                RowProblem(row_no, _cell(raw.get("line_id")), None, "more cells than columns", True)
            )
            continue
        row = {k: _cell(v) for k, v in raw.items() if k in KNOWN}
        line_id = row.get("line_id")

        if line_id is not None and line_id in seen:
            reason = f"line_id {line_id} is already used in row {seen[line_id]}"
            report.problems.append(RowProblem(row_no, line_id, "line_id", reason, True))
            continue

        problems = _check_cells(row_no, line_id, row)
        if problems:
            report.problems.extend(problems)
            continue

        try:
            line = PurchaseLine.model_validate({k: v for k, v in row.items() if v is not None})
        except ValidationError as exc:
            for err in exc.errors():
                column = ".".join(str(p) for p in err["loc"]) or None
                report.problems.append(RowProblem(row_no, line_id, column, err["msg"], True))
            continue

        seen[line.line_id] = row_no
        report.lines.append(line)
        if line.cn_code is None and line.taric_code is None:
            reason = "no product code: the desk cannot check this line. Add the code."
            report.problems.append(RowProblem(row_no, line.line_id, "cn_code", reason, False))
    return report
