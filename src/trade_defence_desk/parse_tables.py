"""
Reads the duty table from the operative part of an act. Python only, no model.

One DutyRow per TARIC additional code. A "See Annex" row becomes one row per company in
that annex. A grouped cell gives one row with several names. Tables in the reasons are
never read, so the 57,5 underselling margin in 2026/2393 can't leak in.

An act with several origins gives each row its country: from a "Country" column, or from
the line above each country's table. An act with one origin leaves it empty.

Anything it doesn't recognise raises ValueError, so the act goes to a person. It never
guesses a row. An act without duty rows (a registration) gives an empty list.
"""

from __future__ import annotations

import re

from lxml import etree  # ty: ignore[missing-module-member]

from trade_defence_desk.contracts.lane_a import DutyRow
from trade_defence_desk.contracts.lane_b import RateCategory
from trade_defence_desk.countries import codes_in, country_code
from trade_defence_desk.normalise import X, annex_parts, number_of, numbered, text_of, to_decimal

CODE_HEADER = "taric additional code"
PARAGRAPH = re.compile(r"\d{3}\.\d{3}|art_\d+")
CODE = re.compile(r"[A-Z0-9]{4}")
SEE_ANNEX = re.compile(r"see annex(?: ([IVXL]+|\d+))?", re.IGNORECASE)
LISTED_IN_ANNEX = re.compile(r"listed in (?:the )?annex(?: ([IVXL]+|\d+))?\b", re.IGNORECASE)
# Quote marks around a cell of a quoted table, as in an amendment; U+FFFD is one that broke.
QUOTES = "\"'" + "".join(chr(c) for c in (0x201C, 0x201D, 0x201E, 0x2018, 0x2019, 0xFFFD))
RATE = re.compile(r"(\d+(?:,\d+)?) ?%?")
NAMES_A_RATE = re.compile(r"rates? of the [a-z -]{0,40}duty", re.IGNORECASE)
COUNTRY_WIDE = re.compile(
    r"rates? of the (?:definitive|provisional) (?:anti-dumping|countervailing) duty .*?"
    r"shall be (\d+(?:,\d+)?) ?%",
    re.IGNORECASE,
)
# A rate column in money, not in %: "(EUR per kg)", "(euro per tonne)", "(€/tonne)".
CURRENCY = re.compile(r"€|\b(?:eur|euros?|usd|ecu)\b", re.IGNORECASE)
IN_BRACKETS = re.compile(r"\(([^)]*)\)")
# Rows that stand for a group, not a company: refused unless the kind is known.
OTHER_ROW = re.compile(
    r"\b(?:other|others|remaining|any|non-?sampled|not sampled|non-?cooperating)\b|companies",
    re.IGNORECASE,
)
# A footnote marker left as text: "China (1)", "Foo Ltd *", or a paragraph "(*)" alone.
FOOTNOTE = re.compile(r"\s*(?:\(\*?\d*\)|\*+)$")
# How a company name ends, so a cell with several paragraphs is read as several companies
# only when each one ends like a company: an address line is not a name (review, 8 Dec).
LEGAL_FORM = re.compile(
    r"\b(?:co|ltd|limited|corp|corporation|company|inc|incorporated|llc|lp|plc|gmbh|ag|sa|sae|"
    r"spa|srl|bv|nv|jsc|pjsc|ojsc|tbk|bhd|pte|kft|oy|ab|as|group|industries|industry)\.?$",
    re.IGNORECASE,
)


def _rows(table: etree._Element) -> list[etree._Element]:
    body = table.find(f"{X}tbody")
    return list((body if body is not None else table).findall(f"{X}tr"))


def _cells(row: etree._Element) -> list[etree._Element]:
    return row.findall(f"{X}td")


def _grid(rows: list[etree._Element]) -> list[list[etree._Element]]:
    """
    The cells of each row. A cell that spans rows, like a country, counts in each of them.
    """
    spans: dict[int, list] = {}  # column: [cell, rows still to cover]
    grid = []
    for row in rows:
        own, cells, col = iter(_cells(row)), [], 0
        while True:
            if col in spans:
                cell, left = spans[col]
                if left == 1:
                    del spans[col]
                else:
                    spans[col][1] -= 1
            else:
                cell = next(own, None)
                if cell is None:
                    break
                if int(cell.get("rowspan") or 1) > 1:
                    spans[col] = [cell, int(cell.get("rowspan")) - 1]
            cells.append(cell)
            col += 1
        grid.append(cells)
    return grid


