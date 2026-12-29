"""
The stage page as plain functions: a country, its importers, five acts fetched fresh, the
checks that run before the model answers, and the verdict once it has. No Streamlit here.

Acts come only from ALLOWED. The page never reads data/.
"""

from __future__ import annotations

import csv
import html
import io
import re
import time
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import cache
from pathlib import Path

import httpx
from lxml import etree  # ty: ignore[missing-module-member]

from trade_defence_desk import demo, demo_parts, ingest, parse_tables
from trade_defence_desk.combine import Outcome
from trade_defence_desk.contracts.lane_a import ActSection, DutyRow
from trade_defence_desk.contracts.lane_b import Measure
from trade_defence_desk.contracts.lane_c import PurchaseLine
from trade_defence_desk.demo_parts import NameMatch, RowProblem, Scope, Source
from trade_defence_desk.drafts import SIGNED
from trade_defence_desk.normalise import X, normalise
from trade_defence_desk.parse_tables import parse_duty_rows

REPO = Path(__file__).resolve().parents[2]
PURCHASES = REPO / "stage" / "purchases"
TIMEOUT = 15  # seconds; ingest.download_text waits 120, too long for a stage
HEADERS = {
    "Accept": "application/xhtml+xml",
    "Accept-Language": "eng",
    "User-Agent": "trade-defence-desk (student project)",
}


# ------------------------------------------------------------------ the catalogue


@dataclass(frozen=True)
class Country:
    code: str
    name: str
    active: bool


@dataclass(frozen=True)
class Company:
    key: str  # the CSV's name: lidl.csv
    name: str
    imports: str
    acts: tuple[str, ...]


@dataclass(frozen=True)
class StageAct:
    celex: str
    product: str
    origin: str  # from the catalogue, never from the model
    company: str
    before: Decimal | None = None  # the same kind of duty in force last year, in %
    before_text: str = ""  # where that comes from, in the act's own words
    note: str = ""  # what the euro box must also say about this act

    @property
    def number(self) -> str:
        return f"{self.celex[1:5]}/{int(self.celex[6:])}"


COUNTRIES = [
    Country("DE", "Germany", True),
    Country("FR", "France", False),
    Country("IT", "Italy", False),
    Country("NL", "Netherlands", False),
    Country("ES", "Spain", False),
]
COMPANIES = {
    "DE": [
        Company("lidl", "Lidl", "Thermal paper jumbo rolls", ("32026R2656", "32026R2311")),
        Company("basf", "BASF", "Furfuryl alcohol", ("32026R2647",)),
        Company("jack_wolfskin", "Jack Wolfskin", "Polyester stiffener sheet", ("32026R2393",)),
        Company("bmw", "BMW", "Car tyres", ("32026R2650",)),
    ]
}
ACTS = {
    a.celex: a
    for a in [
        StageAct(
            "32026R2656",
            "Lightweight thermal paper",
            "CN",
            "lidl",
            Decimal(0),
            "none in 2025; a provisional duty followed in 2026",
            "This act also applies the duty to registered imports from 10 May 2026.",
        ),
        StageAct(
            "32026R2311",
            "Heavyweight thermal paper",
            "KR",
            "lidl",
            Decimal("15.8"),
            "already in force, and this act keeps it",
        ),
        StageAct("32026R2647", "Furfuryl alcohol", "CN", "basf"),
        StageAct(
            "32026R2393",
            "Needle-punched polyester sheet",
            "CN",
            "jack_wolfskin",
            Decimal(0),
            "none in 2025; a provisional duty followed in May 2026",
        ),
        StageAct("32026R2650", "Car tyres", "CN", "bmw"),
    ]
}
ALLOWED = frozenset(ACTS)
ORIGINS = {"CN": "China", "KR": "Korea", "PK": "Pakistan"}


def guard(celex: str) -> StageAct:
    if celex not in ALLOWED:
        raise ValueError(f"{celex} is not one of the stage acts")
    return ACTS[celex]


def companies(country: str) -> list[Company]:
    return COMPANIES.get(country, [])


def company(key: str) -> Company:
    found = [c for group in COMPANIES.values() for c in group if c.key == key]
    if not found:
        raise ValueError(f"{key} is not a stage company")
    return found[0]


def all_acts() -> list[str]:
    """
    The five acts in stage order: company by company.
    """
    return [celex for c in companies("DE") for celex in c.acts]


KEY_WORDS = re.compile(
    r"subject to registration|shall be registered|\bregist(?:er|ered|ers|ration)\b"
    r"|definitive (?:anti-dumping|countervailing) duty|(?:anti-dumping|countervailing) dut(?:y|ies)"
    r"|\b\d{4} \d{2} \d{2}(?: \d{2})?\b|\b\d{1,3}(?:,\d+)? ?%",
    re.I,
)


def mark_key(text: str) -> str:
    """
    An act's text as safe HTML, with what matters marked: what it does, product codes, rates.
    """
    return KEY_WORDS.sub(lambda m: f"<mark>{m.group(0)}</mark>", html.escape(text))


# ------------------------------------------------------------------ the act, fetched now


