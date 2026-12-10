"""
Label files: the correct answers for one act, written by hand (X-05).

One YAML file per act and labeller, named `<celex>.<labeller>.yaml`, for example
`32026R2393.lane_a.yaml`. The format grew out of docs/examples/sample_label_32026R2393.yaml.
`tdd labels check` reads label files and lists what is wrong with each one.
"""

from __future__ import annotations

import re
from datetime import date
from pathlib import Path
from typing import Literal

import yaml
from pydantic import Field, ValidationError, model_validator

from trade_defence_desk.contracts.lane_b import ActType, Contract, RateCategory

CELEX = r"^3\d{4}[RD]\d{4}(R\(\d{2}\))?$"  # 32026R2393, or a correction 32025R1234R(01)
ACT_NUMBER = r"^\d{4}/\d{1,4}$"  # 2026/1063
CN_CODE = r"^\d{4}( \d{2}){0,2}$"  # written as in the act: "5603 13 90"
TARIC_CODE = r"^\d{4} \d{2} \d{2} \d{2}$"  # "5603 13 90 70"
RATE = re.compile(r"^\d{1,3}(,\d+)?$")  # "39,8", as written, comma included

Labeller = Literal["lane_a", "lane_b", "lane_c"]
LABELLERS: tuple[Labeller, ...] = ("lane_a", "lane_b", "lane_c")

# These acts set duties, so they need a product and at least one company row.
DUTY_ACTS = {"provisional", "definitive", "definitive_expiry_review"}

# When an act applies: the value for applicable_from_rule, and the act's own words for it.
APPLIES_FROM = {
    "day_after_publication": "on the day following that of its publication",
    "twentieth_day_after_publication": "on the twentieth day following that of its publication",
    "day_of_publication": "on the day of its publication",
}


class CnCode(Contract):
    code: str = Field(pattern=CN_CODE)
    ex: bool  # "ex": only part of the code is covered
    taric: str | None = Field(default=None, pattern=TARIC_CODE)

    @model_validator(mode="after")
    def _taric_extends_the_code(self) -> CnCode:
        if self.taric and not self.taric.replace(" ", "").startswith(self.code.replace(" ", "")):
            raise ValueError(f"TARIC code {self.taric} does not start with {self.code}")
        return self


class Product(Contract):
    text_starts_with: str = Field(min_length=1)
    cn_codes: list[CnCode] = Field(min_length=1)
    exclusions: list[str] = []


class CompanyRow(Contract):
    code: str | None = Field(default=None, pattern=r"^[A-Z0-9]{4}$")  # TARIC additional code
    category: RateCategory
    rate: str  # as written
    formula: bool = False  # a rate that is not a plain percentage, e.g. "EUR 12/t"
    names: list[str] = []  # a grouped cell gives two

    @model_validator(mode="after")
    def _rate_and_names_fit(self) -> CompanyRow:
        if not self.formula and not RATE.match(self.rate):
            raise ValueError(f"rate {self.rate!r} is not a percentage like '39,8'; set formula")
        named = self.category in ("individual", "cooperating_not_sampled")
        if named and not self.names:
            raise ValueError(f"a {self.category} row needs at least one name")
        if not named and self.names:
            raise ValueError(f"a {self.category} row has no company names")
        return self


class Conditions(Contract):
    invoice_declaration_required: bool | None = None
    invoice_declaration_article: str | None = None
    invoice_declaration_text: str | None = None  # word for word
    provisional_amounts: str | None = None  # what happens to the secured amounts
    provisional_act: str | None = Field(default=None, pattern=ACT_NUMBER)
    retroactive_collection: bool | None = None
    registration_act: str | None = Field(default=None, pattern=ACT_NUMBER)
    new_exporter_clause: bool | None = None


class ActLabel(Contract):
    """
    The correct answers for one act, from one labeller.
    """

    celex: str = Field(pattern=CELEX)
    act_type: ActType
    kind: Literal["AD", "CVD"]
    date_document: date
    date_publication: date | None = None
    applicable_from_rule: str | None = None
    product: Product | None = None
    origins: list[str] = []
    duty_base: str | None = None
    company_rows: list[CompanyRow] = []
    conditions: Conditions | None = None
    labelled_by: Labeller
    labelled_from: Literal["act text only", "parser draft"]
    minutes_spent: int | None = Field(default=None, ge=0)

    @model_validator(mode="after")
    def _fits_together(self) -> ActLabel:
        if self.date_publication and self.date_publication < self.date_document:
            raise ValueError("date_publication is before date_document")
        codes = [row.code for row in self.company_rows if row.code]
        doubled = sorted({code for code in codes if codes.count(code) > 1})
        if doubled:
            raise ValueError(f"TARIC additional code in two rows: {', '.join(doubled)}")
        if self.act_type in DUTY_ACTS and (self.product is None or not self.company_rows):
            raise ValueError(f"a {self.act_type} act needs product and company_rows")
        return self


def _where(loc: tuple[int | str, ...]) -> str:
    """('company_rows', 1, 'rate') becomes 'company_rows[1].rate'."""
    out = ""
    for part in loc:
        out += f"[{part}]" if isinstance(part, int) else f".{part}"
    return out.lstrip(".") or "file"


def check_file(path: Path) -> list[str]:
    """Everything wrong with one label file. An empty list means it is fine."""
    if not path.is_file():
        return ["no such file"]
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as e:
        return [f"not valid YAML: {e}"]
    if not isinstance(data, dict):
        return ["the file is empty or not a mapping"]
    try:
        label = ActLabel(**data)
    except ValidationError as e:
        return [f"{_where(err['loc'])}: {err['msg']}" for err in e.errors()]

    expected = f"{label.celex}.{label.labelled_by}.yaml"
    if path.name != expected:
        return [f"file name should be {expected}"]
    return []


def label_files(paths: list[Path]) -> list[Path]:
    """The files themselves, and every .yaml file inside a folder."""
    files: list[Path] = []
    for path in paths:
        files += sorted(path.glob("*.yaml")) if path.is_dir() else [path]
    return files


def check(paths: list[Path]) -> int:
    """Check label files and print the result. Returns 1 if any file is wrong."""
    files = label_files(paths)
    if not files:
        print("no label files found")
        return 1
    bad = 0
    for path in files:
        problems = check_file(path)
        if problems:
            bad += 1
            print(f"{path}:")
            for problem in problems:
                print(f"  {problem}")
    print(f"{len(files) - bad} of {len(files)} label files are fine")
    return 1 if bad else 0
