"""The synthetic importer: suppliers and purchase lines, with spelling variants and decoys.

Lane B. Issue B-09. Read first: docs/examples/README.md and
docs/examples/bergmann_purchase_lines.csv.

Run it once per importer (the seed fixes the result):

    uv run python -m trade_defence_desk.synthetic_importer

What is real and what is invented
---------------------------------
- Real: the acts, their product codes, their origin countries and the producer names in
  their duty tables. Acts in the sealed exam are skipped (this needs the exam key).
- Invented: the importers, every purchase, every euro amount, every quantity, every
  supplier that is not a producer in an act, and every spelling variant or sister company.
  Nothing here says anything about a real company beyond what the public act says.

What it writes, per importer
----------------------------
- `purchase_lines.csv`: the upload shape of docs/examples/bergmann_purchase_lines.csv, plus
  `quantity`, `quantity_unit` and `net_weight_kg` (lane C's PurchaseLine has them).
- `answers.csv`: why each line is there and what the desk should find. The desk never
  reads this file. It is for checking the desk, like build.csv for the name pairs.

The kinds of line
-----------------
About a third fall under a real act:

| kind | what it tests |
|---|---|
| hit | the producer's name exactly as the act writes it |
| hit_spelling | an invoice-style spelling of that name |
| trader | bought from a trading company; the invoice names the real producer |
| dispatched_elsewhere | made in the act's country, sent from another one: origin decides |
| lookalike | a made sister company: a different legal entity, so not the company's rate |

The rest are decoys:

| kind | what it tests |
|---|---|
| other_origin | a product code of an act, made in a country the act does not name |
| ex_code_no_taric | an "ex" code with no TARIC code on file: a person must look |
| unrelated | goods with no product code under any act we read |
"""

from __future__ import annotations

import argparse
import csv
import gzip
import random
import re
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree  # ty: ignore[missing-module-member]

from trade_defence_desk.exam import is_sealed
from trade_defence_desk.name_pairs import (
    LEGAL_FORM,
    clean_key,
    names_in_act,
    sister_company,
    spelling_variant,
)

STORE = Path("data/acts")
OUT = Path("data/synthetic")
EXAMPLE_LINES = Path("docs/examples/bergmann_purchase_lines.csv")

# The acts that set a duty with a company table.
DUTY_TYPES = {"provisional", "definitive", "definitive_expiry_review"}

# Country names as the acts write them, and their two-letter codes (ISO 3166).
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

COLUMNS = [
    "line_id",
    "description",
    "cn_code",
    "taric_code",
    "supplier_name",
    "supplier_country",
    "producer_name",
    "origin",
    "country_of_dispatch",
    "invoice_declaration_present",
    "annual_customs_value_eur",
    "in_transit_value_eur",
    "incoterm",
    "quantity",
    "quantity_unit",
    "net_weight_kg",
]
ANSWER_COLUMNS = ["line_id", "kind", "celex", "act_name", "under_act", "note"]

# [INVENTED] Trading companies, for lines bought through a trader.
TRADERS = [
    ("Harbourline Sourcing Ltd", "HK"),
    ("Eastgate Supply Chain Co Ltd", "HK"),
    ("Bluewater Import Services Ltd", "HK"),
    ("Silkroad Merchandise Trading Co Ltd", "CN"),
]

# [INVENTED] Countries to send goods through, and to make decoy goods in.
TRANSIT = ["MY", "TH", "AE", "TR"]

# [INVENTED] Goods with no product code under any act we read, and their makers.
UNRELATED = [
    ("Wooden plant labels, set of 50", "Greenleaf Crafts Co Ltd", "CN"),
    ("Watering cans, galvanised, 10 l", "Nordtin Metalworks Sp. z o.o.", "PL"),
    ("Bird feeders, bamboo", "Bamboo Hollow Trading JSC", "VN"),
    ("Garden kneeling pads, foam", "Softstep Rubber Industries Ltd", "TH"),
    ("Hanging baskets, coconut fibre lined", "Coir Line Exports Pvt Ltd", "IN"),
    ("LED string lights for patios", "Brightway Lighting Co Ltd", "CN"),
    ("Terracotta flower pots", "Alfareria Sol Naciente SL", "ES"),
    ("Hand trowels, wooden handle", "Toolwright Hardware Co Ltd", "TW"),
    ("Hammocks, cotton", "Rede Brasil Texteis Ltda", "BR"),
    ("Rain barrels, plastic, 200 l", "Aquastore Plastics Co Ltd", "CN"),
    ("Picnic blankets, waterproof backing", "Meadow Textiles Co Ltd", "CN"),
    ("Insect hotels, pine wood", "Forest Nest Woodcraft Sp. z o.o.", "PL"),
]


