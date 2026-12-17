"""
Every contract: its JSON schema, a JSON round trip that keeps Decimals exact, unknown
fields refused, and the validator rules the lane tests do not already cover.
"""

from __future__ import annotations

import inspect
import json
from datetime import UTC, date, datetime
from decimal import Decimal

import pytest
from pydantic import BaseModel, ValidationError

from trade_defence_desk.contracts import lane_a, lane_b, lane_c, shared
from trade_defence_desk.contracts.lane_a import (
    ActConditions,
    ActExtraction,
    ActSection,
    DutyRow,
    FieldCheck,
    Quoted,
)
from trade_defence_desk.contracts.lane_b import (
    Act,
    CompanyAlias,
    Measure,
    MeasureEvent,
    MeasureProduct,
    MeasureRate,
    NameMatch,
)
from trade_defence_desk.contracts.lane_c import (
    AuditEvent,
    Decision,
    PurchaseLine,
    ScopeJudgement,
    Supplier,
)
from trade_defence_desk.contracts.shared import Run, RunEvent

NOW = datetime(2026, 12, 1, 9, 30, tzinfo=UTC)
MODULES = [lane_a, lane_b, lane_c, shared]
MODELS = sorted(
    {
        obj
        for module in MODULES
        for _, obj in inspect.getmembers(module, inspect.isclass)
        if issubclass(obj, BaseModel)
        and obj.__module__ == module.__name__
        and obj is not lane_b.Contract  # the shared base, no fields of its own
    },
    key=lambda cls: cls.__name__,
)
QUOTED = Quoted(value="definitive", quote="A definitive duty", section_id="art_1.1")

# One small valid example of each contract.
EXAMPLES: dict[type[BaseModel], BaseModel] = {
    ActSection: ActSection(
        celex="32026R0001", section_id="art_1.1", kind="article", order=0, text="A duty."
    ),
    Quoted: QUOTED,
    DutyRow: DutyRow(
        category="individual",
        rate_pct=Decimal("12.40"),
        rate_text="12,40",
        names=["A Co Ltd"],
        section_id="art_1.2",
    ),
    ActConditions: ActConditions(invoice_declaration_required=True, invoice_declaration=QUOTED),
    ActExtraction: ActExtraction(
        extraction_id="x-llm-1",
        celex="32026R0001",
        system="llm",
        provider="t",
        model="t",
        cost_eur=Decimal("0.000120"),
        stage=QUOTED,
        duty_rows=[
            DutyRow(
                category="residual",
                rate_pct=Decimal("39.80"),
                rate_text="39,80",
                section_id="art_1.2",
            ),
            DutyRow(
                category="residual",
                rate_text="EUR 12 per tonne",
                section_id="art_1.2",
                needs_review=True,
            ),
        ],
    ),
    FieldCheck: FieldCheck(
        check_id="x-llm-1:stage",
        extraction_id="x-llm-1",
        field_path="stage",
        status="quote_found",
        quote="A definitive duty",
        section_id="art_1.1",
    ),
    Act: Act(
        celex="32026R0001",
        kind="regulation",
        title="A title",
        act_type="definitive",
        type_confidence="high",
        date_document=date(2026, 1, 2),
        source_url="http://example.test/a",
        sha256="0" * 64,
        bytes=10,
        fetched_at=NOW,
    ),
    Measure: Measure(
        measure_id="m1",
        kind="AD",
        stage="definitive",
        product_text="steel wire",
        origin_countries=["CN"],
        legal_act_celex="32026R0001",
        valid_to=date(2031, 1, 2),
        valid_to_basis="stated",
        status="in_force",
    ),
    MeasureRate: MeasureRate(
        rate_id="r1",
        measure_id="m1",
        origin_country="CN",
        rate_category="individual",
        rate_pct=Decimal("12.40"),
        amount=Decimal("0.10"),
        basis="CIF",
    ),
    CompanyAlias: CompanyAlias(rate_id="r1", name="A Co Ltd"),
    MeasureProduct: MeasureProduct(measure_id="m1", cn_code="56031480", is_ex_code=True),
    MeasureEvent: MeasureEvent(
        measure_id="m1", celex="32026R0002", event_type="corrected", quote="q", needs_review=True
    ),
    NameMatch: NameMatch(
        purchase_line_id="L01",
        invoice_name="A Co",
        matched_on="producer",
        rate_id="r1",
        tier="very_likely",
        score=0.9,
        matcher_version="v1",
    ),
    Supplier: Supplier(supplier_id="s1", importer="Bergmann", name="A Co", country="CN"),
    PurchaseLine: PurchaseLine(
        line_id="L01",
        description="steel wire",
        cn_code="56031480",
        supplier_name="A Co",
        supplier_country="CN",
        producer_name="A Co",
        origin="CN",
        country_of_dispatch="CN",
        invoice_declaration_present=True,
        annual_customs_value_eur=Decimal("1000.50"),
        net_weight_kg=Decimal("12.400"),
    ),
    ScopeJudgement: ScopeJudgement(
        match_id="m1",
        verdict="excluded",
        quote="A definitive duty",
        section_id="art_1.1",
        reason="r",
        model="t",
        created_at=NOW,
    ),
    Decision: Decision(
        decision_id="d1",
        match_id="m1",
        question="same_legal_entity",
        answer="yes",
        reason="the same address",
        decided_by="thomas",
        decided_at=NOW,
    ),
    AuditEvent: AuditEvent(
        event_id="e1", ts=NOW, actor="thomas", kind="decision_made", payload={"n": 1}
    ),
    Run: Run(run_id="r1", kind="daily", started_at=NOW, finished_at=NOW),
    RunEvent: RunEvent(run_id="r1", ts=NOW, step="normalise", status="ok", ms=0),
}


