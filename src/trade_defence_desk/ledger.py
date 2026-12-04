"""The ledger: one card per duty, built from the checked facts of each act. Issue B-06.

Lane B. Read first: docs/05_DATA_SCHEMA.md (group 2 and "Six rules the ledger follows")
and docs/examples/01_ONE_CASE_FOUR_DOCUMENTS.md.

What goes in
------------
For each act: the `Act` (lane B, from download and triage), the payload of one
extraction (lane A's `ActExtraction`, as the JSON stored in `extraction.payload`), and the
verifier's checks on it (`FieldCheck`, as {field_path: status}). The ledger reads both as
plain dicts, so it does not depend on lane A's Python classes.

Only checked facts
------------------
A field is used only when its check is green: `quote_found` or `checked_by_program`.
The field paths are the verifier's (src/trade_defence_desk/verify.py and combine.py):

| field not green | what the ledger does |
|---|---|
| `origin_countries` | refuses the card: the act goes to a person |
| `duty_rows[i].rate_pct` or `.names` | keeps the row, shown not applied (`needs_review`) |
| `cn_codes[i]` | leaves the code out; the measure goes to a person |
| `previous_act` | does not link the chain; the measure goes to a person |
| `product_text` | uses the act's own title instead |
| `stage` | is not compared with triage |

What comes out
--------------
For each act that sets a duty stage (registration, provisional, definitive): one `Card`,
which holds a `Measure` and its rates, company names and product codes.

When a later act follows an earlier one (the payload's `previous_act`), the older measure
is marked `superseded` and points at the newer one. That chain is the measure's history.

Dates
-----
- A measure starts on the day its act applies (`Act.applicable_from`).
- Rule 1: the ledger never computes an end date. `valid_to` stays empty unless an act
  states one. A superseded measure ends the day before its successor starts, and that is
  worked out when you ask, never stored.
- `valid_to`, when stated, is the last day the measure is in force.

Later events (B-07)
-------------------
`add_event` records what a later act or notice does to a measure (`MeasureEvent`):

| event | what the ledger does |
|---|---|
| repealed | the measure ends the day before the repeal applies: a stated date (rule 1) |
| review_started | `under_review`; the measure stays in force while the review runs (rule 3) |
| amended, corrected, suspended, undertaking, extended | for a person (rule 5) |
| any event | `has_open_event` (rule 4) |

`status_on(measure_id, day)` gives the state on any day, from the stage and the events
dated on or before it.

Not here yet: linking notices to measures by product and country (B-13), and writing to
the database.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date, timedelta
from typing import Any, Literal

from trade_defence_desk.contracts.lane_b import (
    EVENTS_FOR_A_PERSON,
    Act,
    CompanyAlias,
    EventType,
    Measure,
    MeasureEvent,
    MeasureProduct,
    MeasureRate,
    MeasureStatus,
    Stage,
    ValidToBasis,
)

# The act types (from triage) that set a duty stage, and the stage each one sets.
# An expiry review that ends in a new definitive duty is a new definitive measure.
STAGE_OF_TYPE: dict[str, Stage] = {
    "registration": "registration",
    "provisional": "provisional",
    "definitive": "definitive",
    "definitive_expiry_review": "definitive",
}

# How long each stage is expected to run, as a label only, never as a date (rule 1).
VALID_TO_BASIS: dict[Stage, ValidToBasis] = {
    "registration": "unknown",
    "provisional": "provisional_max",
    "definitive": "expected_5y",
}

# The price base, in the words of the acts we read. [LAW 2026/2393, Article 1(2)]:
# "the net, free-at-Union-frontier price, before duty". Used when the payload names none.
DEFAULT_BASIS = "net, free-at-Union-frontier price, before duty"

# The act types (from triage) that change an existing measure, and the event they record.
EVENT_OF_TYPE: dict[str, EventType] = {
    "amendment": "amended",
    "correction": "corrected",
    "undertaking": "undertaking_accepted",
    "repeal": "repealed",
    "extension": "extended",
    "expiry_review": "review_started",
    "interim_review": "review_started",
    "impending_expiry": "expiry_notice",
}

# Events that always go to a person: the contract's list, plus an extension, which changes
# the origin test (rule 6).
FOR_A_PERSON: set[str] = set(EVENTS_FOR_A_PERSON) | {"extended"}

# "amending Implementing Regulation (EU) 2023/1776": the act a later act changes.
_TARGET = re.compile(
    r"\b(?:amending|correcting|repealing|suspending|extending)\b[^()]{0,40}?"
    r"Regulation \(EU\) (\d{4}/\d{1,4})",
    re.IGNORECASE,
)


def target_of(title: str) -> str | None:
    """The CELEX of the act that a title says it changes. None if the title names none."""
    match = _TARGET.search(title)
    return celex_of(match.group(1)) if match else None


# The verifier's green statuses (lane A, contracts/lane_a.py GREEN).
GREEN = frozenset({"quote_found", "checked_by_program"})

# {field_path: status}, for example {"duty_rows[0].rate_pct": "checked_by_program"}.
Checks = dict[str, str]


def checks_by_path(field_checks: list[dict[str, Any]]) -> Checks:
    """The verifier's FieldCheck rows (as dicts) turned into {field_path: status}."""
    return {c["field_path"]: c["status"] for c in field_checks}


