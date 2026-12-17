"""
The demo's parts from lanes B and C. Each part uses the teammate's own code when it is in
this checkout, and a plain stand-in when it is not. The page always says which one ran.

| Part | Real code | Stand-in |
|---|---|---|
| purchase lines (B-09) | data/synthetic/bergmann/ | the lines of docs/examples |
| row check (C-13) | importer.csv_upload | the PurchaseLine contract, row by row |
| product check (C-04) | matching.match_line | the same rules, in short |
| name matcher (B-10) | name_matcher.Matcher | exact names only; a person decides the rest |

A stand-in never decides more than the real part would: when in doubt, it asks a person.
A real part that crashes falls back to its stand-in, and the page says so.
"""

from __future__ import annotations

import csv
import io
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from pydantic import ValidationError
from rapidfuzz import fuzz

from trade_defence_desk.contracts.lane_a import ActSection
from trade_defence_desk.contracts.lane_b import Measure
from trade_defence_desk.contracts.lane_c import PurchaseLine
from trade_defence_desk.drafts import cn_codes
from trade_defence_desk.normalise import name_key

REPO = Path(__file__).resolve().parents[2]
SYNTHETIC = REPO / "data" / "synthetic" / "bergmann" / "purchase_lines.csv"
EXAMPLE = REPO / "docs" / "examples" / "bergmann_purchase_lines.csv"
CLOSE = 80  # a stand-in score from here up asks a person; it never accepts alone


@dataclass(frozen=True)
class Source:
    """
    Who made a step: a teammate's code, or the stand-in, and why the stand-in ran.
    """

    step: str
    by: str
    real: bool


@dataclass(frozen=True)
class RowProblem:
    row: int  # 2 is the first data row, as a spreadsheet shows it
    line_id: str | None
    reason: str


@dataclass(frozen=True)
class Scope:
    status: str  # in_scope, out_of_scope or unsure
    reason: str
    text: str  # what the screen says


@dataclass(frozen=True)
class NameMatch:
    name: str | None  # the act's name, or None for no match
    tier: str  # identical, very_likely, uncertain or no_match
    score: float  # 0 to 1


# ------------------------------------------------------------------ purchase lines


def importer_csv() -> tuple[str, Source]:
    """
    The made-up importer Bergmann Outdoor GmbH, as CSV text.
    """
    if SYNTHETIC.exists():
        return SYNTHETIC.read_text(encoding="utf-8"), Source("Purchase lines", "Suma, B-09", True)
    text = EXAMPLE.read_text(encoding="utf-8")
    return text, Source("Purchase lines", "stand-in: the 9 lines of docs/examples", False)


# ------------------------------------------------------------------ row check


def _empty_to_none(row: dict) -> dict:
    out = {}
    for key, value in row.items():
        value = (value or "").strip()
        out[key] = None if value == "" else value
    return out


def _stand_in_rows(text: str) -> tuple[list[PurchaseLine], list[RowProblem]]:
    lines, problems = [], []
    for number, row in enumerate(csv.DictReader(io.StringIO(text)), start=2):
        row = _empty_to_none({k: v for k, v in row.items() if k})
        declared = row.get("invoice_declaration_present")
        if declared in ("yes", "no"):
            row["invoice_declaration_present"] = declared == "yes"
        try:
            lines.append(PurchaseLine.model_validate(row))
        except ValidationError as e:
            first = e.errors()[0]
            where = ".".join(str(p) for p in first["loc"])
            problems.append(RowProblem(number, row.get("line_id"), f"{where}: {first['msg']}"))
    return lines, problems


def check_rows(
    text: str, importer: str = "bergmann"
) -> tuple[list[PurchaseLine], list[RowProblem], Source]:
    """
    The good lines and the wrong rows, with a reason each. One bad row never stops the rest.
    """
    try:
        from trade_defence_desk.importer.csv_upload import (
            parse_importer_csv,
        )
    except ImportError:
        lines, problems = _stand_in_rows(text)
        return lines, problems, Source("Row check", "stand-in: the PurchaseLine contract", False)
    try:
        report = parse_importer_csv(text, importer)
        lines = [PurchaseLine.model_validate(line.model_dump()) for line in report.lines]
        problems = [RowProblem(p.row, p.line_id, p.reason) for p in report.problems if p.blocking]
        return lines, problems, Source("Row check", "Shiar, C-13", True)
    except Exception as e:  # a crash in the real part must not stop the demo
        lines, problems = _stand_in_rows(text)
        why = f"stand-in, C-13 failed: {type(e).__name__}"
        return lines, problems, Source("Row check", why, False)


# ------------------------------------------------------------------ product check

# Shiar's screen texts (matching.py, C-04), for the stand-in to say the same thing.
SCREEN = {
    "taric_listed": "The act names this TARIC code.",
    "cn_listed": "The act names this product code.",
    "taric_not_listed": "The act covers only part of this code, and your TARIC code is not "
    "the part it names. No matching measure found in the acts we read.",
    "cn_not_listed": "No matching measure found in the acts we read for this product code.",
    "country_not_listed": "This act does not list the country tested for this line. "
    "No matching measure found in the acts we read for it.",
    "ex_code_needs_taric": "The act covers only part of this code. Your line has the 8-digit "
    "code only, so the description decides.",
    "ex_code_without_taric": "The act covers only part of this code and names no TARIC code, "
    "so the description decides.",
    "codes_disagree": "The TARIC code and the CN code on this line do not belong together. "
    "Please check the line.",
    "no_product_code": "This line has no product code, so the desk cannot check it. "
    "Add the code to have it checked.",
}
STATUS = {
    "taric_listed": "in_scope",
    "cn_listed": "in_scope",
    "taric_not_listed": "out_of_scope",
    "cn_not_listed": "out_of_scope",
    "country_not_listed": "out_of_scope",
}