def name(cls: type) -> str:
    return cls.__name__


def test_every_contract_was_found():
    assert len(MODELS) >= 15
    assert {ActExtraction, FieldCheck, MeasureRate, PurchaseLine, Run} <= set(MODELS)


@pytest.mark.parametrize("cls", MODELS, ids=name)
def test_every_contract_has_a_json_schema(cls):
    schema = cls.model_json_schema()
    assert json.loads(json.dumps(schema)) == schema
    assert schema.get("additionalProperties") is False  # extra="forbid" reaches the schema


@pytest.mark.parametrize("cls", MODELS, ids=name)
def test_every_contract_has_an_example_here(cls):
    assert cls in EXAMPLES, f"add a small example of {cls.__name__} to EXAMPLES"


@pytest.mark.parametrize("cls", list(EXAMPLES), ids=name)
def test_json_round_trip_gives_the_same_object(cls):
    original = EXAMPLES[cls]
    text = original.model_dump_json()
    assert cls.model_validate_json(text) == original
    assert cls.model_validate(json.loads(text)) == original


@pytest.mark.parametrize("cls", list(EXAMPLES), ids=name)
def test_unknown_fields_are_refused(cls):
    data = EXAMPLES[cls].model_dump(mode="json")
    data["typo_field"] = 1
    with pytest.raises(ValidationError, match="typo_field"):
        cls.model_validate(data)


def test_decimals_stay_exact_and_keep_trailing_zeros():
    row = DutyRow.model_validate_json(EXAMPLES[DutyRow].model_dump_json())
    assert isinstance(row.rate_pct, Decimal)
    assert str(row.rate_pct) == "12.40"

    dumped = json.loads(EXAMPLES[PurchaseLine].model_dump_json())
    assert dumped["annual_customs_value_eur"] == "1000.50"
    assert dumped["net_weight_kg"] == "12.400"

    ex = ActExtraction.model_validate_json(EXAMPLES[ActExtraction].model_dump_json())
    assert str(ex.cost_eur) == "0.000120"
    assert str(ex.duty_rows[0].rate_pct) == "39.80"


