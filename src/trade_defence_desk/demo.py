"""
The M2 demo as plain functions: an act read by parser and model, a planted slip, and what
the act would cost a made-up importer. The page is demo_app.py. Start it with:

    uv run --env-file .env tdd demo

Python computes every number on the page. The model only reads the act, and only quoted
words the verifier found in the act are shown as its reading (AI rule 1).
"""

from __future__ import annotations

import html
import os
import re
import tempfile
import time
import urllib.request
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from trade_defence_desk import extract
from trade_defence_desk.acts import open_act
from trade_defence_desk.combine import Outcome, combine
from trade_defence_desk.contracts.lane_a import ActSection, DutyRow
from trade_defence_desk.contracts.lane_c import PurchaseLine
from trade_defence_desk.demo_parts import NameMatch, Scope
from trade_defence_desk.normalise import SAMPLE_ACTS, normalise
from trade_defence_desk.planted import Plant, apply

REPO = Path(__file__).resolve().parents[2]
DEFAULT_ACT = "32026R2393"
KIND = {
    "individual": "named company",
    "cooperating_not_sampled": "other cooperating (annex)",
    "residual": "all other imports",
    "country_wide": "the whole country",
}
ACCEPTS = {"identical", "very_likely"}  # name tiers the desk accepts without a person


# ------------------------------------------------------------------ setup


def load_env(path: Path = REPO / ".env") -> None:
    """
    The router address and token from .env, if the shell did not pass them.
    """
    if not path.exists():
        return
    for line in path.read_text(encoding="utf-8").splitlines():
        key, sep, value = line.partition("=")
        if sep and key.strip() and not line.lstrip().startswith("#"):
            os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def router_up(timeout: float = 3) -> bool:
    """
    Does the AI Router answer its health check? Never shows the address.
    """
    url = os.environ.get("ROUTER_URL", "")
    if not url or not os.environ.get("ROUTER_TOKEN"):
        return False
    health = url.rstrip("/").removesuffix("/v1") + "/health"
    try:
        with urllib.request.urlopen(health, timeout=timeout) as response:
            return response.status == 200
    except Exception:  # any failure means offline; never show the address in a traceback
        return False


# ------------------------------------------------------------------ the act


@dataclass(frozen=True)
class Act:
    celex: str
    raw: bytes
    sections: list[ActSection]

    @property
    def number(self) -> str:
        return f"{self.celex[1:5]}/{int(self.celex[6:])}"

    def section(self, section_id: str) -> ActSection | None:
        return next((s for s in self.sections if s.section_id == section_id), None)

    def place(self, section_id: str) -> str:
        """
        Where a section sits, as a reader says it: 'art_1.2' is Article 1(2).
        """
        kind, _, number = section_id.partition("_")
        first, _, part = number.partition(".")
        if kind == "tit":
            return "the title"
        if kind == "rct":
            return f"recital {first}"
        if kind == "art":
            section = self.section(section_id)
            numbered = section is not None and section.text.startswith(f"{part}.")
            return f"Article {first}({part})" if numbered else f"Article {first}"
        if kind == "anx":
            several = any(s.section_id.startswith("anx_2") for s in self.sections)
            name = f"Annex {first}" if several else "the Annex"
            return f"{name}, part {part}" if part else name
        return section_id


def demo_acts() -> list[str]:
    """
    The sample acts, the only ones the demo opens. 2026/2393 first.
    """
    found = sorted(p.name.split(".")[0] for p in SAMPLE_ACTS.glob("*.xhtml.gz"))
    return sorted(found, key=lambda celex: celex != DEFAULT_ACT)


def load(celex: str) -> Act:
    if celex not in demo_acts():
        raise ValueError(f"{celex} is not a sample act")
    raw = open_act(celex)
    return Act(celex, raw, normalise(raw, celex))


# ------------------------------------------------------------------ the model's reading


@dataclass(frozen=True)
class Reading:
    answer: dict
    live: bool
    seconds: float

    @property
    def served(self) -> str:
        return ", ".join(self.answer.get("served") or [self.answer.get("model") or "?"])


class LiveFailed(Exception):
    """The live read gave no usable answer; the page falls back to the recorded one."""