def _column(header: list[str], *words: str) -> int:
    for i, cell in enumerate(header):
        if all(w in cell.lower() for w in words):
            return i
    raise ValueError(f"no column with {words} in header {header}")


def _rate_column(header: list[str]) -> int:
    """
    The rate column: marked "%" as in 2026/2393, or named after the duty as in 2026/1063.
    """
    for word in ("%", "duty"):
        found = [i for i, cell in enumerate(header) if word in cell.lower()]
        if len(found) == 1:
            return found[0]
        if found:
            raise ValueError(f"{len(found)} columns with {word!r} in header {header}")
    raise ValueError(f"no rate column in header {header}")


def _amount_unit(head: str) -> str | None:
    """
    "EUR per kg" when the rate column holds fixed amounts, as in 2025/4. None for percentages.
    A column that names both % and a currency is not ours to read.
    """
    if not CURRENCY.search(head):
        return None
    if "%" in head:
        raise ValueError(f"a rate column with both % and an amount: {head!r}")
    bracket = next((b for b in IN_BRACKETS.findall(head) if CURRENCY.search(b)), None)
    return " ".join((bracket or head).split())


def _country_column(header: list[str]) -> int | None:
    found = [i for i, cell in enumerate(header) if cell.lower().startswith("country")]
    if len(found) > 1:
        raise ValueError(f"{len(found)} country columns in header {header}")
    return found[0] if found else None


def _lead_in_country(table: etree._Element) -> str | None:
    """
    The country named in the text just above the table, as in "(a) China:". Nearest text
    first, up to the table before it. None when that text names no country, or several.
    """
    text, node = "", table
    while node is not None and not PARAGRAPH.fullmatch(node.get("id") or ""):
        for before in node.itersiblings(preceding=True):
            if not isinstance(before.tag, str):
                continue
            if any(_is_duty_table(t) for t in before.iter(f"{X}table")):
                return None
            text = f"{text_of(before)} {text}"
            if codes := codes_in(text):
                return codes.pop() if len(codes) == 1 else None
        node = node.getparent()
    return None


def _names(cell: etree._Element) -> list[str]:
    """
    A grouped cell holds one small table per name, a dash in front (2026/2393), or one
    paragraph per name (2026/1823). Else the cell is the name.
    """
    inner = cell.findall(f".//{X}table")
    if inner:
        return [text_of(_cells(_rows(table)[0])[-1]) for table in inner]
    lines = [FOOTNOTE.sub("", text_of(p)) for p in cell.findall(f"{X}p")]
    paragraphs = [t for t in lines if t]
    if len(paragraphs) > 1:
        # Full stops are left out, so "S.A." reads as SA.
        if not all(LEGAL_FORM.search(p.rstrip(" ,;").replace(".", "")) for p in paragraphs):
            raise ValueError(f"a cell with lines that are not all company names: {paragraphs}")
        return [p.rstrip(" ,;") for p in paragraphs]
    if paragraphs:
        return paragraphs
    return [FOOTNOTE.sub("", text_of(cell))]


def _category(label: str, see_annex: bool) -> RateCategory:
    low = label.lower()
    # "All other imports", or "All imports originating in country concerned" when a
    # country has no named company (Mexico in 2026/801)
    if low.startswith(("all other", "all imports")):
        return "residual"
    if low.startswith("other cooperating") or see_annex:
        return "cooperating_not_sampled"
    # A kind of row we don't know, like "Others" or "Remaining exporting producers". A name
    # may hold "Company" ("Sunsweet Public Company Limited", 2026/347), so only whole words
    # and the plural count.
    if low.startswith("all ") or OTHER_ROW.search(low):
        raise ValueError(f"unknown kind of row: {label!r}")
    return "individual"


def _is_duty_table(table: etree._Element) -> bool:
    rows = _rows(table)
    # the outer table only; its header cells may sit in small tables of their own
    return (
        table.get("class") == "oj-table" and bool(rows) and CODE_HEADER in text_of(rows[0]).lower()
    )