def test_a_rate_written_as_a_string_is_read_exactly():
    row = DutyRow(category="individual", rate_pct="0.1", rate_text="0,1", section_id="art_1.2")
    assert row.rate_pct == Decimal("0.1")
    assert row.rate_pct + Decimal("0.2") == Decimal("0.3")


# The rules below are promised by validators and not already tested in tests/.


def test_an_empty_quote_is_refused():
    with pytest.raises(ValidationError):
        Quoted(value="x", quote="", section_id="art_1.1")


@pytest.mark.parametrize("bad", ["art_1", "rct_1.2", "tit_1", "art_1.1 ", ""])
def test_a_quote_needs_a_well_formed_section_id(bad):
    with pytest.raises(ValidationError):
        Quoted(value="x", quote="q", section_id=bad)


def test_a_negative_duty_row_rate_is_refused():
    with pytest.raises(ValidationError):
        DutyRow(
            category="residual", rate_pct=Decimal("-0.1"), rate_text="-0,1", section_id="art_1.2"
        )


@pytest.mark.parametrize("field", ["tokens_in", "tokens_out", "latency_ms", "cost_eur"])
def test_negative_counts_and_cost_are_refused(field):
    data = EXAMPLES[ActExtraction].model_dump()
    data[field] = -1
    with pytest.raises(ValidationError, match=field):
        ActExtraction.model_validate(data)


@pytest.mark.parametrize(("field", "bad"), [("order", -1), ("text", "")])
def test_a_section_order_and_text_are_checked(field, bad):
    data = EXAMPLES[ActSection].model_dump()
    data[field] = bad
    with pytest.raises(ValidationError, match=field):
        ActSection.model_validate(data)


def test_a_supplier_name_of_only_spaces_is_refused():
    data = EXAMPLES[Supplier].model_dump()
    data["name"] = "   "
    with pytest.raises(ValidationError):
        Supplier.model_validate(data)


@pytest.mark.parametrize(
    "field", ["description", "supplier_name", "producer_name"], ids=lambda f: f
)
def test_purchase_line_text_of_only_spaces_is_refused(field):
    data = EXAMPLES[PurchaseLine].model_dump()
    data[field] = " \t "
    with pytest.raises(ValidationError):
        PurchaseLine.model_validate(data)


@pytest.mark.parametrize("field", ["annual_customs_value_eur", "in_transit_value_eur"])
def test_purchase_line_values_are_not_negative(field):
    data = EXAMPLES[PurchaseLine].model_dump()
    data[field] = Decimal("-0.01")
    with pytest.raises(ValidationError):
        PurchaseLine.model_validate(data)


def test_a_field_check_quote_may_not_be_empty():
    data = EXAMPLES[FieldCheck].model_dump()
    data["quote"] = ""
    with pytest.raises(ValidationError):
        FieldCheck.model_validate(data)


def test_a_bad_sha256_is_refused():
    data = EXAMPLES[Act].model_dump()
    data["sha256"] = "A" * 64  # upper case hex is not the stored form
    with pytest.raises(ValidationError):
        Act.model_validate(data)


def test_a_measure_needs_an_origin():
    data = EXAMPLES[Measure].model_dump()
    data["origin_countries"] = []
    with pytest.raises(ValidationError):
        Measure.model_validate(data)


def test_a_company_alias_needs_a_name():
    with pytest.raises(ValidationError):
        CompanyAlias(rate_id="r1", name="")


def test_a_taric_code_with_spaces_is_stored_as_digits():
    product = MeasureProduct(
        measure_id="m1", cn_code="5603 14 80", is_ex_code=False, taric_code="5603 14 80 10"
    )
    assert (product.cn_code, product.taric_code) == ("56031480", "5603148010")


def test_a_run_event_needs_a_known_status():
    data = EXAMPLES[RunEvent].model_dump()
    data["status"] = "done"
    with pytest.raises(ValidationError):
        RunEvent.model_validate(data)