def recorded(act: Act) -> Reading | None:
    answer = extract.cached(act.celex, act.sections, cache=REPO / extract.CACHE)
    if answer is None:
        return None
    return Reading(answer, False, (answer.get("latency_ms") or 0) / 1000)


def read_live(act: Act) -> Reading:
    """
    The model reads the act now, through the AI Router. Never from the cache.
    """
    start = time.perf_counter()
    with tempfile.TemporaryDirectory() as fresh:
        try:
            answer, _ = extract.ask(act.celex, act.sections, cache=Path(fresh), exam=False)
        except extract.MissingKey:
            raise LiveFailed("no AI Router address or token on this laptop") from None
        except extract.WrongModel as e:
            raise LiveFailed(f"the AI Router {e}, so the answer does not count") from None
        except Exception as e:
            raise LiveFailed(f"the AI Router gave no answer ({type(e).__name__})") from None
    return Reading(answer, True, time.perf_counter() - start)


def check(act: Act, answer: dict | None) -> Outcome:
    """
    Parser rows, checked against the model's reading, every quote looked up in the act.
    """
    try:
        model = extract.to_extraction(answer) if answer else None
    except ValueError:
        model = None
    return combine(act.celex, act.raw, act.sections, model)


def differences(first: dict, second: dict) -> list[str]:
    """
    Where two readings of the same act differ, field by field. Empty when they agree.
    """
    a, b = first["reading"], second["reading"]

    def rows(reading: dict) -> set:
        return {
            (
                r.get("taric_additional_code"),
                r.get("rate_text"),
                tuple(sorted(r.get("names") or [])),
            )
            for r in reading.get("duty_rows") or []
        }

    def value(item: dict | None) -> str | None:
        return item["value"] if item else None

    out = []
    if rows(a) != rows(b):
        changed = max(len(rows(a) - rows(b)), len(rows(b) - rows(a)))
        out.append(f"duty rows: {changed} differ")
    for field in ("stage", "product_text", "applies_from_rule", "previous_act"):
        if value(a.get(field)) != value(b.get(field)):
            out.append(
                f"{field.replace('_', ' ')}: {value(a.get(field))!r} or {value(b.get(field))!r}"
            )
    for field in ("cn_codes", "origins"):
        if sorted(str(value(i)) for i in a.get(field) or []) != sorted(
            str(value(i)) for i in b.get(field) or []
        ):
            out.append(field.replace("_", " "))
    return out


# ------------------------------------------------------------------ the duty table


@dataclass(frozen=True)
class RowView:
    index: int
    code: str
    company: str
    kind: str
    rate: str
    accepted: bool
    reason: str
    section_id: str
    names: tuple[str, ...]
    rate_text: str
    category: str


def _company(row: DutyRow) -> str:
    if row.category == "residual":
        return "All other imports"
    if row.category == "country_wide":
        return "All imports from the country"
    return " / ".join(row.names)


def rate_label(row: DutyRow) -> str:
    return f"{row.rate_text}\u00a0%" if row.rate_pct is not None else row.rate_text


def rows(outcome: Outcome) -> list[RowView]:
    if outcome.extraction is None:
        return []
    out = []
    for i, row in enumerate(outcome.extraction.duty_rows):
        mine = [c for c in outcome.checks if c.field_path.startswith(f"duty_rows[{i}].")]
        amber = [c.detail for c in mine if c.amber]
        out.append(
            RowView(
                index=i,
                code=row.taric_additional_code or "none",
                company=_company(row),
                kind=KIND.get(row.category, row.category),
                rate=rate_label(row),
                accepted=bool(mine) and not amber,
                reason="; ".join(amber),
                section_id=row.section_id,
                names=tuple(row.names),
                rate_text=row.rate_text,
                category=row.category,
            )
        )
    return out


@dataclass(frozen=True)
class FieldView:
    label: str
    value: str
    quote: str | None
    section_id: str | None
    found: bool


FIELDS = {
    "stage": "Kind of duty",
    "product_text": "Product",
    "origins": "Origin",
    "cn_codes": "Product codes (CN)",
    "applies_from_rule": "Applies from",
    "previous_act": "Follows the act",
}


