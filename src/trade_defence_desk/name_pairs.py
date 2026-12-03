"""Name test pairs for the name matcher. Lane B builds them, lanes A and C label them.

Backlog item X-15. See `docs/10_EVALUATION.md` ("Two sets of acts") and
`docs/examples/04_WHOSE_NAME_IS_IT.md` for the kinds of pair the set must contain.

Run it once:

    uv run python -m trade_defence_desk.name_pairs --out data/evaluation/name_pairs

Where the names come from
-------------------------
The company columns of the tables with TARIC additional codes, in the stored acts. Acts in
the sealed exam are skipped (`exam.is_sealed`). The collector is lenient: it is not the
duty parser and it never feeds the ledger. It only gathers names to make test pairs.

The kinds of pair
-----------------
- spelling_real: the same name, spelled differently in two real acts.
- spelling_made: a real name and a spelling we made from it (legal form, dots, case,
  hyphen, plural "s", a bracketed place). The made name is [INVENTED].
- lookalike: two different real names that look alike (same place, same last words).
- same_group: two real names from one grouped cell. Related, but separate legal entities.
- related_made: a real name and a made sister company that keeps its distinctive words.
  [INVENTED].
- unrelated: two real names chosen at random.

The kind is written to `build.csv`, apart from the pairs. Labellers do not open it.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import random
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path

from lxml import etree  # ty: ignore[missing-module-member]
from rapidfuzz import fuzz

from trade_defence_desk.exam import is_sealed

SEED = 20261130
X = "{http://www.w3.org/1999/xhtml}"

TARGET = {
    "spelling_real": 40,
    "spelling_made": 100,
    "lookalike": 80,
    "same_group": 40,
    "related_made": 35,
    "unrelated": 35,
}

LEGAL_FORM = re.compile(
    r"\b(co\.?,? ?ltd\.?|company limited|limited|ltd\.?|inc\.?|corp\.?|corporation|gmbh|"
    r"s\.?a\.?|s\.?p\.?a\.?|s\.?r\.?l\.?|jsc|ojsc|pjsc|llc|plc|pte\.? ?ltd\.?|sdn\.? ?bhd\.?|"
    r"pvt\.? ?ltd\.?|private limited|joint stock company|a\.?s\.?|ag|bv|nv|tbk|"
    r"company|co\.)(?=\W|$)",
    re.IGNORECASE,
)
_BULLET = re.compile(r"\s*[•–—·�]\s+|\s*;\s*")
_GROUP_LABEL = re.compile(r"^[^:]{2,60}\bgroup\s*:\s*", re.IGNORECASE)
_NOT_A_NAME = re.compile(r"^(all other|other cooperating|other companies|see annex)|%|^\d", re.I)
NAME_HEADER = ("compan", "name", "producer", "exporter", "manufacturer")
# Business words that invoices write with or without a plural "s".
PLURAL_WORDS = {
    "ceramic",
    "chemical",
    "material",
    "product",
    "nonwoven",
    "plastic",
    "textile",
    "electronic",
    "metal",
    "fastener",
    "tool",
    "fibre",
    "fiber",
    "industrie",
    "system",
}
PLACE_WORDS = {"county", "city", "province", "district"}
MAX_LOOKALIKE_PER_PLACE = 8


@dataclass
class Names:
    acts: dict[str, set[str]] = field(default_factory=lambda: defaultdict(set))
    groups: list[list[str]] = field(default_factory=list)


@dataclass(frozen=True)
class Pair:
    name_a: str
    name_b: str
    kind: str
    source_acts: str


# ------------------------------------------------------------------ collect


def text_of(el: etree._Element) -> str:
    return " ".join("".join(el.itertext()).split())


def clean_key(name: str) -> str:
    """The cleaning of example 04: lower case, no punctuation, no legal forms."""
    low = LEGAL_FORM.sub(" ", name.lower())
    low = re.sub(r"[^\w\s-]", " ", low)
    return " ".join(low.split())


def tidy(name: str) -> str:
    """Drop a short-name definition like ("Tienshan") and stray marks at the end."""
    name = re.sub(r"\s*\([“”\"'�][^)]*\)", "", name)
    return re.sub(r"[^\w.)]+$", "", name).strip(" -,:")


def split_cell(cell: str) -> list[str]:
    """A cell can hold a group: 'X group: - A Co., Ltd. - B Co., Ltd.'. Returns the names."""
    cell = _GROUP_LABEL.sub("", cell)
    parts = [tidy(p) for p in _BULLET.split(cell)]
    return [p for p in parts if is_name(p)]


def is_name(text: str) -> bool:
    """A plausible single company name: one legal form, a sane length, not a fallback row."""
    if not 5 <= len(text) <= 120 or _NOT_A_NAME.search(text.lower()):
        return False
    forms = LEGAL_FORM.findall(text)
    return 1 <= len(forms) <= 2 and " and " not in text.lower()


def _rows(table: etree._Element) -> list[etree._Element]:
    return table.findall(f"{X}tbody/{X}tr") or table.findall(f"{X}tr")


def names_in_act(root: etree._Element) -> list[list[str]]:
    """The names of each company cell in each table with TARIC additional codes."""
    cells = []
    for table in root.iter(f"{X}table"):
        rows = _rows(table)
        if not rows or "taric additional code" not in text_of(rows[0]).lower():
            continue
        header = [text_of(c).lower() for c in rows[0].findall(f"{X}td")]
        col = next((i for i, h in enumerate(header) if any(w in h for w in NAME_HEADER)), None)
        if col is None:
            continue
        for row in rows[1:]:
            tds = row.findall(f"{X}td")
            if len(tds) > col:
                found = split_cell(text_of(tds[col]))
                if found:
                    cells.append(found)
    return cells


def collect(store: Path) -> Names:
    names = Names()
    with (store / "index.csv").open(encoding="utf-8", newline="") as fh:
        celexes = [r["celex"] for r in csv.DictReader(fh) if r["kind"] != "notice"]
    for celex in sorted(celexes):
        path = store / f"{celex}.xhtml.gz"
        if is_sealed(celex) or not path.exists():
            continue
        root = etree.fromstring(gzip.decompress(path.read_bytes()))
        for cell in names_in_act(root):
            for name in cell:
                names.acts[name].add(celex)
            if len(cell) > 1:
                names.groups.append(cell)
    return names


# ------------------------------------------------------------------ made names

_FORM_SWAPS = [
    ("Co., Ltd.", "Co Ltd"),
    ("Co., Ltd.", "Company Limited"),
    ("Co., Ltd", "Co.,Ltd."),
    ("Co., Ltd", "CO., LTD"),
    ("Limited", "Ltd"),
    ("Corporation", "Corp."),
]
_SISTERS = ["Trading", "Import and Export", "New Materials", "International", "Holdings"]


def spelling_variant(name: str, rng: random.Random) -> str | None:
    """A spelling of the same legal entity, as an invoice might write it. None if none fits."""
    options = []
    for old, new in _FORM_SWAPS:
        if old in name:
            options.append(name.replace(old, new, 1))
    if "-" in name:
        options.append(name.replace("-", " ", 1))
    if "(" in name and ")" in name:
        options.append(" ".join(re.sub(r"\([^)]*\)", "", name).split()))
    words = name.split()
    for i, w in enumerate(words):
        low = w.lower()
        if low in PLURAL_WORDS:
            options.append(
                " ".join([*words[:i], w + ("S" if w.isupper() else "s"), *words[i + 1 :]])
            )
        elif low.endswith("s") and low[:-1] in PLURAL_WORDS:
            options.append(" ".join([*words[:i], w[:-1], *words[i + 1 :]]))
    options.append(name.upper())
    options.append(name.replace(".", "").replace(",", ""))
    options = [o for o in options if o != name]
    return rng.choice(options) if options else None


def sister_company(name: str, rng: random.Random) -> str | None:
    """A made related company: place and brand kept, the business words replaced."""
    if len(clean_key(name).split()) < 3:
        return None
    words = name.split()
    keep = 3 if len(words) > 3 and words[1].lower() in PLACE_WORDS else 2
    head = " ".join(words[:keep])
    sister = rng.choice(_SISTERS)
    form = "CO., LTD." if head.isupper() else "Co., Ltd."
    return f"{head} {sister.upper() if head.isupper() else sister} {form}"


# ------------------------------------------------------------------ pairs


def build_pairs(names: Names, seed: int = SEED) -> list[Pair]:
    rng = random.Random(seed)
    all_names = sorted(names.acts)
    acts = {n: ";".join(sorted(names.acts[n])) for n in all_names}
    by_key: dict[str, list[str]] = defaultdict(list)
    for n in all_names:
        by_key[clean_key(n)].append(n)
    used: set[frozenset[str]] = set()
    out: list[Pair] = []

    def add(a: str, b: str, kind: str, source: str) -> bool:
        pair = frozenset((a, b))
        if a == b or pair in used:
            return False
        used.add(pair)
        out.append(Pair(a, b, kind, source))
        return True

    def take(kind: str, candidates: list[tuple[str, str, str]]) -> None:
        rng.shuffle(candidates)
        n = 0
        for a, b, source in candidates:
            if n >= TARGET[kind]:
                break
            n += add(a, b, kind, source)

    real = [
        (v[i], v[j], f"{acts[v[i]]}|{acts[v[j]]}")
        for v in by_key.values()
        for i in range(len(v))
        for j in range(i + 1, len(v))
    ]
    take("spelling_real", real)

    made = []
    for n in all_names:
        variant = spelling_variant(n, rng)
        if variant and clean_key(variant) and variant not in names.acts:
            made.append((n, variant, f"{acts[n]}|INVENTED"))
    take("spelling_made", made)

    # Look-alikes: same first word (usually the place) and a close spelling. A few per place,
    # so one city full of ceramics makers does not fill the set.
    keys = sorted(k for k in by_key if k)
    per_place: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for i, ka in enumerate(keys):
        for kb in keys[i + 1 :]:
            if ka.split()[0] == kb.split()[0] and fuzz.ratio(ka, kb) >= 70:
                a, b = by_key[ka][0], by_key[kb][0]
                per_place[ka.split()[0]].append((a, b, f"{acts[a]}|{acts[b]}"))
    look = []
    for place in sorted(per_place):
        rng.shuffle(per_place[place])
        look += per_place[place][:MAX_LOOKALIKE_PER_PLACE]
    take("lookalike", look)

    group = []
    for cell in names.groups:
        for i in range(len(cell)):
            for j in range(i + 1, len(cell)):
                if clean_key(cell[i]) != clean_key(cell[j]):
                    group.append((cell[i], cell[j], f"{acts[cell[i]]}|{acts[cell[j]]}"))
    take("same_group", group)

    sisters = []
    for n in all_names:
        sister = sister_company(n, rng)
        if sister and clean_key(sister) not in by_key:
            sisters.append((n, sister, f"{acts[n]}|INVENTED"))
    take("related_made", sisters)

    unrelated = []
    for _ in range(TARGET["unrelated"] * 5):
        a, b = rng.sample(all_names, 2)
        if clean_key(a) and clean_key(b) and clean_key(a).split()[0] != clean_key(b).split()[0]:
            unrelated.append((a, b, f"{acts[a]}|{acts[b]}"))
    take("unrelated", unrelated)

    rng.shuffle(out)
    # Which name stands first should not give the kind away.
    return [
        p if rng.random() < 0.5 else Pair(p.name_b, p.name_a, p.kind, p.source_acts) for p in out
    ]


# ------------------------------------------------------------------ files


def write(pairs: list[Pair], out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    ids = [f"NP{i:03d}" for i in range(1, len(pairs) + 1)]
    with (out / "pairs.csv").open("w", encoding="utf-8", newline="\n") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["pair_id", "name_a", "name_b"])
        w.writerows([i, p.name_a, p.name_b] for i, p in zip(ids, pairs, strict=True))
    with (out / "labels_template.csv").open("w", encoding="utf-8", newline="\n") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["pair_id", "label", "note"])
        w.writerows([i, "", ""] for i in ids)
    with (out / "build.csv").open("w", encoding="utf-8", newline="\n") as fh:
        w = csv.writer(fh, lineterminator="\n")
        w.writerow(["pair_id", "kind", "source_acts"])
        w.writerows([i, p.kind, p.source_acts] for i, p in zip(ids, pairs, strict=True))


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m trade_defence_desk.name_pairs")
    parser.add_argument("--store", type=Path, default=Path("data/acts"))
    parser.add_argument("--out", type=Path, default=Path("data/evaluation/name_pairs"))
    args = parser.parse_args(argv)
    names = collect(args.store)
    pairs = build_pairs(names)
    write(pairs, args.out)
    counts = defaultdict(int)
    for p in pairs:
        counts[p.kind] += 1
    print(f"{len(names.acts)} names, {len(names.groups)} grouped cells, {len(pairs)} pairs")
    for kind, n in sorted(counts.items()):
        print(f"  {kind}: {n}")


if __name__ == "__main__":
    main()