@dataclass
class Measure:
    """What the generator needs from one real act."""

    celex: str
    product: str  # the product, in the act's words, shortened
    origins: list[str]
    codes: list[tuple[str, str | None, bool]]  # (cn_code, taric_code, is_ex)
    names: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ reading the acts


def _text(root: etree._Element) -> str:
    return " ".join("".join(root.itertext()).split())


def operative_article_1(text: str) -> str | None:
    """Article 1(1): from 'HAS ADOPTED THIS REGULATION' to the start of paragraph 2."""
    start = text.find("HAS ADOPTED THIS REGULATION")
    if start < 0:
        return None
    part = text[start : start + 3000]
    end = re.search(r"\.\s*2\.\s", part)
    return part[: end.start() + 1] if end else part


def product_codes(article: str) -> list[tuple[str, str | None, bool]]:
    """The 8-digit CN codes, each with a TARIC code when the act gives one.

    A 6-digit code is skipped: an 8-digit code under it would be our guess. An "ex" code
    keeps its first matching TARIC code, so the line is clearly in scope.
    """
    cn_part = re.search(r"CN codes?(.*?)(?:\(TARIC|and originating|originating)", article)
    taric_part = re.search(r"\(TARIC codes?([^)]*)\)", article)
    if cn_part is None:
        return []
    tarics = (
        [re.sub(r"\D", "", t) for t in re.findall(r"\d{4} \d{2} \d{2} \d{2}", taric_part.group(1))]
        if taric_part
        else []
    )
    codes = []
    for ex, code in re.findall(r"(ex )?(\d{4} \d{2}(?: \d{2})?)\b", cn_part.group(1)):
        digits = code.replace(" ", "")
        if len(digits) != 8:
            continue
        taric = next((t for t in tarics if t.startswith(digits)), None)
        codes.append((digits, taric, bool(ex)))
    return codes


def origin_countries(article: str) -> list[str]:
    """The countries after 'originating in', as two-letter codes. Unknown names are left out."""
    match = re.search(r"originating in (.+?)(?:\.|,? and consigned| or | whether)", article)
    if match is None:
        return []
    words = match.group(1).lower().replace("’", "'").replace("�", "'")
    found = []
    for name, code in sorted(COUNTRIES.items(), key=lambda kv: -len(kv[0])):
        if name in words and code not in found:
            found.append(code)
            words = words.replace(name, " ")
    return found


def short_product(article: str) -> str:
    """'imports of certain X, whether or not ..., currently falling under' gives 'X'."""
    match = re.search(
        # ",\s": a comma inside a name such as "1,4-butanediol" does not end the product.
        r"imposed on imports of (?:certain )?(.+?)(?:,\s|\s+currently|\s+originating)",
        article,
    )
    return match.group(1).strip() if match else "goods"


def read_measures(store: Path) -> list[Measure]:
    """The duty acts we can build lines from: not sealed, with codes, origin and names."""
    with (store / "triage.csv").open(encoding="utf-8", newline="") as fh:
        celexes = [r["celex"] for r in csv.DictReader(fh) if r["act_type"] in DUTY_TYPES]
    measures = []
    for celex in sorted(celexes):
        path = store / f"{celex}.xhtml.gz"
        if not path.exists() or is_sealed(celex):
            continue
        root = etree.fromstring(gzip.decompress(path.read_bytes()))
        article = operative_article_1(_text(root))
        if article is None:
            continue
        codes = product_codes(article)
        origins = origin_countries(article)
        names = [n for cell in names_in_act(root) for n in cell]
        if codes and origins and names:
            measures.append(Measure(celex, short_product(article), origins, codes, names))
    return measures


# ------------------------------------------------------------------ making lines


@dataclass
class Line:
    row: dict[str, str]
    answer: dict[str, str]


def _money(rng: random.Random, low: int = 5_000, high: int = 400_000) -> int:
    """A yearly customs value, spread like real purchases: many small, few large."""
    value = int(low * (high / low) ** rng.random())
    return max(1000, round(value, -3))