def _article_paragraph_id(el: etree._Element) -> str:
    article = paragraph = None
    for up in [el, *el.iterancestors()]:
        id_ = up.get("id") or ""
        if paragraph is None and re.fullmatch(r"\d{3}\.\d{3}", id_):
            paragraph = int(id_.split(".")[1])
        if re.fullmatch(r"art_\d+", id_):
            article = int(id_.split("_")[1])
            break
    if article is None:
        raise ValueError("duty table outside an article")
    return f"art_{article}.{paragraph or 1}"


def rate_fields(rate_text: str, unit: str | None = None) -> dict:
    """
    A simple percentage becomes rate_pct. Anything else goes to a person, as written. So does
    a fixed amount, like "0,74" in a column headed "(EUR per kg)": it is not a percentage.
    """
    if unit:
        text = f"{rate_text} {unit}"
        return {"rate_text": rate_text, "formula_text": text, "needs_review": True}
    number = RATE.fullmatch(rate_text)
    if number:
        return {"rate_pct": to_decimal(number.group(1)), "rate_text": number.group(1)}
    return {"rate_text": rate_text, "formula_text": rate_text, "needs_review": True}


def _annex_rows(
    root: etree._Element,
    which: str | None,
    rate_text: str,
    country: str | None,
    unit: str | None = None,
) -> list[DutyRow]:
    """
    The companies listed in the annex a "See Annex" row points at, all at that row's rate
    and country.
    """
    annexes = numbered(root, "anx")
    if which:
        n = number_of(which.upper())
        annexes = [(k, a) for k, a in annexes if k == n]
    if len(annexes) != 1:
        raise ValueError(f"'See Annex {which or ''}' fits {len(annexes)} annexes")
    n, annex = annexes[0]

    found = []
    for p, part in enumerate(annex_parts(annex), start=1):
        tables = [part] if etree.QName(part).localname == "table" else part.findall(f".//{X}table")
        found += [(p, t) for t in tables if _is_duty_table(t)]
    if len(found) != 1:
        raise ValueError(f"annex {n} has {len(found)} tables with TARIC additional codes")
    p, table = found[0]

    # The grid, as in the duty table: a country cell may span many rows (2025/1342).
    grid = _grid(_rows(table))
    header = [text_of(c) for c in grid[0]]
    name_col, code_col = _column(header, "name"), _column(header, "taric")
    country_col = _country_column(header)
    countries: set[str | None] = set()
    out = []
    for cells in grid[1:]:
        if len(cells) != len(header):
            raise ValueError(f"annex {n}: a row with {len(cells)} cells, header has {len(header)}")
        if country_col is not None:
            name = FOOTNOTE.sub("", text_of(cells[country_col]))
            if (listed := country_code(name)) is None:
                raise ValueError(f"annex {n}: not a country we know: {name!r}")
            countries.add(listed)
            if country is not None and listed != country:
                continue  # this annex also lists another country's companies
        code = text_of(cells[code_col])
        if not CODE.fullmatch(code):
            raise ValueError(f"annex {n}: not a TARIC additional code: {code!r}")
        out.append(
            DutyRow(
                taric_additional_code=code,
                origin_country=country,
                category="cooperating_not_sampled",
                names=_names(cells[name_col]),
                section_id=f"anx_{n}.{p}",
                **rate_fields(rate_text, unit),
            )
        )
    if country is None and len(countries) > 1:
        raise ValueError(f"annex {n} lists several countries, the row names none")
    if not out:
        raise ValueError(f"annex {n}: the table has no companies")
    return out


