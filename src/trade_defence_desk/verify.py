"""
The verifier (A-04): Python checks every answer of the model against the act's own words.

Two checks per model field (docs/examples/03_THE_MODEL_AND_THE_QUOTE_GATE.md):
1. Is the quote word for word in the paragraph it points at?
2. Is the value inside that quote?
Both sides are compared after cleaning (normalise.for_quote): spaces, curly quotes, a
space before a comma, and "39,8" against "39.8". The value check ignores upper and lower
case. Product codes and act numbers must also look like one.
A product code must also be in the official list of the act's own year, or of the year
before (B-08, cn_codes.py). When we have no list for that year, only its shape is checked.

The duty rows are compared the other way round: the parser read them, the model read
them a second time. Agreement is "checked_by_program"; any difference is "failed" and
goes to a person. Neither side wins silently (AI rule 2).
"""

from __future__ import annotations

import re
from decimal import Decimal

from trade_defence_desk import cn_codes
from trade_defence_desk.contracts.lane_a import (
    ActExtraction,
    ActSection,
    DutyRow,
    FieldCheck,
    FieldStatus,
)
from trade_defence_desk.extract import PARTS
from trade_defence_desk.normalise import for_quote, name_key

CN_CODE = re.compile(r"^(ex )?\d{4}( \d{2}){0,3}$")
ACT_NUMBER = re.compile(r"^\d{4}/\d{1,4}$")
SHAPES = {"cn_codes": CN_CODE, "previous_act": ACT_NUMBER}


def field_check(
    extraction_id: str,
    path: str,
    status: FieldStatus,
    detail: str = "",
    quote: str | None = None,
    section_id: str | None = None,
) -> FieldCheck:
    return FieldCheck(
        check_id=f"{extraction_id}:{path}",
        extraction_id=extraction_id,
        field_path=path,
        status=status,
        quote=quote,
        section_id=section_id,
        detail=detail,
    )


def _quoted_fields(extraction: ActExtraction) -> list[tuple[str, dict]]:
    """
    Every quoted value the model gave, with its field path, like "cn_codes[1]".
    """
    payload = extraction.model_dump(
        include={
            "stage",
            "origins",
            "product_text",
            "cn_codes",
            "applies_from_rule",
            "previous_act",
            "conditions",
        }
    )
    found = []
    for name, value in payload.items():
        if isinstance(value, list):
            found += [(f"{name}[{i}]", item) for i, item in enumerate(value)]
        elif name == "conditions" and value:
            found += [
                (f"conditions.{key}", item) for key, item in value.items() if isinstance(item, dict)
            ]
        elif value:
            found.append((name, value))
    return found


def quote_gate(extraction: ActExtraction, sections: list[ActSection]) -> list[FieldCheck]:
    """
    One check per quoted model field: "quote_found" or "not_verified", with the reason.
    """
    by_id = {s.section_id: s for s in sections if s.kind in PARTS}
    year = cn_codes.year_of(extraction.celex)
    checks = []
    for path, item in _quoted_fields(extraction):
        value, quote, section_id = item["value"], item["quote"], item["section_id"]
        section = by_id.get(section_id)
        shape = SHAPES.get(path.split("[")[0])
        if not for_quote(value) or not for_quote(quote):
            detail = "the value or its quote is empty"
        elif section is None:
            detail = f"the quote points at {section_id}, which the model was not given"
        elif for_quote(quote) not in for_quote(section.text):
            detail = f"the quote is not word for word in {section_id}"
        elif for_quote(value).lower() not in for_quote(quote).lower():
            detail = "the value is not inside its quote"
        elif shape and not shape.match(for_quote(value)):
            detail = f"{value!r} does not look like a {path.split('[')[0]} value"
        elif path.startswith("cn_codes[") and cn_codes.in_use(value, year) is False:
            detail = f"{value!r} is not in the CN {year} list, nor in CN {year - 1}"
        else:
            detail = ""
        status = "not_verified" if detail else "quote_found"
        place = section_id if section else None
        checks.append(field_check(extraction.extraction_id, path, status, detail, quote, place))
    required = extraction.conditions and extraction.conditions.invoice_declaration_required
    if required and extraction.conditions and not extraction.conditions.invoice_declaration:
        detail = "an invoice declaration is required, but without its quote"
        path = "conditions.invoice_declaration_required"
        checks.append(field_check(extraction.extraction_id, path, "not_verified", detail))
    return checks


def same_names(a: list[str], b: list[str]) -> bool:
    """
    The same names, as written: case, spaces, quote marks, a final dot and "the" aside.
    """
    return sorted(map(name_key, a)) == sorted(map(name_key, b))


def _rate(row: DutyRow) -> Decimal | str:
    return row.rate_pct if row.rate_pct is not None else for_quote(row.rate_text)


def _key(row: DutyRow) -> str:
    """
    Which row is which: the code, and the country when an act names several (8999 repeats).
    """
    code = row.taric_additional_code or row.category
    return f"{code} ({row.origin_country})" if row.origin_country else code


def compare_rows(
    extraction_id: str, parser_rows: list[DutyRow], model_rows: list[DutyRow]
) -> list[FieldCheck]:
    """
    The parser's rows checked against the model's. One check per rate and per name list,
    and one for every row only the model reads.
    """
    model_by_key: dict[str, list[DutyRow]] = {}
    for row in model_rows:
        model_by_key.setdefault(_key(row), []).append(row)

    checks = []

    def check(path: str, ok: bool, detail: str) -> None:
        status = "checked_by_program" if ok else "failed"
        checks.append(field_check(extraction_id, path, status, "" if ok else detail))

    for i, row in enumerate(parser_rows):
        key = _key(row)
        twins = model_by_key.pop(key, [])
        if row.needs_review:
            detail = "the rate is not a plain percentage; a person reads it"
            checks.append(
                field_check(extraction_id, f"duty_rows[{i}].rate_pct", "not_verified", detail)
            )
        elif len(twins) != 1:
            check(f"duty_rows[{i}].rate_pct", False, f"the model reads {len(twins)} rows for {key}")
        else:
            model_rate = _rate(twins[0])
            check(
                f"duty_rows[{i}].rate_pct",
                model_rate == _rate(row),
                f"parser {row.rate_text}; the model's reading, not verified: {twins[0].rate_text}",
            )
        if len(twins) == 1:
            names, model_names = row.names, twins[0].names
            # "all other imports" has no company; the model sometimes writes that label there
            if row.category == "residual" and not names:
                model_names = []
            agree = same_names(names, model_names)
            check(f"duty_rows[{i}].names", agree, f"parser {names}, model {model_names}")

    for key in model_by_key:
        detail = f"the model reads a row for {key} that the parser does not"
        check(f"duty_rows[{key}]", False, detail)
    return checks


def to_person(checks: list[FieldCheck]) -> list[FieldCheck]:
    """
    The checks a person must look at: not verified, or parser and model disagree.
    """
    return [c for c in checks if c.amber]