def _green(checks: Checks, path: str) -> bool:
    return checks.get(path) in GREEN


class LedgerError(ValueError):
    """The ledger cannot build a card from this act."""


@dataclass
class Card:
    """One measure with everything that belongs to it."""

    measure: Measure
    rates: list[MeasureRate] = field(default_factory=list)
    aliases: list[CompanyAlias] = field(default_factory=list)
    products: list[MeasureProduct] = field(default_factory=list)
    events: list[MeasureEvent] = field(default_factory=list)
    title: str = ""  # the title of the act that set this measure, for linking notices (B-13)


# ------------------------------------------------------------------ reading the payload


def celex_of(reference: str) -> str | None:
    """'Implementing Regulation (EU) 2026/1063' or '32026R1063' becomes '32026R1063'.

    Only regulations, the acts that set duties. None if no act number is found.
    """
    text = reference.strip()
    if re.fullmatch(r"3\d{4}R\d{4}", text):
        return text
    match = re.search(r"\b(\d{4})/(\d{1,4})\b", text)
    if match is None:
        return None
    year, number = match.groups()
    return f"3{year}R{int(number):04d}"


def _value(quoted: Any) -> str | None:
    """The value of a Quoted field in the payload, or None."""
    if isinstance(quoted, dict):
        return quoted.get("value")
    return None


def _kind(title: str) -> Literal["AD", "CVD"]:
    """AD (anti-dumping) or CVD (anti-subsidy), from the act's title."""
    lowered = title.lower()
    if "countervailing" in lowered or "anti-subsidy" in lowered:
        return "CVD"
    return "AD"


def _product(measure_id: str, written: str) -> MeasureProduct:
    """'ex 5603 13 90 (TARIC code 5603 13 90 70)' becomes one product row."""
    is_ex = written.strip().lower().startswith("ex")
    numbers = re.findall(r"\d[\d\s ]*\d", written)
    digits = [re.sub(r"\D", "", n) for n in numbers]
    cn = next((d for d in digits if len(d) == 8), None)
    taric = next((d for d in digits if len(d) == 10), None)
    if cn is None and taric is not None:
        cn = taric[:8]
    if cn is None:
        raise LedgerError(f"no 8-digit product code in {written!r}")
    return MeasureProduct(measure_id=measure_id, cn_code=cn, is_ex_code=is_ex, taric_code=taric)


# ------------------------------------------------------------------ one act, one card


