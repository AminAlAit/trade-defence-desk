"""
Parser drafts: a first label file for a practice act, filled from what Python can read.

The practice set may be labelled from a draft; the sealed exam never is, and the guard in
acts.py keeps it that way. A draft is a start, not an answer. The labeller checks every
value against the act, fills what is empty, and keeps `labelled_from: parser draft`.
A draft never overwrites a file that exists.
"""

from __future__ import annotations

import csv
import re
from datetime import date, datetime
from pathlib import Path

import yaml

from trade_defence_desk.acts import NotOnPracticeList, open_act
from trade_defence_desk.contracts.lane_a import ActSection
from trade_defence_desk.labels import APPLIES_FROM
from trade_defence_desk.normalise import normalise
from trade_defence_desk.parse_tables import parse_duty_rows
from trade_defence_desk.practice import PRACTICE_SET
from trade_defence_desk.store import duty_basis
from trade_defence_desk.triage import triage

LABELS = Path("data/evaluation/practice/labels")

SIGNED = re.compile(r"\bof (\d{1,2} [A-Z][a-z]+ \d{4})\b")
ORIGIN = re.compile(r"originating in (?:the )?(.+?)(?:,? following |,? subject to |, as |$)")
# Country names that hold an "and", kept whole when origins are split.
WHOLE = ("Bosnia and Herzegovina", "Trinidad and Tobago", "Antigua and Barbuda")
PRODUCT = re.compile(r"imports (?:into the Union )?of (.+?),")
CN = re.compile(r"(ex )?(\d{4}(?: \d{2}){0,2})\b")
TARIC = re.compile(r"\(TARIC codes? ([^)]*)\)")
TARIC_CODE = re.compile(r"\d{4} \d{2} \d{2} \d{2}")


def _signed(title: str) -> date | None:
    found = SIGNED.search(title)
    return datetime.strptime(found.group(1), "%d %B %Y").date() if found else None


def _origins(title: str) -> list[str]:
    found = ORIGIN.search(title)
    if not found:
        return []
    text = found.group(1)
    for name in WHOLE:
        text = text.replace(name, name.replace(" and ", "_and_"))
    names = re.split(r", (?:and )?| and (?:the )?", text)
    return [name.replace("_and_", " and ") for name in names]


def cn_codes(text: str) -> list[dict]:
    """
    The CN codes of Article 1(1), each with the TARIC code that extends it, if one does.
    """
    start = text.find("CN code")
    if start < 0:
        return []
    part = text[start:]
    taric_list = TARIC.search(part)
    taric = TARIC_CODE.findall(taric_list.group(1)) if taric_list else []
    listed = re.split(r"\(TARIC| originating|; |\. ", part)[0]
    codes = []
    for ex, code in CN.findall(listed):
        extends = [t for t in taric if t.replace(" ", "").startswith(code.replace(" ", ""))]
        codes.append({"code": code, "ex": bool(ex), "taric": extends[0] if extends else None})
    return codes


def _product(article_1: str) -> dict | None:
    found = PRODUCT.search(article_1)
    if not found:
        return None
    return {"text_starts_with": found.group(1), "cn_codes": cn_codes(article_1), "exclusions": []}


def _applies_from(sections: list[ActSection]) -> str | None:
    for s in sections:
        for rule, words in APPLIES_FROM.items():
            if s.kind == "article" and words in s.text:
                return rule
    return None


def _company_rows(raw: bytes) -> tuple[list[dict], str | None]:
    """
    The parser's rows in label form, or no rows and the parser's reason.
    """
    try:
        rows = parse_duty_rows(raw)
    except Exception as e:  # any crash: the labeller writes the rows
        return [], str(e) if isinstance(e, ValueError) else repr(e)
    return [
        {
            "code": row.taric_additional_code,
            "category": row.category,
            "rate": row.formula_text or row.rate_text,
            "formula": row.formula_text is not None,
            "names": row.names,
        }
        for row in rows
    ], None


def draft(celex: str, labeller: str) -> tuple[dict, str | None]:
    """
    The draft label for one act, and why the parser gave no rows (None if it did).
    """
    raw = open_act(celex)
    sections = normalise(raw, celex)
    title = next((s.text for s in sections if s.kind == "title"), "")
    article_1 = next((s.text for s in sections if s.section_id == "art_1.1"), "")
    rows, problem = _company_rows(raw)
    try:
        base = duty_basis(sections)
    except ValueError:
        base = None
    countervailing = "countervailing" in (title + article_1).lower() or "2016/1037" in article_1
    label = {
        "celex": celex,
        "act_type": triage(celex, title).act_type,
        "kind": "CVD" if countervailing else "AD",
        "date_document": _signed(title),
        "date_publication": None,
        "applicable_from_rule": _applies_from(sections),
        "product": _product(article_1),
        "origins": _origins(title),
        "duty_base": base,
        "company_rows": rows,
        "conditions": {
            "invoice_declaration_required": None,
            "invoice_declaration_article": None,
            "invoice_declaration_text": None,
            "provisional_amounts": None,
            "provisional_act": None,
            "retroactive_collection": None,
            "registration_act": None,
            "new_exporter_clause": None,
        },
        "labelled_by": labeller,
        "labelled_from": "parser draft",
        "minutes_spent": None,
    }
    return label, problem


def write_draft(celex: str, labeller: str, folder: Path = LABELS) -> Path | None:
    """
    Write the draft as <celex>.<labeller>.yaml. None if that file exists already.
    """
    path = folder / f"{celex}.{labeller}.yaml"
    if path.exists():
        return None
    label, problem = draft(celex, labeller)
    header = [
        f"# Parser draft for {celex}, for {labeller}. Check every value against the act,",
        f"# fill what is empty, then run: uv run tdd labels check {path.as_posix()}",
    ]
    if problem:
        header.append(f"# The parser could not read the duty table ({problem}).")
        header.append("# Write company_rows by hand.")
    folder.mkdir(parents=True, exist_ok=True)
    body = yaml.safe_dump(label, sort_keys=False, allow_unicode=True)
    path.write_text("\n".join(header) + "\n\n" + body, encoding="utf-8")
    return path


def assigned() -> dict[str, list[str]]:
    """
    Who labels which act, from the committed practice set.
    """
    if not PRACTICE_SET.exists():
        return {}
    with PRACTICE_SET.open(encoding="utf-8", newline="") as f:
        return {row["celex"]: row["labelled_by"].split() for row in csv.DictReader(f)}


def run(celexes: list[str], labeller: str | None) -> int:
    """
    Write drafts for the named acts, or for the whole practice set. Returns 1 on any problem.
    """
    who = assigned()
    if not celexes and not who:
        print(f"no practice set at {PRACTICE_SET} yet. Name the acts to draft.")
        return 1
    problems = 0
    for celex in celexes or list(who):
        names = [labeller] if labeller else who.get(celex, [])
        if not names:
            print(f"{celex}: nobody is assigned; pass --labeller")
            problems += 1
            continue
        for name in names:
            try:
                path = write_draft(celex, name)
            except NotOnPracticeList as e:
                print(f"{celex}: {e}")
                problems += 1
                break
            print(f"wrote {path}" if path else f"kept {LABELS / f'{celex}.{name}.yaml'}, it exists")
    return 1 if problems else 0