def _amounts(rng: random.Random, value: int) -> dict[str, str]:
    in_transit = round(value * rng.choice([0, 0, 0, 0.05, 0.1, 0.15]), -2)
    price_per_kg = rng.choice([1.2, 1.8, 2.5, 3.5, 6.0, 9.0])
    kg = round(value / price_per_kg)
    return {
        "annual_customs_value_eur": str(value),
        "in_transit_value_eur": str(int(in_transit)),
        "incoterm": rng.choice(["FOB", "FOB", "CIF", "EXW"]),
        "quantity": str(kg),
        "quantity_unit": "kg",
        "net_weight_kg": str(kg),
    }


def _row(**values: str) -> dict[str, str]:
    return {c: values.get(c, "") for c in COLUMNS}


def _in_scope_code(rng: random.Random, m: Measure) -> tuple[str, str] | None:
    """A code that clearly falls under the act: a non-ex CN code, or an ex code with TARIC.

    None if the act has only ex codes without a TARIC code."""
    clear = [(cn, t) for cn, t, ex in m.codes if not ex or t]
    if not clear:
        return None
    cn, taric = rng.choice(clear)
    return cn, taric or ""


def make_line(
    kind: str, m: Measure | None, rng: random.Random, covered: dict[str, set[str]] | None = None
) -> Line | None:
    """One line of the given kind. None if this measure cannot give that kind.

    `covered` maps a CN code to every origin any act we read names for it, so an
    other_origin decoy never lands on a country that another act covers.
    """
    value = _money(rng)
    base = _amounts(rng, value)
    if kind == "unrelated":
        goods, maker, country = rng.choice(UNRELATED)
        row = _row(
            description=goods,
            supplier_name=maker,
            supplier_country=country,
            producer_name=maker,
            origin=country,
            country_of_dispatch=country,
            invoice_declaration_present="no",
            **base,
        )
        return Line(row, {"kind": kind, "under_act": "no", "note": "invented goods"})

    assert m is not None
    if len(m.origins) != 1:
        # The duty table does not say which producer is in which country, so a made line
        # could put a real producer in the wrong country. Only one-country acts are used.
        return None
    origin = m.origins[0]
    # One company per name: a cell the reader could not split holds two legal forms.
    single = [n for n in m.names if len(LEGAL_FORM.findall(n)) == 1]
    if not single:
        return None
    name = rng.choice(single)
    answer = {"kind": kind, "celex": m.celex, "act_name": name}

    if kind == "ex_code_no_taric":
        ex_codes = [cn for cn, _, ex in m.codes if ex]
        if not ex_codes:
            return None
        cn, taric = rng.choice(ex_codes), ""
    else:
        code = _in_scope_code(rng, m)
        if code is None:
            return None
        cn, taric = code

    supplier, supplier_country, producer = name, origin, name
    dispatch = origin
    declaration = rng.choice(["yes", "yes", "no"])

    if kind == "hit_spelling":
        producer = spelling_variant(name, rng)
        if producer is None:
            return None
        supplier = producer
    elif kind == "trader":
        supplier, supplier_country = rng.choice(TRADERS)
    elif kind == "dispatched_elsewhere":
        dispatch = rng.choice([c for c in TRANSIT if c not in m.origins])
    elif kind == "lookalike":
        producer = sister_company(name, rng)
        if producer is None:
            return None
        supplier = producer
        declaration = "no"
    elif kind == "other_origin":
        taken = (covered or {}).get(cn, set()) | set(m.origins)
        free = [c for c in TRANSIT if c not in taken]
        if not free:
            return None
        origin = rng.choice(free)
        dispatch, supplier_country = origin, origin
        place = rng.choice(["Anatolia", "Gulf", "Siam", "Straits"])
        producer = supplier = f"{place} {m.product.split()[0].title()} Industries Ltd"
        answer["act_name"] = ""
        declaration = "no"

    row = _row(
        description=m.product[:1].upper() + m.product[1:],
        cn_code=cn,
        taric_code=taric,
        supplier_name=supplier,
        supplier_country=supplier_country,
        producer_name=producer,
        origin=origin,
        country_of_dispatch=dispatch,
        invoice_declaration_present=declaration,
        **base,
    )
    answer["under_act"] = {
        "other_origin": "no",
        "ex_code_no_taric": "unsure",
    }.get(kind, "yes")
    answer["note"] = {
        "hit": "the name as the act writes it",
        "hit_spelling": "same legal entity, invoice spelling [INVENTED]",
        "trader": "supplier is a trader [INVENTED]; producer on the invoice is real",
        "dispatched_elsewhere": "origin decides, not the country of dispatch",
        "lookalike": "a made sister company [INVENTED]: not the company's rate",
        "other_origin": (
            "no matching measure found in the acts we read for this origin [INVENTED maker]"
        ),
        "ex_code_no_taric": "an ex code with no TARIC code on file: a person must look",
    }[kind]
    return Line(row, answer)