@dataclass(frozen=True)
class Fetched:
    act: demo.Act
    title: str
    heading: str  # Commission Implementing Regulation (EU) 2026/2656
    date: str  # 3 December 2026, as the title says it
    rows: list[DutyRow]  # Python's own reading of the duty table
    refusal: str | None  # the parser's reason when it would not read the table
    seconds: float

    @property
    def celex(self) -> str:
        return self.act.celex

    @property
    def registration(self) -> bool:
        return "registration" in self.title.lower()


def fetch(celex: str) -> bytes:
    guard(celex)
    response = httpx.get(
        ingest.act_url(celex), headers=HEADERS, follow_redirects=True, timeout=TIMEOUT
    )
    response.raise_for_status()
    return response.content


def _heading(title: str) -> tuple[str, str]:
    found = SIGNED.search(title)
    if not found:
        return title, ""
    words = title[: found.start()].split()
    head = " ".join(w if w.startswith("(") or "/" in w else w.capitalize() for w in words)
    return head, found.group(1)


def prepare(celex: str, raw: bytes, seconds: float = 0.0) -> Fetched:
    """
    What the page shows before the model answers: title, date, and Python's duty table.
    """
    guard(celex)
    return read_act(celex, raw, seconds)


def read_act(celex: str, raw: bytes, seconds: float = 0.0) -> Fetched:
    """
    The same for any act, also one that is not in the catalogue above.
    """
    sections = normalise(raw, celex)
    title = next((s.text for s in sections if s.kind == "title"), "")
    heading, date = _heading(title)
    try:
        rows, refusal = parse_duty_rows(raw), None
    except Exception as e:  # any crash: a person reads the table, as in combine.py
        rows, refusal = [], str(e) if isinstance(e, ValueError) else repr(e)
    return Fetched(demo.Act(celex, raw, sections), title, heading, date, rows, refusal, seconds)


def fetch_and_prepare(celex: str) -> Fetched:
    start = time.perf_counter()
    raw = fetch(celex)
    return prepare(celex, raw, time.perf_counter() - start)


def python_table(fetched: Fetched) -> list[dict]:
    """
    Python's rows as the page lists them: code, company and the duty rate for it.
    """
    return [
        {
            "code": row.taric_additional_code or "none",
            "company": demo._company(row),
            "rate": demo.rate_label(row),
        }
        for row in fetched.rows
    ]


# ------------------------------------------------------------------ purchase lines


def producers(key: str) -> list[str]:
    """
    The producer names on a company's invoices.
    """
    rows = csv.DictReader(io.StringIO(purchases(key)))
    return [r["producer_name"] for r in rows if r.get("producer_name")]


def purchases(key: str) -> str:
    return (PURCHASES / f"{company(key).key}.csv").read_text(encoding="utf-8")


def measure(act: StageAct, sections: list[ActSection], title: str) -> Measure:
    """
    The measure card for Shiar's product check, built by hand: store.py only knows the samples.
    """
    registration = "registration" in title.lower()
    return Measure(
        measure_id=act.celex,
        kind="CVD" if "countervailing" in title.lower() else "AD",
        stage="registration" if registration else "definitive",
        product_text=next((s.text for s in sections if s.section_id == "art_1.1"), title),
        origin_countries=[act.origin],
        legal_act_celex=act.celex,
        status="registered_only" if registration else "in_force",
    )


# ------------------------------------------------------------------ checks before the model


@dataclass(frozen=True)
class LineCheck:
    line: PurchaseLine
    scope: Scope
    match: NameMatch | None  # None: no names in the act to compare with, or not covered


@dataclass(frozen=True)
class Checks:
    celex: str
    lines: list[LineCheck]
    problems: list[RowProblem]
    sources: list[Source]

    @property
    def covered(self) -> list[LineCheck]:
        return [c for c in self.lines if c.scope.status != "out_of_scope"]


@cache
def _matcher():
    return demo_parts.matcher()


def _scope(fetched: Fetched):
    act = ACTS[fetched.celex]
    card = measure(act, fetched.act.sections, fetched.title)
    return demo_parts.scope_check(
        fetched.celex, fetched.act.raw, fetched.act.sections, [act.origin], card
    )


def check(key: str, fetched: Fetched) -> Checks:
    """
    Shiar's row and product checks and Suma's name check on the company's lines, at once.
    The names come from Python's table, so nothing waits for the model.
    """
    guard(fetched.celex)
    lines, problems, row_source = demo_parts.check_rows(purchases(key), key)
    scope_of, scope_source = _scope(fetched)
    best, name_source = _matcher()
    names = [name for row in fetched.rows for name in row.names]
    out = []
    for line in lines:
        scope = scope_of(line)
        match = None
        if scope.status != "out_of_scope" and names:
            match = best(line.producer_name, names)
        out.append(LineCheck(line, scope, match))
    return Checks(fetched.celex, out, problems, [row_source, scope_source, name_source])


DUTY_HEAD = re.compile(r"definitive ([a-z-]+ duty) \(%\)", re.IGNORECASE)