def build_card(act: Act, payload: dict[str, Any], measure_id: str, checks: Checks) -> Card:
    """Build the card of one act from its checked facts only.

    The act type comes from triage, never from the model.
    """
    stage = STAGE_OF_TYPE.get(act.act_type)
    if stage is None:
        raise LedgerError(f"{act.celex} is a {act.act_type} act; it sets no duty stage")

    needs_review = False
    # The model's reading of the stage must agree with triage. If not, a person looks.
    model_stage = _value(payload.get("stage")) if _green(checks, "stage") else None
    if model_stage is not None and model_stage != stage:
        needs_review = True

    origins = list(payload.get("origin_countries") or [])
    if not origins:
        raise LedgerError(f"{act.celex}: the extraction names no origin country")
    if not _green(checks, "origin_countries"):
        raise LedgerError(f"{act.celex}: the origin countries are not checked; a person decides")

    valid_from = act.applicable_from
    if valid_from is None:
        needs_review = True

    measure = Measure(
        measure_id=measure_id,
        kind=_kind(act.title),
        stage=stage,
        product_text=(_green(checks, "product_text") and _value(payload.get("product_text")))
        or act.title,
        origin_countries=origins,
        legal_act_celex=act.celex,
        valid_from=valid_from,
        valid_from_basis=f"applicable_from of {act.celex}" if valid_from else None,
        valid_to_basis=VALID_TO_BASIS[stage],
        status="registered_only" if stage == "registration" else "in_force",
        needs_review=needs_review,
    )
    card = Card(measure=measure, title=act.title)

    unchecked_code = False
    for i, written in enumerate(payload.get("cn_codes") or []):
        if _green(checks, f"cn_codes[{i}]"):
            card.products.append(_product(measure_id, _value(written) or ""))
        else:
            unchecked_code = True  # left out; a person looks at the codes
    if unchecked_code:
        card.measure = card.measure.model_copy(update={"needs_review": True})

    # Rule 2: a registration has no rates. Rows in the payload would be a misreading.
    rows = [] if stage == "registration" else payload.get("duty_rows") or []
    for i, row in enumerate(rows):
        rate_id = f"{measure_id}-r{i + 1}"
        country = row.get("origin_country")
        checked = _green(checks, f"duty_rows[{i}].rate_pct") and _green(
            checks, f"duty_rows[{i}].names"
        )
        # An unchecked rate or name list is shown, not applied (rule 5).
        row_review = bool(row.get("needs_review")) or not checked
        if country is None:
            if len(origins) == 1:
                country = origins[0]
            else:
                # More than one origin and the row does not say which: a person decides.
                country = "unknown"
                row_review = True
        card.rates.append(
            MeasureRate(
                rate_id=rate_id,
                measure_id=measure_id,
                origin_country=country,
                taric_additional_code=row.get("taric_additional_code"),
                rate_category=row["category"],
                rate_pct=row.get("rate_pct"),
                formula_text=row.get("formula_text"),
                basis=row.get("basis") or DEFAULT_BASIS,
                valid_from=valid_from,
                needs_review=row_review or row.get("rate_pct") is None,
            )
        )
        for name in row.get("names") or []:
            card.aliases.append(CompanyAlias(rate_id=rate_id, name=name))

    return card


# ------------------------------------------------------------------ the ledger


