"""
C-02: what the API returns. Each path has a typed response, so the screens and the tests
read the same shape, and /docs shows it.

These are view shapes for the screens, not contracts between lanes: they may grow with
each feature without a freeze. Rates and money are Decimal, sent as strings in JSON, so
39.80 never turns into 39.799999.
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, ConfigDict


class _View(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class Health(_View):
    status: Literal["ok"]
    db: Literal["ok", "down"]


class ActSummary(_View):
    """One row of the act list."""

    celex: str
    title: str
    act_type: str
    date_publication: date | None
    applicable_from: date | None


class MeasureSummary(_View):
    """One measure an act created, as the case page heading shows it."""

    measure_id: str
    kind: str
    stage: str
    status: str
    origin_countries: list[str]
    liability_basis: str
    valid_from: date | None
    valid_to: date | None
    valid_to_basis: str
    has_open_event: bool
    needs_review: bool


class ActDetail(ActSummary):
    """One act with its measures. Field checks arrive when lane A stores them."""

    type_confidence: str
    oj_ref: str | None
    source_url: str
    sections: int
    measures: list[MeasureSummary]


class Section(_View):
    """One numbered part of the act's text, for reading and for highlighting a quote."""

    section_id: str
    kind: str
    order: int
    text: str


class RateRow(_View):
    """One row of the duty table, with every name the act writes in it."""

    rate_id: str
    taric_additional_code: str | None
    rate_category: str
    rate_pct: Decimal | None
    basis: str
    names: list[str]
