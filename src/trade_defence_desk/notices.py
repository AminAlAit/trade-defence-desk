"""Link notices to measures (B-13).

Lane B. Read first: docs/05_DATA_SCHEMA.md (table `notice`, rules 3 and 4) and
src/trade_defence_desk/ledger.py (add_event).

A notice can keep a measure alive (an expiry review) or put it under review (an interim
review). This module finds the measure a notice is about, by three things in the titles:

- the product: "imports of solar glass originating in ..." (the same rule as the exam's
  cases, `exam.case_key`);
- the country: "originating in the People's Republic of China";
- the kind of duty: anti-dumping (AD), or anti-subsidy / countervailing (CVD). Solar glass
  had both, and both got a review notice on the same day.

The measure must also apply on the day of the notice. When exactly one measure fits, the
notice is recorded on it as an event (`Ledger.add_event`): it then shows in the measure's
history, and an expiry review sets `under_review` (rule 3).

What is not linked, and why:
- A notice of the impending expiry of "certain anti-dumping measures": its title names no
  product. The products are in the notice's text, which we do not download. A person reads it.
- A notice that opens a new investigation: there is no measure yet. Early warnings are B-18.
- No measure fits: "no matching measure found in the acts we read". The desk does not read
  every act, so this says nothing beyond that.
- More than one measure fits: a person links it.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from trade_defence_desk.exam import case_key
from trade_defence_desk.ledger import EVENT_OF_TYPE, Ledger

# The notice types (from triage) that are about a measure already in force.
LINKABLE = {"expiry_review", "interim_review", "impending_expiry"}

# Country names as the titles write them, and their two-letter codes (ISO 3166).
COUNTRIES = {
    "people's republic of china": "CN",
    "china": "CN",
    "india": "IN",
    "indonesia": "ID",
    "malaysia": "MY",
    "thailand": "TH",
    "viet nam": "VN",
    "vietnam": "VN",
    "republic of korea": "KR",
    "korea": "KR",
    "taiwan": "TW",
    "türkiye": "TR",
    "turkey": "TR",
    "egypt": "EG",
    "russian federation": "RU",
    "russia": "RU",
    "brazil": "BR",
    "united states of america": "US",
    "japan": "JP",
    "oman": "OM",
    "pakistan": "PK",
    "saudi arabia": "SA",
    "united arab emirates": "AE",
    "ukraine": "UA",
    "belarus": "BY",
    "mexico": "MX",
    "argentina": "AR",
    "south africa": "ZA",
    "bosnia and herzegovina": "BA",
}


@dataclass(frozen=True)
class NoticeLink:
    """One notice and the measure it was linked to. Table `notice`."""

    celex: str
    title: str
    date: date
    notice_type: str
    linked_measure: str | None
    reason: str  # why it is linked, or why not, in one short sentence


def countries_in(title: str) -> set[str]:
    """The countries after 'originating in', as two-letter codes."""
    text = title.lower().replace("’", "'").replace("�", "'")
    start = text.find("originating in ")
    if start < 0:
        return set()
    words = text[start + len("originating in ") :]
    found = set()
    for name, code in sorted(COUNTRIES.items(), key=lambda kv: -len(kv[0])):
        if name in words:
            found.add(code)
            words = words.replace(name, " ")
    return found


def kind_of(title: str) -> str:
    """AD or CVD, from the words of a title."""
    lowered = title.lower()
    return "CVD" if "countervailing" in lowered or "anti-subsidy" in lowered else "AD"


def link_notice(
    ledger: Ledger, celex: str, title: str, notice_date: date, notice_type: str
) -> NoticeLink:
    """Find the one measure this notice is about, and record the notice on it."""

    def unlinked(reason: str) -> NoticeLink:
        return NoticeLink(celex, title, notice_date, notice_type, None, reason)

    if notice_type not in LINKABLE:
        return unlinked("not a notice about a measure in force")
    product = case_key(title)
    if product is None:
        return unlinked("the title names no product; a person reads the notice")
    countries = countries_in(title)
    if not countries:
        return unlinked("the title names no country we know; a person reads the notice")
    kind = kind_of(title)

    fits = [
        measure_id
        for measure_id, card in sorted(ledger.cards.items())
        if case_key(card.title) == product
        and card.measure.kind == kind
        and countries & set(card.measure.origin_countries)
        and ledger.applies_on(measure_id, notice_date)
    ]
    if not fits:
        return unlinked("no matching measure found in the acts we read")
    if len(fits) > 1:
        return unlinked(f"{len(fits)} measures fit; a person links it")

    measure_id = fits[0]
    target = ledger.measure(measure_id).legal_act_celex
    ledger.add_event(celex, EVENT_OF_TYPE[notice_type], target, notice_date, title)
    return NoticeLink(
        celex, title, notice_date, notice_type, measure_id, f"{kind}, {product}, same country"
    )


def link_all(ledger: Ledger, store: Path) -> list[NoticeLink]:
    """Every notice in the store (index.csv and triage.csv), oldest first."""
    with (store / "index.csv").open(encoding="utf-8", newline="") as fh:
        index = {r["celex"]: r for r in csv.DictReader(fh)}
    with (store / "triage.csv").open(encoding="utf-8", newline="") as fh:
        types = {r["celex"]: r["act_type"] for r in csv.DictReader(fh) if r["kind"] == "notice"}
    notices = sorted(
        ((index[c], t) for c, t in types.items() if c in index),
        key=lambda rt: (rt[0]["date_document"], rt[0]["celex"]),
    )
    return [
        link_notice(
            ledger, row["celex"], row["title"], date.fromisoformat(row["date_document"]), kind
        )
        for row, kind in notices
    ]