def _table_rows(root: etree._Element, table: etree._Element) -> list[DutyRow]:
    section_id = _article_paragraph_id(table)
    grid = _grid(_rows(table))
    header = [text_of(c) for c in grid[0]]
    code_col = _column(header, "taric")
    rate_col = _rate_column(header)
    unit = _amount_unit(header[rate_col])
    country_col = _country_column(header)
    labels = [i for i in range(len(header)) if i not in (code_col, rate_col, country_col)]
    if not labels:
        raise ValueError(f"{section_id}: no company column in header {header}")
    label_col, lead_in = labels[0], _lead_in_country(table)
    out: list[DutyRow] = []
    above: str | None = None  # an empty country cell repeats the one above (2025/1505)
    for cells in grid[1:]:
        if len(cells) != len(header):
            raise ValueError(
                f"{section_id}: a row with {len(cells)} cells, header has {len(header)}"
            )
        label, rate_text, code = (
            text_of(cells[label_col]),
            text_of(cells[rate_col]),
            text_of(cells[code_col]).strip(QUOTES).strip(),
        )
        country = lead_in
        if country_col is not None:
            name = FOOTNOTE.sub("", text_of(cells[country_col]))  # "China (1)"
            if not name and above is not None:
                country = above
            elif (country := country_code(name)) is None:
                raise ValueError(f"{section_id}: not a country we know: {name!r}")
            above = country
        see_annex = SEE_ANNEX.fullmatch(code.strip("() "))  # "(see annex)" in 2026/347
        if not code and not see_annex:
            # "Other cooperating companies listed in the Annex", code cell empty (2025/261)
            see_annex = LISTED_IN_ANNEX.search(label)
        category = _category(label, bool(see_annex))
        if see_annex:
            number = RATE.fullmatch(rate_text)
            rate = number.group(1) if number else rate_text
            out += _annex_rows(root, see_annex.group(1), rate, country, unit)
            continue
        if not CODE.fullmatch(code):
            raise ValueError(f"{section_id}: not a TARIC additional code: {code!r}")
        out.append(
            DutyRow(
                taric_additional_code=code,
                origin_country=country,
                category=category,
                names=[] if category == "residual" else _names(cells[label_col]),
                section_id=section_id,
                **rate_fields(rate_text, unit),
            )
        )
    return out


def _country_wide(operative: etree._Element) -> list[DutyRow]:
    """
    One rate for the whole country and no company table, as in 2026/2311.
    """
    found = []
    for div in operative.iter(f"{X}div"):
        if re.fullmatch(r"\d{3}\.\d{3}", div.get("id") or ""):
            text = text_of(div)
            found += [(div, m, text) for m in COUNTRY_WIDE.finditer(text)]
    if len(found) > 1:
        raise ValueError("more than one country-wide rate, a person reads this act")
    if not found:
        return []
    div, match, text = found[0]
    # "shall be 10 % for Foo and 20 % for all others" is a list, not one rate (review, 8 Dec)
    rest = text[match.end() :].split(". ")[0]
    if "%" in rest or rest.lstrip().lower().startswith("for "):
        raise ValueError("a sentence with several rates, a person reads this act")
    rate_text = match.group(1)
    return [
        DutyRow(
            category="country_wide",
            rate_pct=to_decimal(rate_text),
            rate_text=rate_text,
            section_id=_article_paragraph_id(div),
        )
    ]


def parse_duty_rows(raw: bytes) -> list[DutyRow]:
    """
    All duty rows of the act's operative part, in the order the act gives them.
    """
    root = etree.fromstring(raw)
    enacting = root.xpath("//*[@id='enc_1']")
    if not enacting:
        raise ValueError("no operative part (enc_1) in this file")
    operative = enacting[0]

    rows: list[DutyRow] = []
    for table in operative.iter(f"{X}table"):
        if _is_duty_table(table):
            rows += _table_rows(root, table)
    if not rows:
        rows = _country_wide(operative)

    countries = {row.origin_country for row in rows}
    if len(countries - {None}) > 1 and None in countries:
        raise ValueError("an act with several origins, and some rows have no country")
    if len(countries - {None}) == 1:  # one origin: the act says it once, for all rows
        rows = [row.model_copy(update={"origin_country": None}) for row in rows]

    # Two tables, like an anti-dumping and a countervailing one (2025/1985), can give one
    # code two rates. Which one applies is not for Python to pick.
    rates: dict[tuple, set] = {}
    for row in rows:
        if row.taric_additional_code:
            key = (row.taric_additional_code, row.origin_country)
            # "10,0" and "10" are one rate; compare the numbers where there are numbers
            rate = row.rate_pct if row.rate_pct is not None else row.rate_text
            rates.setdefault(key, set()).add(rate)
    if any(len(found) > 1 for found in rates.values()):
        raise ValueError("one TARIC additional code with two rates, a person reads this act")

    text = text_of(operative)
    if not rows and (CODE_HEADER in text.lower() or NAMES_A_RATE.search(text)):
        raise ValueError("the articles name a duty, but no rate was read")
    return rows