def products(sections: list[ActSection]) -> list[dict]:
    """
    The act's product codes, read by Python from Article 1(1): digits only.
    """
    article = next((s.text for s in sections if s.section_id == "art_1.1"), "")
    return [
        {
            "cn": code["code"].replace(" ", ""),
            "ex": code["ex"],
            "taric": code["taric"].replace(" ", "") if code["taric"] else None,
        }
        for code in cn_codes(article)
    ]


def _stand_in_reason(line: PurchaseLine, origins: list[str], codes: list[dict]) -> str:
    if line.origin not in origins:
        return "country_not_listed"
    taric, cn = line.taric_code, line.cn_code or (line.taric_code or "")[:8] or None
    if taric and line.cn_code and not taric.startswith(line.cn_code):
        return "codes_disagree"
    if cn is None:
        return "no_product_code"
    same = [c for c in codes if c["cn"] == cn]
    if not same:
        return "cn_not_listed"
    if any(not c["ex"] for c in same):
        return "cn_listed"
    named = [c for c in same if c["taric"]]
    if taric is not None:
        if any(c["taric"] == taric for c in named):
            return "taric_listed"
        return "taric_not_listed" if named and len(named) == len(same) else "ex_code_without_taric"
    return "ex_code_needs_taric" if named else "ex_code_without_taric"


def _stand_in_scope(origins: list[str], codes: list[dict]) -> Callable[[PurchaseLine], Scope]:
    def scope(line: PurchaseLine) -> Scope:
        reason = _stand_in_reason(line, origins, codes)
        return Scope(STATUS.get(reason, "unsure"), reason, SCREEN[reason])

    return scope


def scope_check(
    celex: str,
    raw: bytes,
    sections: list[ActSection],
    origins: list[str],
    measure: Measure | None = None,
) -> tuple[Callable[[PurchaseLine], Scope], Source]:
    """
    Can the act hit this line at all? Product code and country only, before any name.
    An act that store.py does not know needs its measure built by hand.
    """
    try:
        codes = products(sections)
    except Exception:  # an odd Article 1(1): every line goes to a person
        codes = []
    stand_in = _stand_in_scope(origins, codes)
    try:
        from trade_defence_desk.contracts.lane_b import MeasureProduct
        from trade_defence_desk.matching import match_line
        from trade_defence_desk.store import build_act, build_measure
    except ImportError:
        return stand_in, Source("Product check", "stand-in: the rules of C-04", False)
    try:
        if measure is None:
            measure = build_measure(build_act(celex, raw, sections), sections)
        measure = measure.model_copy(
            update={"origin_countries": origins or measure.origin_countries}
        )
        items = [
            MeasureProduct(
                measure_id=measure.measure_id,
                cn_code=c["cn"],
                is_ex_code=c["ex"],
                taric_code=c["taric"],
            )
            for c in codes
        ]
    except Exception as e:
        why = f"stand-in, C-04 could not start: {type(e).__name__}"
        return stand_in, Source("Product check", why, False)

    def scope(line: PurchaseLine) -> Scope:
        try:
            found = match_line(line, measure, items, date.today().year)
            return Scope(found.status, found.reason, found.screen_text)
        except Exception:
            return stand_in(line)

    return scope, Source("Product check", "Shiar, C-04", True)


# ------------------------------------------------------------------ name matcher


def _stand_in_best(invoice_name: str, act_names: list[str]) -> NameMatch:
    if not act_names:
        return NameMatch(None, "no_match", 0.0)
    key = name_key(invoice_name)
    for name in act_names:
        if name_key(name) == key:
            return NameMatch(name, "identical", 1.0)
    score, name = max((fuzz.token_sort_ratio(key, name_key(n)), n) for n in act_names)
    if score >= CLOSE:
        return NameMatch(name, "uncertain", score / 100)
    return NameMatch(None, "no_match", score / 100)


def matcher() -> tuple[Callable[[str, list[str]], NameMatch], Source]:
    """
    Is the producer on the invoice the same legal entity as a name in the act?
    """
    stand_in = Source(
        "Name matcher", "stand-in: exact names only, a person decides the rest", False
    )
    try:
        from trade_defence_desk.name_matcher import Matcher

        model = Matcher.load()
    except ImportError:
        return _stand_in_best, stand_in
    except Exception as e:  # no trained model on this laptop
        why = f"stand-in, B-10 has no model here: {type(e).__name__}"
        return _stand_in_best, Source("Name matcher", why, False)

    def best(invoice_name: str, act_names: list[str]) -> NameMatch:
        try:
            name, tier, score = model.best(invoice_name, act_names)
            return NameMatch(name, tier, float(score))
        except Exception:
            return _stand_in_best(invoice_name, act_names)

    kind = "trained model" if model.model is not None else "baseline"
    return best, Source("Name matcher", f"Suma, B-10, {kind} {model.version}", True)
