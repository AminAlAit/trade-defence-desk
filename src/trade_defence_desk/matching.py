"""
C-04: which purchase lines can an act hit at all? Product code and country, nothing else.

Pure Python, no database and no model: the same inputs always give the same answer.
The rules come from docs/examples/05_IN_SCOPE_OR_NOT.md and 07_A_DUTY_THAT_FOLLOWS_THE_ROUTE.md:

- a 10-digit TARIC code on the line decides when the act lists TARIC codes for that CN code;
- an "ex" code with only the 8 digits on the line is unsure, and goes to the scope judge;
- a code the act does not list is out of scope ("no matching measure found in the acts we
  read", never "no duty");
- an extended measure (liability_basis = consignment) tests the country of dispatch, and a
  line that passes goes to a person, never to Python alone.

With a year, the official code list is used too (B-08, cn_codes.py):

- a line's code that is in neither this year's list nor last year's goes to a person;
- an act's code that is no longer in this year's list was renumbered (2026/99 names
  2842 90 80, which CN 2026 split into 2842 90 20 and 2842 90 70). A line in the same
  6-digit subheading, under a code that did not exist yet when the act's code did, goes
  to a person instead of "no matching measure found".
Without a year, or without a list for it, these two checks are skipped.

Name matching (lane B) and the euro maths (C-03) come after this step and are not here.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from trade_defence_desk import cn_codes
from trade_defence_desk.contracts.lane_b import Measure, MeasureProduct
from trade_defence_desk.contracts.lane_c import PurchaseLine

ProductStatus = Literal["in_scope", "out_of_scope", "unsure"]

# Who settles the line next: Python has decided, the scope judge reads it, or a person must.
Route = Literal["decided", "scope_judge", "person"]

Reason = Literal[
    "taric_listed",  # the line's 10 digits are a TARIC code the act names
    "cn_listed",  # the act names the whole 8-digit code (no "ex")
    "taric_not_listed",  # an "ex" code, and the line's TARIC code is not the one named
    "cn_not_listed",  # the act does not name the line's code
    "country_not_listed",  # made in (or sent from) a country the measure does not name
    "ex_code_needs_taric",  # an "ex" code, and the line has only 8 digits
    "ex_code_without_taric",  # an "ex" code, and the act names no TARIC code to compare
    "codes_disagree",  # the line's TARIC code does not start with its CN code
    "no_product_code",  # the line has no code at all
    "extended_measure",  # liability_basis = consignment, and the line is sent from there
    "code_not_in_list",  # the line's code is not in this year's or last year's CN list
    "act_code_renumbered",  # the act's code left the CN list; the line is in its subheading
]

# What the screen says, per reason. Wording rules from CLAUDE.md: "outside the act's scope",
# never "exempt"; "no matching measure found in the acts we read", never "no duty".
SCREEN_TEXT: dict[Reason, str] = {
    "taric_listed": "The act names this TARIC code.",
    "cn_listed": "The act names this product code.",
    "taric_not_listed": "The act covers only part of this code, and your TARIC code is not the "
    "part it names. No matching measure found in the acts we read.",
    "cn_not_listed": "No matching measure found in the acts we read for this product code.",
    "country_not_listed": "This act does not list the country tested for this line. "
    "No matching measure found in the acts we read for it.",
    "ex_code_needs_taric": "The act covers only part of this code. Your line has the 8-digit code "
    "only, so the description decides.",
    "ex_code_without_taric": "The act covers only part of this code and names no TARIC code, "
    "so the description decides.",
    "codes_disagree": "The TARIC code and the CN code on this line do not belong together. "
    "Please check the line.",
    "no_product_code": "This line has no product code, so the desk cannot check it. "
    "Add the code to have it checked.",
    "extended_measure": "This act extends a duty to goods sent from this country. "
    "The desk does not decide extended measures. Needs your review.",
    "code_not_in_list": "This product code is not in the official list of product codes for "
    "this year or last year. Please check the line.",
    "act_code_renumbered": "The act names an older product code in the same group as yours, "
    "and the list of product codes has changed since. The desk cannot decide. "
    "Needs your review.",
}

_ROUTE: dict[Reason, Route] = {
    "taric_listed": "decided",
    "cn_listed": "decided",
    "taric_not_listed": "decided",
    "cn_not_listed": "decided",
    "country_not_listed": "decided",
    "ex_code_needs_taric": "scope_judge",
    "ex_code_without_taric": "scope_judge",
    "codes_disagree": "person",
    "no_product_code": "person",
    "extended_measure": "person",
    "code_not_in_list": "person",
    "act_code_renumbered": "person",
}

_STATUS: dict[Reason, ProductStatus] = {
    "taric_listed": "in_scope",
    "cn_listed": "in_scope",
    "taric_not_listed": "out_of_scope",
    "cn_not_listed": "out_of_scope",
    "country_not_listed": "out_of_scope",
    "ex_code_needs_taric": "unsure",
    "ex_code_without_taric": "unsure",
    "codes_disagree": "unsure",
    "no_product_code": "unsure",
    "extended_measure": "unsure",
    "code_not_in_list": "unsure",
    "act_code_renumbered": "unsure",
}


@dataclass(frozen=True)
class ProductMatch:
    """
    One purchase line against one measure, before name matching. Becomes a `match` row.
    """

    line_id: str
    measure_id: str
    status: ProductStatus
    reason: Reason
    route: Route
    country_tested: Literal["origin", "dispatch"]
    product: MeasureProduct | None  # the act's code the line was compared with, if any

    @property
    def screen_text(self) -> str:
        return SCREEN_TEXT[self.reason]

    @property
    def hits(self) -> bool:
        """
        Can this measure still cost the line money? True while not out of scope.
        """
        return self.status != "out_of_scope"


def _result(
    line: PurchaseLine,
    measure: Measure,
    reason: Reason,
    country: Literal["origin", "dispatch"],
    product: MeasureProduct | None = None,
) -> ProductMatch:
    return ProductMatch(
        line_id=line.line_id,
        measure_id=measure.measure_id,
        status=_STATUS[reason],
        reason=reason,
        route=_ROUTE[reason],
        country_tested=country,
        product=product,
    )


def _code_reason(
    taric: str | None, cn: str, products: list[MeasureProduct]
) -> tuple[Reason, MeasureProduct | None]:
    """
    The product-code test alone. `cn` is the line's 8 digits, `taric` its 10 digits if any.
    """
    same_cn = [p for p in products if p.cn_code == cn]
    if not same_cn:
        return "cn_not_listed", None

    # The whole code is named: Python decides. The act's sentence still governs legally,
    # but the desk only sends lines to the judge where the code itself cannot decide.
    for p in same_cn:
        if not p.is_ex_code:
            return "cn_listed", p

    named = [p for p in same_cn if p.taric_code]
    if taric is not None:
        for p in named:
            if p.taric_code == taric:
                return "taric_listed", p
        if named and len(named) == len(same_cn):
            return "taric_not_listed", named[0]
        return "ex_code_without_taric", same_cn[0]

    if named:
        return "ex_code_needs_taric", named[0]
    return "ex_code_without_taric", same_cn[0]


def _renumbered(
    cn: str, products: list[MeasureProduct], year: int, act_year: int
) -> MeasureProduct | None:
    """
    The act's code that left this year's list and that the line's code may replace: same
    6-digit subheading, and the line's code did not exist yet when the act's code did.
    When no list we have holds the act's code, we cannot tell, and say yes.
    """
    codes = cn_codes.load(year)
    if codes is None:
        return None
    for p in products:
        if p.cn_code[:6] != cn[:6] or cn_codes.known(p.cn_code, codes):
            continue
        then = [
            c
            for y in (act_year, act_year - 1)
            if (c := cn_codes.load(y)) is not None and cn_codes.known(p.cn_code, c)
        ]
        if not then or not cn_codes.known(cn, then[0]):
            return p
    return None


def match_line(
    line: PurchaseLine,
    measure: Measure,
    products: Iterable[MeasureProduct],
    year: int | None = None,
) -> ProductMatch:
    """
    Decide whether one measure can hit one purchase line. See the module docstring.
    `year` is the year the desk runs; without it, the code list is not used.
    """
    products = [p for p in products if p.measure_id == measure.measure_id]
    extended = measure.liability_basis == "consignment"
    country: Literal["origin", "dispatch"] = "dispatch" if extended else "origin"
    tested = line.country_of_dispatch if extended else line.origin

    if tested not in measure.origin_countries:
        return _result(line, measure, "country_not_listed", country)

    taric = line.taric_code
    cn = line.cn_code or (taric[:8] if taric else None)

    if taric and line.cn_code and not taric.startswith(line.cn_code):
        return _result(line, measure, "codes_disagree", country)

    if cn is None:
        reason: Reason = "extended_measure" if extended else "no_product_code"
        return _result(line, measure, reason, country)

    if year is not None and cn_codes.in_use(cn, year) is False:
        return _result(line, measure, "code_not_in_list", country)

    code_reason, product = _code_reason(taric, cn, products)
    if code_reason == "cn_not_listed" and year is not None:
        old = _renumbered(cn, products, year, cn_codes.year_of(measure.legal_act_celex))
        if old is not None:
            return _result(line, measure, "act_code_renumbered", country, old)

    if extended:
        # The code is compared, as for any measure. If it clearly does not fit, Python says
        # so; otherwise a person decides, whatever the code says (example 07).
        if _STATUS[code_reason] == "out_of_scope":
            return _result(line, measure, code_reason, country, product)
        return _result(line, measure, "extended_measure", country, product)

    return _result(line, measure, code_reason, country, product)


def match_all(
    lines: Iterable[PurchaseLine],
    measures: Iterable[Measure],
    products: Iterable[MeasureProduct],
    year: int | None = None,
) -> list[ProductMatch]:
    """
    Every line against every measure, in a stable order: by line, then by measure.
    """
    products = list(products)
    measures = sorted(measures, key=lambda m: m.measure_id)
    return [
        match_line(line, measure, products, year)
        for line in sorted(lines, key=lambda line: line.line_id)
        for measure in measures
    ]
