"""
The combined system (A-05): the parser's rows, cross-checked by the model and the verifier.

An act's table is accepted on its own only when nothing in it needs a person: the parser
read the table, the model read the same rows, and no rate is a formula. Otherwise the act
goes to a person, with the reasons. The other fields are the model's, each with its
quote-gate status; an amber one goes on the decisions list but does not stop the table.
Coverage is the share of acts whose table was accepted on its own.

The origin country codes come from Python, from the origins whose quote passed the gate.
"""

from __future__ import annotations

from dataclasses import dataclass

from pydantic_ai import AgentRunError

from trade_defence_desk import extract
from trade_defence_desk.acts import NotOnPracticeList, open_act
from trade_defence_desk.contracts.lane_a import ActExtraction, ActSection, FieldCheck
from trade_defence_desk.countries import country_code
from trade_defence_desk.normalise import normalise
from trade_defence_desk.parse_tables import parse_duty_rows
from trade_defence_desk.verify import compare_rows, field_check, quote_gate


@dataclass(frozen=True)
class Outcome:
    celex: str
    extraction: ActExtraction | None  # None when the model gave no reading
    checks: list[FieldCheck]
    accepted: bool  # the table, accepted without a person
    reasons: list[str]  # why a person looks at the table; empty when accepted


def combine(
    celex: str, raw: bytes, sections: list[ActSection], model: ActExtraction | None
) -> Outcome:
    """
    Parser rows plus the model's other fields, every one with its check.
    """
    try:
        rows, reasons = parse_duty_rows(raw), []
    except Exception as e:  # any crash: a person reads the table
        why = str(e) if isinstance(e, ValueError) else repr(e)  # the parser's own words
        rows, reasons = [], [f"the parser could not read the table: {why}"]
    if model is None:
        return Outcome(celex, None, [], False, [*reasons, "no model reading"])

    extraction_id = f"{celex}-combined-{model.prompt_version}"
    combined = ActExtraction.model_validate(
        model.model_dump() | {"extraction_id": extraction_id, "system": "combined"}
    ).model_copy(update={"duty_rows": rows})
    checks = quote_gate(combined, sections) + compare_rows(extraction_id, rows, model.duty_rows)
    codes, check = origin_codes(combined, checks)
    combined = combined.model_copy(update={"origin_countries": codes})
    checks.append(check)
    if not reasons:
        reasons = [
            f"{c.field_path}: {c.detail}" for c in checks if c.amber and "duty_rows" in c.field_path
        ]
    return Outcome(celex, combined, checks, not reasons, reasons)


def origin_codes(
    extraction: ActExtraction, checks: list[FieldCheck]
) -> tuple[list[str], FieldCheck]:
    """
    The country codes of the origins whose quote passed the gate, and a check that says so.
    An origin without a passed quote, or with a name the table does not know, gives no code
    and sends the field to a person.
    """
    green = {c.field_path for c in checks if c.status == "quote_found"}
    codes: list[str] = []
    missing: list[str] = []
    for i, origin in enumerate(extraction.origins):
        code = country_code(origin.value)
        if f"origins[{i}]" not in green:
            missing.append(f"{origin.value!r} has no checked quote")
        elif code is None:
            missing.append(f"no country code for {origin.value!r}")
        elif code not in codes:
            codes.append(code)
    if not extraction.origins:
        missing.append("the model names no origin")
    status = "not_verified" if missing else "checked_by_program"
    detail = "; ".join(missing)
    return codes, field_check(extraction.extraction_id, "origin_countries", status, detail)


def coverage(outcomes: list[Outcome]) -> tuple[int, int]:
    """
    How many tables were accepted on their own, out of how many acts.
    """
    return sum(o.accepted for o in outcomes), len(outcomes)


def run(celexes: list[str]) -> int:
    """
    Read the named acts with the combined system and log what goes to a person.
    """
    outcomes = []
    for celex in celexes:
        try:
            raw = open_act(celex)
        except NotOnPracticeList as e:
            print(f"{celex}: {e}")
            continue
        sections = normalise(raw, celex)
        try:
            model = extract.to_extraction(extract.ask(celex, sections, exam=False)[0])
        except extract.MissingKey as e:
            print(e)
            return 1
        except (AgentRunError, ValueError, extract.WrongModel):  # no usable answer
            model = None
        outcome = combine(celex, raw, sections, model)
        outcomes.append(outcome)
        amber = sum(c.amber for c in outcome.checks)
        if outcome.accepted:
            print(f"{celex}: table accepted, {amber} other fields for a person")
        else:
            print(f"{celex}: to a person: " + "; ".join(outcome.reasons))
    accepted, n = coverage(outcomes)
    print(f"Coverage: {accepted} of {n} tables accepted without a person.")
    return 0