@dataclass(frozen=True)
class Rate:
    rate: str  # as the act writes it: "24,01"
    place: str  # "Article 1(2)"
    duty: str  # the table's own heading: "countervailing duty"; "" if not found
    section_id: str = ""  # the section that has the rate word for word; "" if none


@dataclass(frozen=True)
class TwoRates:
    code: str
    names: tuple[str, ...]
    rates: tuple[Rate, ...]


def two_rates(act: demo.Act) -> list[TwoRates]:
    """
    Each TARIC additional code the act gives more than one rate, and where each rate stands.
    """
    try:
        root = etree.fromstring(act.raw)
    except Exception:  # the parser already failed on it; the plain message shows
        return []
    operative = root.xpath("//*[@id='enc_1']")
    if not operative:
        return []
    by_code: dict[str, list[DutyRow]] = {}
    for table in operative[0].iter(f"{X}table"):
        if parse_tables._is_duty_table(table):
            for row in parse_tables._table_rows(root, table):
                if row.taric_additional_code and row.rate_text:
                    by_code.setdefault(row.taric_additional_code, []).append(row)
    out = []
    for code, rows in by_code.items():
        if len({r.rate_pct if r.rate_pct is not None else r.rate_text for r in rows}) < 2:
            continue
        rates = tuple(_where(act, r.rate_text or "", code, r.section_id) for r in rows)
        out.append(TwoRates(code, tuple(rows[0].names), rates))
    return out


def _where(act: demo.Act, rate: str, code: str, section_id: str) -> Rate:
    """
    The section that has "24,01 88DW" word for word, and the duty named in its table heading.
    """
    part = section_id.split(".")[0]
    for s in act.sections:
        at = s.text.find(f"{rate} {code}")
        if at >= 0 and (s.section_id == part or s.section_id.startswith(part + ".")):
            heads = list(DUTY_HEAD.finditer(s.text, 0, at))
            duty = heads[-1].group(1).lower() if heads else ""
            return Rate(rate, act.place(s.section_id), duty, s.section_id)
    return Rate(rate, act.place(section_id), "")


def not_covered(checks: list[Checks]) -> list[PurchaseLine]:
    """
    Lines that none of the company's acts covers.
    """
    if not checks:
        return []
    out = {c.line.line_id: c.line for c in checks[0].lines}
    for found in checks:
        out = {
            c.line.line_id: c.line
            for c in found.lines
            if c.scope.status == "out_of_scope" and c.line.line_id in out
        }
    return list(out.values())


# ------------------------------------------------------------------ after the model


@dataclass(frozen=True)
class Verdict:
    celex: str
    status: str  # accepted, to_person or registered
    reason: str  # one line for the verdict band
    outcome: Outcome
    tally: demo.Tally
    rows: list[demo.RowView]
    stakes: list[demo.Stake]
    low: Decimal | None  # None when nothing is summed
    high: Decimal | None

    @property
    def counted(self) -> int:
        return sum(s.counted for s in self.stakes)

    @property
    def euros(self) -> str:
        return demo.between(self.low, self.high)


REGISTERED = "Registered: duty may be collected later."
DIFFER = (
    "The two reads do not agree on the duty table. A person reads this act. "
    "No euros are summed until then."
)
NO_ANSWER = (
    "The AI answer could not be used. A person reads this act. No euros are summed until then."
)


def before_cost(celex: str, stakes: list[demo.Stake]) -> Decimal:
    """
    The counted lines at last year's volumes and last year's rate of the same kind of duty.
    """
    rate = ACTS[celex].before or Decimal(0)
    return sum(
        (
            (s.line.annual_customs_value_eur * rate / 100).quantize(Decimal(1), ROUND_HALF_UP)
            for s in stakes
            if s.counted
        ),
        Decimal(0),
    )


def verdict(key: str, fetched: Fetched, answer: dict | None) -> Verdict:
    """
    The model's answer compared with Python's table, and what it would cost the company.
    """
    guard(fetched.celex)
    outcome = demo.check(fetched.act, answer)
    rows = outcome.extraction.duty_rows if outcome.extraction else []
    why = demo.why_not_summed(fetched.act, outcome)
    if outcome.accepted and not rows and fetched.registration:
        status, reason, no_rows = "registered", REGISTERED, REGISTERED
    elif outcome.accepted:
        status, reason, no_rows = "accepted", why or "", "This act sets no duty rate."
    else:
        refused = any(r.startswith(demo.REFUSED) for r in outcome.reasons)
        if outcome.extraction is None and not refused:
            why = NO_ANSWER
        status, reason = "to_person", why or DIFFER
        no_rows = "A person reads this act: no euros are summed."

    lines, _, _ = demo_parts.check_rows(purchases(key), key)
    scope_of, _ = _scope(fetched)
    best, _ = _matcher()
    stakes, _ = demo.stakes(lines, rows, scope_of, best, no_rows)
    low = high = None
    if status == "accepted" and rows:
        low, high = demo.totals(stakes)
    return Verdict(
        fetched.celex,
        status,
        reason,
        outcome,
        demo.tally(outcome),
        demo.rows(outcome),
        stakes,
        low,
        high,
    )
