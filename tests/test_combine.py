"""
The combined system on 2026/2393, from the recorded model answer.
"""

import json
from pathlib import Path

from trade_defence_desk import combine as combined
from trade_defence_desk.combine import combine, coverage
from trade_defence_desk.extract import to_extraction
from trade_defence_desk.normalise import load_sample, normalise

RECORDED = Path(__file__).parent / "fixtures" / "model_answers" / "32026R2393.json"
RAW = load_sample("32026R2393")
SECTIONS = normalise(RAW, "32026R2393")
GROUPED = ["Changde Tiandingfeng Nonwovens Co Ltd", "Tiandingfeng Nonwovens Co Ltd"]


def model(fix_grouped_cell: bool = False):
    answer = json.loads(RECORDED.read_text(encoding="utf-8"))
    if fix_grouped_cell:
        answer["reading"]["duty_rows"][1]["names"] = GROUPED
    return to_extraction(answer)


def test_a_disagreement_sends_the_table_to_a_person():
    outcome = combine("32026R2393", RAW, SECTIONS, model())
    assert not outcome.accepted
    assert outcome.reasons[0].startswith("duty_rows[1].names: parser")


def test_agreement_accepts_the_parser_rows():
    outcome = combine("32026R2393", RAW, SECTIONS, model(fix_grouped_cell=True))
    assert outcome.accepted and outcome.reasons == []
    assert outcome.extraction is not None
    assert outcome.extraction.system == "combined"
    assert outcome.extraction.duty_rows[1].names == GROUPED  # the parser's rows
    assert outcome.extraction.extraction_id.startswith("32026R2393-combined-")
    assert all(c.check_id.startswith(outcome.extraction.extraction_id) for c in outcome.checks)


def test_without_a_model_reading_a_person_reads_it():
    outcome = combine("32026R2393", RAW, SECTIONS, None)
    assert (outcome.accepted, outcome.reasons) == (False, ["no model reading"])


def test_a_table_the_parser_cannot_read_goes_to_a_person(monkeypatch):
    def refuse(raw):
        raise ValueError("odd table")

    monkeypatch.setattr(combined, "parse_duty_rows", refuse)
    outcome = combine("32026R2393", RAW, SECTIONS, model(fix_grouped_cell=True))
    assert outcome.reasons == ["the parser could not read the table: odd table"]


def test_no_table_on_either_side_is_accepted():
    registration = model().model_copy(update={"duty_rows": []})
    raw = load_sample("32025R2409")
    outcome = combine("32025R2409", raw, normalise(raw, "32025R2409"), registration)
    assert outcome.accepted


def test_coverage_counts_accepted_tables():
    outcomes = [
        combine("32026R2393", RAW, SECTIONS, model()),
        combine("32026R2393", RAW, SECTIONS, model(fix_grouped_cell=True)),
    ]
    assert coverage(outcomes) == (1, 2)


def test_any_parser_crash_goes_to_a_person(monkeypatch):
    def crash(raw):
        raise IndexError("list index out of range")

    monkeypatch.setattr(combined, "parse_duty_rows", crash)
    outcome = combine("32026R2393", RAW, SECTIONS, model(fix_grouped_cell=True))
    assert not outcome.accepted
    assert outcome.reasons[0].startswith("the parser could not read the table: IndexError")


def test_origin_codes_come_from_checked_origins():
    outcome = combine("32026R2393", RAW, SECTIONS, model())
    assert outcome.extraction is not None
    assert outcome.extraction.origin_countries == ["CN"]
    [check] = [c for c in outcome.checks if c.field_path == "origin_countries"]
    assert check.status == "checked_by_program"


def test_an_origin_without_a_code_or_a_quote_goes_to_a_person():
    reading = model()
    origin = reading.origins[0]
    unknown = origin.model_copy(update={"value": "Atlantis", "quote": "originating in Atlantis"})
    reading = reading.model_copy(update={"origins": [origin, unknown]})
    outcome = combine("32026R2393", RAW, SECTIONS, reading)
    assert outcome.extraction is not None
    assert outcome.extraction.origin_countries == ["CN"]  # only the checked one
    [check] = [c for c in outcome.checks if c.field_path == "origin_countries"]
    assert check.status == "not_verified" and "'Atlantis' has no checked quote" in check.detail
    assert outcome.accepted is False  # the grouped cell; the origin alone would not stop it