class Ledger:
    """All cards, linked into chains: registration, then provisional, then definitive."""

    def __init__(self) -> None:
        self.cards: dict[str, Card] = {}
        self._by_celex: dict[str, str] = {}  # legal act celex -> measure_id
        self._previous: dict[str, str] = {}  # measure_id -> the measure it replaced

    def add(self, act: Act, payload: dict[str, Any], checks: Checks) -> Card:
        """Add one act. Add acts in the order they apply; `build` does that for you."""
        if act.celex in self._by_celex:
            raise LedgerError(f"{act.celex} is in the ledger already")
        measure_id = f"m-{act.celex}"
        card = build_card(act, payload, measure_id, checks)
        self.cards[measure_id] = card
        self._by_celex[act.celex] = measure_id

        previous = _value(payload.get("previous_act"))
        if previous and not _green(checks, "previous_act"):
            # The act names an older act, but the name is not checked: no link, a person looks.
            card.measure = card.measure.model_copy(update={"needs_review": True})
            return card
        previous_celex = celex_of(previous or "")
        previous_id = self._by_celex.get(previous_celex) if previous_celex else None
        if previous_id is not None:
            old = self.cards[previous_id].measure
            if old.superseded_by is not None:
                # Two acts claim to replace the same measure: a person sorts it out.
                card.measure = card.measure.model_copy(update={"needs_review": True})
            else:
                self.cards[previous_id].measure = old.model_copy(
                    update={"status": "superseded", "superseded_by": measure_id}
                )
                self._previous[measure_id] = previous_id
        return card

    @classmethod
    def build(cls, acts: list[tuple[Act, dict[str, Any], Checks]]) -> Ledger:
        """A ledger from many acts (act, payload, checks), added in the order they apply."""
        ledger = cls()
        for act, payload, checks in sorted(
            acts, key=lambda a: (a[0].applicable_from or date.max, a[0].celex)
        ):
            ledger.add(act, payload, checks)
        return ledger

    # -------------------------------------------------------------- asking about dates

    def measure(self, measure_id: str) -> Measure:
        return self.cards[measure_id].measure

    def ends_after(self, measure_id: str) -> date | None:
        """The last day a measure is in force, if known: stated, or the day before its
        successor starts. None means open: "in force, expected to run ... unless a review
        is open"."""
        m = self.measure(measure_id)
        if m.valid_to is not None:
            return m.valid_to
        if m.superseded_by is not None:
            start = self.measure(m.superseded_by).valid_from
            if start is not None:
                return date.fromordinal(start.toordinal() - 1)
        return None

    def applies_on(self, measure_id: str, day: date) -> bool:
        """True if this measure (in its own stage) applies on that day."""
        m = self.measure(measure_id)
        if m.valid_from is None or day < m.valid_from:
            return False
        end = self.ends_after(measure_id)
        return end is None or day <= end

    def history(self, measure_id: str) -> list[Measure]:
        """The whole chain this measure belongs to, oldest first."""
        first = measure_id
        while first in self._previous:
            first = self._previous[first]
        chain = [self.measure(first)]
        while chain[-1].superseded_by is not None:
            chain.append(self.measure(chain[-1].superseded_by))
        return chain

    def stage_on(self, measure_id: str, day: date) -> Measure | None:
        """Which measure of this chain applies on that day. None if none does yet."""
        for m in self.history(measure_id):
            if self.applies_on(m.measure_id, day):
                return m
        return None

    def applying_on(self, day: date) -> list[Measure]:
        """Every measure that applies on that day, one per chain."""
        return [c.measure for mid, c in sorted(self.cards.items()) if self.applies_on(mid, day)]

    # -------------------------------------------------------------- later events (B-07)

    def add_event(
        self,
        celex: str,
        event_type: EventType,
        target_celex: str,
        effective_date: date | None,
        quote: str,
    ) -> MeasureEvent:
        """Record what a later act or notice does to the measure set by `target_celex`.

        Raises LedgerError when that measure is not in the ledger (for example an act older
        than our 24 months): the caller then sends the act to a person.
        """
        measure_id = self._by_celex.get(target_celex)
        if measure_id is None:
            raise LedgerError(f"{celex}: no measure from {target_celex} in the ledger")
        card = self.cards[measure_id]
        if any(e.celex == celex and e.event_type == event_type for e in card.events):
            raise LedgerError(f"{celex} is recorded on {measure_id} already")

        for_a_person = event_type in FOR_A_PERSON or effective_date is None
        event = MeasureEvent(
            measure_id=measure_id,
            celex=celex,
            event_type=event_type,
            effective_date=effective_date,
            quote=quote,
            needs_review=for_a_person,
        )
        card.events.append(event)

        update: dict[str, Any] = {"has_open_event": True}  # rule 4
        if for_a_person:
            update["needs_review"] = True  # rule 5: shown, not applied
        if event_type == "repealed" and effective_date is not None:
            # A stated date: the repeal applies from it, so the day before is the last day.
            update["valid_to"] = effective_date - timedelta(days=1)
            update["valid_to_basis"] = "stated"
            update["status"] = "repealed"
        elif event_type == "review_started" and card.measure.status == "in_force":
            update["status"] = "under_review"  # rule 3: still in force while it runs
        elif event_type == "suspended":
            update["status"] = "suspended"
        elif event_type == "reinstated" and card.measure.status == "suspended":
            update["status"] = "in_force"
        card.measure = card.measure.model_copy(update=update)
        return event

    def events_of(self, measure_id: str) -> list[MeasureEvent]:
        """Every event of the whole chain, by date (undated last)."""
        events = [e for m in self.history(measure_id) for e in self.cards[m.measure_id].events]
        return sorted(events, key=lambda e: (e.effective_date or date.max, e.celex))

    def status_on(self, measure_id: str, day: date) -> MeasureStatus | None:
        """The state of this chain on that day. None if no stage applies yet.

        Worked out from the stage that applies and the events dated on or before that day,
        so the answer is right on every date, not only today.
        """
        for m in self.history(measure_id):
            if m.valid_from is not None and day >= m.valid_from and m.status == "repealed":
                if m.valid_to is not None and day > m.valid_to:
                    return "repealed"
        stage = self.stage_on(measure_id, day)
        if stage is None:
            return None
        status: MeasureStatus = "registered_only" if stage.stage == "registration" else "in_force"
        for e in self.cards[stage.measure_id].events:
            if e.effective_date is None or e.effective_date > day:
                continue
            if e.event_type == "review_started" and status == "in_force":
                status = "under_review"
            elif e.event_type == "suspended":
                status = "suspended"
            elif e.event_type == "reinstated" and status == "suspended":
                status = "in_force"
        return status