# The mix of a generated importer. About a third under a real act.
UNDER_ACT = ["hit", "hit_spelling", "trader", "dispatched_elsewhere", "lookalike"]
DECOYS = ["other_origin", "ex_code_no_taric"]


def invented_names(line: Line) -> list[str]:
    """The names on this line that we made up, not read in an act."""
    kind = line.answer["kind"]
    if kind == "trader":
        return [line.row["supplier_name"]]
    if kind in ("lookalike", "other_origin", "unrelated"):
        return [line.row["producer_name"]]
    return []


def _invents_a_real_name(line: Line, real: set[str]) -> bool:
    return any(clean_key(n) in real for n in invented_names(line))


def generate(measures: list[Measure], n_lines: int, seed: int, start: int = 1) -> list[Line]:
    """n_lines lines, numbered from L{start}. Fixed seed, so the same input gives the same lines."""
    if not measures:
        raise ValueError("no measures to build lines from")
    rng = random.Random(seed)
    covered: dict[str, set[str]] = {}
    for m in measures:
        for cn, _, _ in m.codes:
            covered.setdefault(cn, set()).update(m.origins)
    n_under = round(n_lines / 3)
    n_decoy = round(n_lines / 6)
    kinds = [UNDER_ACT[i % len(UNDER_ACT)] for i in range(n_under)]
    kinds += [DECOYS[i % len(DECOYS)] for i in range(n_decoy)]
    kinds += ["unrelated"] * (n_lines - len(kinds))
    rng.shuffle(kinds)

    # An invented name must never be the name of a real company in an act.
    real = {clean_key(n) for m in measures for n in m.names}

    lines = []
    for kind in kinds:
        line = None
        for _ in range(50):  # try other measures until one can give this kind
            m = None if kind == "unrelated" else rng.choice(measures)
            line = make_line(kind, m, rng, covered)
            if line is not None and not _invents_a_real_name(line, real):
                break
            line = None
        if line is None:
            raise ValueError(f"no measure can give a line of kind {kind}")
        lines.append(line)
    for i, line in enumerate(lines, start=start):
        line.row["line_id"] = line.answer["line_id"] = f"L{i:02d}"
    return lines


def example_lines(path: Path) -> list[Line]:
    """Bergmann's nine lines from the worked examples, kept as they are."""
    with path.open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    return [
        Line(
            _row(**row),
            {
                "line_id": row["line_id"],
                "kind": "example",
                "note": "from docs/examples; the examples give the answer",
            },
        )
        for row in rows
    ]


def write(lines: list[Line], folder: Path) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    for name, columns, key in (
        ("purchase_lines.csv", COLUMNS, "row"),
        ("answers.csv", ANSWER_COLUMNS, "answer"),
    ):
        with (folder / name).open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(
                fh, fieldnames=columns, lineterminator="\n", extrasaction="ignore"
            )
            writer.writeheader()
            for line in lines:
                writer.writerow({c: getattr(line, key).get(c, "") for c in columns})


# [INVENTED] The importers. Bergmann keeps its nine example lines and gets more.
IMPORTERS = {
    "bergmann": {"seed": 20261202, "lines": 30, "examples": True},
    "muster_import": {"seed": 20261203, "lines": 25, "examples": False},
}


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m trade_defence_desk.synthetic_importer")
    parser.add_argument("--store", type=Path, default=STORE)
    parser.add_argument("--out", type=Path, default=OUT)
    args = parser.parse_args(argv)

    measures = read_measures(args.store)
    print(f"{len(measures)} duty acts with codes, origin and company names.")
    for importer, spec in IMPORTERS.items():
        fixed = example_lines(EXAMPLE_LINES) if spec["examples"] else []
        made = generate(measures, spec["lines"] - len(fixed), spec["seed"], start=len(fixed) + 1)
        lines = fixed + made
        write(lines, args.out / importer)
        under = sum(line.answer.get("under_act") == "yes" for line in made)
        print(f"{importer}: {len(lines)} lines, {under} of the generated ones under a real act.")


if __name__ == "__main__":
    main()