def fields(outcome: Outcome) -> list[FieldView]:
    """
    The model's other fields, each with its quote and whether the act holds that quote.
    """
    if outcome.extraction is None:
        return []
    out = []
    for field, label in FIELDS.items():
        item = getattr(outcome.extraction, field)
        items = item if isinstance(item, list) else [item] if item else []
        if not items:
            continue
        checks = [c for c in outcome.checks if re.fullmatch(rf"{field}(\[\d+\])?", c.field_path)]
        out.append(
            FieldView(
                label=label,
                value=", ".join(i.value for i in items),
                quote=items[0].quote,
                section_id=items[0].section_id,
                found=bool(checks) and all(c.status == "quote_found" for c in checks),
            )
        )
    return out


@dataclass(frozen=True)
class Tally:
    rows: int
    rows_agree: int
    quotes: int
    quotes_found: int
    accepted: bool


def tally(outcome: Outcome) -> Tally:
    views = rows(outcome)
    quoted = [c for c in outcome.checks if c.quote]
    return Tally(
        rows=len(views),
        rows_agree=sum(v.accepted for v in views),
        quotes=len(quoted),
        quotes_found=sum(c.status == "quote_found" for c in quoted),
        accepted=outcome.accepted,
    )


def highlight(text: str, needles: list[str]) -> str:
    """
    The paragraph as safe HTML, with each needle marked.
    """
    out = html.escape(text)
    for needle in sorted({n for n in needles if n}, key=len, reverse=True):
        safe = html.escape(needle)
        out = out.replace(safe, f"<mark>{safe}</mark>")
    return out


# The act's own words that open a fallback row of its duty table.
OPENS = {"residual": "All other imports", "cooperating_not_sampled": "Other cooperating companies"}
DASH = "\u2014"  # the act's list dash, between two names of one company group


def table_lines(text: str, starts: list[str]) -> list[str]:
    """
    A section's text with one table row per line: a break before the first of each start.
    """
    cuts = sorted({i for s in starts if s and (i := text.find(s)) > 0})
    out = []
    for a, b in zip([0, *cuts], [*cuts, len(text)], strict=True):
        piece = text[a:b].strip().strip(DASH).strip().replace(f" {DASH} ", " / ")
        if piece:
            out.append(piece)
    return out


def quotes(act: Act, views: list[RowView], row: RowView) -> list[tuple[str, list[str]]]:
    """
    Where a row comes from: its section, one table row per line, as safe HTML with the row
    marked. An annex row has its rate in the article, so that section comes too.
    """
    opener = OPENS.get(row.category)
    ids = [row.section_id]
    for v in views:
        section = act.section(v.section_id)
        if opener and v.section_id not in ids and section and opener in section.text:
            ids.append(v.section_id)
    anchors = [*row.names, *([opener] if opener else [])]
    needles = [*anchors, row.rate_text, row.code if row.code != "none" else ""]
    out = []
    for sid in ids:
        section = act.section(sid)
        if section is None:
            continue
        starts = [v.names[0] for v in views if v.section_id == sid and v.names]
        lines = table_lines(section.text, [*starts, *OPENS.values()])
        marked = [
            highlight(line, needles if not anchors or any(a in line for a in anchors) else [])
            for line in lines
        ]
        out.append((sid, marked))
    return out


# ------------------------------------------------------------------ the planted slip


def swapped(rate_text: str) -> str:
    """
    The slip a tired reader makes: '39,8' becomes '38,9'.
    """
    digits = [i for i, ch in enumerate(rate_text) if ch.isdigit()]
    if len(digits) < 2:
        return rate_text + "0"
    a, b = digits[-2], digits[-1]
    chars = list(rate_text)
    chars[a], chars[b] = chars[b], chars[a]
    out = "".join(chars)
    return (
        out
        if out != rate_text
        else rate_text[:a] + str((int(rate_text[a]) + 1) % 10) + rate_text[a + 1 :]
    )


def plant(answer: dict, code: str, now: str) -> dict:
    """
    A copy of the model's answer with one rate changed, as in the planted-error test.
    """
    model_rows = answer["reading"]["duty_rows"]
    j = next(i for i, r in enumerate(model_rows) if r.get("taric_additional_code") == code)
    slip = Plant(
        id="STAGE",
        by="lane_b",
        celex=answer["celex"],
        field=f"duty_rows[{j}].rate_text",
        was=model_rows[j]["rate_text"],
        now=now,
        expect_caught=True,
        why="a slip planted on stage",
    )
    return apply(answer, slip)


# ------------------------------------------------------------------ what is at stake


@dataclass(frozen=True)
class Stake:
    line: PurchaseLine
    scope: Scope
    match: NameMatch | None
    rate: str  # what the page shows, like "39,8 % to 48,1 %"
    low: Decimal | None
    high: Decimal | None
    note: str
    counted: bool  # in the totals


@dataclass(frozen=True)
class Question:
    """
    One item of the decisions list. Kinds are lane C's QuestionKind values (C-05).
    """

    kind: str
    about: str
    question: str
    at_stake: Decimal | None


def cost(value: Decimal, row: DutyRow) -> Decimal:
    """
    Value times the row's rate, in whole euros. Only rows with a plain rate get here.
    """
    if row.rate_pct is None:
        raise ValueError(f"{row.taric_additional_code}: the rate is not a plain percentage")
    return (value * row.rate_pct / 100).quantize(Decimal(1), rounding=ROUND_HALF_UP)


def euros(amount: Decimal | None) -> str:
    return "" if amount is None else f"{amount:,.0f}\u00a0euros"  # no break before euros


def between(low: Decimal | None, high: Decimal | None) -> str:
    if low is None or high is None:
        return ""
    return euros(low) if low == high else f"{low:,.0f} to {euros(high)}"


def span(stake: Stake) -> str:
    return between(stake.low, stake.high)


def _fallback(duty_rows: list[DutyRow]) -> DutyRow | None:
    """
    The rate for anyone not named: 'all other imports', or one rate for the whole country.
    """
    for category in ("country_wide", "residual"):
        found = [r for r in duty_rows if r.category == category and r.rate_pct is not None]
        if len(found) == 1:
            return found[0]
    return None


def stakes(
    lines: list[PurchaseLine],
    duty_rows: list[DutyRow],
    scope_of,
    best,
    no_rows: str = "This act sets no duty rate.",
) -> tuple[list[Stake], list[Question]]:
    """
    What the act would cost each line at last year's volumes, and what a person must decide.
    The rules are those of example 06: a range until a person settles the open question.
    """
    fallback = _fallback(duty_rows)
    named = [r for r in duty_rows if r.names]
    by_name = {name: r for r in named for name in r.names}
    out, questions = [], []
    for line in lines:
        scope = scope_of(line)
        value = line.annual_customs_value_eur
        if scope.status == "out_of_scope":
            out.append(Stake(line, scope, None, "", None, None, scope.text, False))
            continue
        if not duty_rows:  # an act with no duty table sets no rate: nothing to ask
            out.append(Stake(line, scope, None, "", None, None, no_rows, False))
            continue
        if fallback is None:
            note = "No rate for all other imports was read: a person reads the table."
            out.append(Stake(line, scope, None, "", None, None, note, False))
            questions.append(Question("measure_needs_review", line.line_id, note, None))
            continue

        if fallback.category == "country_wide":
            match, row = None, fallback
            low = high = cost(value, row)
            rate, note = rate_label(row), "One rate for every company from this country."
        else:
            match = best(line.producer_name, list(by_name))
            row = by_name.get(match.name) if match.name else None
            if row is not None and row.rate_pct is None:  # sum 8: not a plain percentage
                note = f"The rate for {match.name} is not a plain percentage: a person reads it."
                out.append(Stake(line, scope, match, rate_label(row), None, None, note, False))
                questions.append(Question("measure_needs_review", line.line_id, note, None))
                continue
            if row is None:  # no name in the act: the rate for all other imports
                low = high = cost(value, fallback)
                rate, note = rate_label(fallback), "No name in the act matches: all other imports."
            else:
                pair = sorted([cost(value, row), cost(value, fallback)])
                low, high = pair
                rate = f"{rate_label(row)} to {rate_label(fallback)}"
                if match.tier not in ACCEPTS:
                    note = f"Is {line.producer_name} the same legal entity as {match.name}?"
                    questions.append(Question("same_legal_entity", line.line_id, note, high - low))
                elif row.category != "individual":
                    note = "Does the annex rate also need the invoice declaration? Not settled."
                    questions.append(
                        Question("invoice_declaration", line.line_id, note, high - low)
                    )
                elif not line.invoice_declaration_present:
                    note = "Ask the supplier for the invoice declaration."
                    questions.append(
                        Question("invoice_declaration", line.line_id, note, high - low)
                    )
                else:
                    low = high = cost(value, row)
                    rate, note = rate_label(row), "Name confirmed, declaration on the invoice."

        if scope.status == "unsure":  # not counted until a person says it is covered
            questions.append(Question("outside_scope", line.line_id, scope.text, high))
            out.append(Stake(line, scope, match, rate, low, high, scope.text, False))
        else:
            out.append(Stake(line, scope, match, rate, low, high, note, True))
    return out, questions


def followed_by(act: Act) -> str | None:
    """
    The sample act whose reading names this act as the one it follows: '2026/2393'.
    """
    for celex in demo_acts():
        if celex == act.celex:
            continue
        later = load(celex)
        reading = recorded(later)
        previous = (reading.answer["reading"].get("previous_act") or {}) if reading else {}
        if previous.get("value") == act.number:
            return later.number
    return None


def no_sums(act: Act, outcome: Outcome | None, later: str | None) -> str | None:
    """
    Why this act's duties are not summed, or None when they are (example 06, sum 8).
    """
    extraction = outcome.extraction if outcome else None
    if extraction is None or not extraction.duty_rows:
        title = act.section("tit")
        if title is not None and "registration" in title.text.lower():
            return (
                "Imports are registered: duty may be collected later. This act sets no rate "
                "yet, so nothing is summed."
            )
        return "This act sets no duty rate, so there is nothing to sum for it."
    if extraction.stage is not None and extraction.stage.value == "provisional":
        if later:
            return (
                f"This act set a provisional duty. Regulation (EU) {later} follows it with a "
                "definitive duty: pick that act in the sidebar for the sums."
            )
        return "This act sets a provisional duty. The sums here use definitive duties only."
    return None


REFUSED = "the parser could not read the table: "


def why_not_summed(act: Act, outcome: Outcome | None, later: str | None = None) -> str | None:
    """
    As no_sums, but a table the parser refused says the parser's own reason.
    """
    for reason in outcome.reasons if outcome else []:
        if reason.startswith(REFUSED):
            why = reason.removeprefix(REFUSED).removesuffix(", a person reads this act")
            return (
                f"The parser could not read the table: {why}. A person reads this act. "
                "No euros are summed until then."
            )
    return no_sums(act, outcome, later)


def totals(found: list[Stake]) -> tuple[Decimal, Decimal]:
    low = high = Decimal(0)
    for s in found:
        if s.counted and s.low is not None and s.high is not None:
            low, high = low + s.low, high + s.high
    return low, high


def pending(found: list[Stake]) -> tuple[int, Decimal]:
    """
    Lines not counted until a person says the act covers them, and their top end together.
    """
    count, high = 0, Decimal(0)
    for s in found:
        if s.scope.status == "unsure" and s.high is not None:
            count, high = count + 1, high + s.high
    return count, high


def table_questions(outcome: Outcome) -> list[Question]:
    """
    What the act's own reading leaves to a person: amber checks, or no table at all.
    """
    out = []
    for c in outcome.checks:
        if c.amber:
            kind = "parser_model_disagree" if c.status == "failed" else "field_not_verified"
            out.append(Question(kind, c.field_path, c.detail or "not verified", None))
    if not outcome.checks:
        out += [Question("field_not_verified", outcome.celex, r, None) for r in outcome.reasons]
    return out


def decision_list(questions: list[Question]) -> list[Question]:
    """
    The questions that move the most money first (example 06, sum 3).
    """
    return sorted(
        questions, key=lambda q: q.at_stake if q.at_stake is not None else Decimal(-1), reverse=True
    )
