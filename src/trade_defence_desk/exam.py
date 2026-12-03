"""The sealed exam: draw 25 acts by case, seal them, keep only fingerprints in the repo.

Lane B. Backlog item X-09. The owner of lane B is the exam keeper. See
`docs/10_EVALUATION.md` ("The exam: five rules") and `docs/08_LANES_AND_ROLES.md`.

Run it once, after the title rules (B-05) are frozen:

    uv run python -m trade_defence_desk.exam draw --out ../sealed_exam

What it does
------------
1. Reads the stored acts (`data/acts/index.csv`) and their types (`data/acts/triage.csv`).
2. Keeps the acts that go to full extraction: regulations and decisions, not notices,
   not safeguards.
3. Groups them into cases by the product named in the title. Rule 1 of the exam: whole
   cases go either to practice or to the exam, never split.
4. Some cases always stay in practice:
   - the cases of the two example acts, 2026/2393 and 2026/2311 (`docs/09_ROADMAP.md`);
   - cases with more than MAX_CASE_SIZE acts, so one case cannot fill the exam;
   - acts whose title names no product.
5. Shuffles the other cases with a fixed seed. Takes cases with a company-table type
   first, until at least MIN_TABLE_TYPE acts have such a type, then fills to EXAM_SIZE.
6. Writes the exam list OUTSIDE the repository, and only fingerprints into the repository.

"Company-table type" means provisional, definitive or definitive after an expiry review.
Not every such act has a company table (2026/2311 has none). The rule asks for at least 12
acts with a company table, so we aim for 15 and the keeper checks each act by eye.

The fingerprints are HMAC-SHA256 of the CELEX number, with a secret key. Only lanes B and C
hold the key, outside the repository. Without the key nobody can test which acts are in
the exam, not even by hashing all 356 CELEX numbers.

The key is read from the environment variable TDD_EXAM_KEY, or else from the file
~/.tdd/exam_key. It is 64 hex characters. Lane A never needs it: lane A works on the
practice set only.

An honest limit: the first fingerprint file (commit c0234a6, 30 Nov) used plain SHA-256.
It stays readable in git history, so for those acts "blind" rests on trust. See
`docs/10_EVALUATION.md`. The `rekey` command turned that file into keyed fingerprints:

    uv run python -m trade_defence_desk.exam rekey --list ../sealed_exam/sealed_exam.csv
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import hmac
import os
import random
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from trade_defence_desk.triage import RULES_VERSION

SEED = 20261127
EXAM_SIZE = 25
MIN_TABLE_TYPE = 15
MAX_CASE_SIZE = 5
TABLE_TYPES = frozenset({"provisional", "definitive", "definitive_expiry_review"})
PRACTICE_ACTS = frozenset({"32026R2393", "32026R2311"})

FINGERPRINTS = Path("data/sealed_exam_fingerprints.txt")
KEY_ENV = "TDD_EXAM_KEY"
KEY_FILE = Path.home() / ".tdd" / "exam_key"

_PRODUCT = re.compile(r"imports of (.+?),?\s+(?:originating in|from|consigned from)\s")
_LEADING = re.compile(r"^(?:certain|the)\s+")
_PARENS = re.compile(r"\s*\([^)]*\)")


@dataclass(frozen=True)
class Act:
    celex: str
    kind: str
    act_type: str
    route: str
    title: str


@dataclass(frozen=True)
class Draw:
    exam: list[Act]
    case_of: dict[str, str]
    table_type_count: int


# ------------------------------------------------------------------ cases


def case_key(title: str) -> str | None:
    """The product named in the title, in a plain form. None if the title names none.

    Brackets are dropped, so "wires of silico-manganese steel (welding wire)" and
    "wires of silico-manganese steel" are one case.
    """
    text = title.lower()
    for odd in ("�", "’", "`"):
        text = text.replace(odd, "'")
    match = _PRODUCT.search(text)
    if match is None:
        return None
    product = _PARENS.sub("", match.group(1))
    product = _LEADING.sub("", product.strip())
    return " ".join(product.split()) or None


class MissingKeyError(RuntimeError):
    """The exam key is not set. Only lanes B and C hold it."""


def exam_key() -> bytes:
    """The secret key, from TDD_EXAM_KEY or else from ~/.tdd/exam_key."""
    value = os.environ.get(KEY_ENV, "").strip()
    if not value and KEY_FILE.exists():
        value = KEY_FILE.read_text(encoding="utf-8").strip()
    if not value:
        raise MissingKeyError(
            f"no exam key: set {KEY_ENV} or write it to {KEY_FILE}. "
            "Only lanes B and C hold it; lane A works on the practice set only."
        )
    try:
        key = bytes.fromhex(value)
    except ValueError:
        raise MissingKeyError("the exam key must be hex characters") from None
    if len(key) < 32:
        raise MissingKeyError("the exam key must be at least 64 hex characters")
    return key


def fingerprint(celex: str, key: bytes | None = None) -> str:
    """HMAC-SHA256 of the CELEX number. Cannot be guessed without the key."""
    secret = exam_key() if key is None else key
    return hmac.new(secret, celex.encode("utf-8"), hashlib.sha256).hexdigest()


def _plain_sha256(celex: str) -> str:
    """The old, guessable fingerprint. Used only by `rekey` to check the old file."""
    return hashlib.sha256(celex.encode("utf-8")).hexdigest()


# ------------------------------------------------------------------ draw


def eligible(acts: list[Act]) -> list[Act]:
    return [a for a in acts if a.kind != "notice" and a.route == "full_extraction"]


def draw(acts: list[Act], seed: int = SEED) -> Draw:
    """Draw the exam. Same acts and same seed give the same exam."""
    pool = eligible(acts)
    cases: dict[str, list[Act]] = {}
    case_of: dict[str, str] = {}
    for act in sorted(pool, key=lambda a: a.celex):
        key = case_key(act.title)
        if key is None:
            continue
        cases.setdefault(key, []).append(act)
        case_of[act.celex] = key

    practice = {case_of[c] for c in PRACTICE_ACTS if c in case_of}
    candidates = sorted(
        key
        for key, members in cases.items()
        if key not in practice and len(members) <= MAX_CASE_SIZE
    )
    random.Random(seed).shuffle(candidates)

    def table_count(members: list[Act]) -> int:
        return sum(a.act_type in TABLE_TYPES for a in members)

    chosen: list[str] = []
    size = 0
    tables = 0
    # First pass: cases with company-table types, until there are enough of them.
    for key in candidates:
        if tables >= MIN_TABLE_TYPE:
            break
        members = cases[key]
        if table_count(members) and size + len(members) <= EXAM_SIZE:
            chosen.append(key)
            size += len(members)
            tables += table_count(members)
    # Second pass: fill up to the exam size, in the same order.
    for key in candidates:
        if size == EXAM_SIZE:
            break
        members = cases[key]
        if key not in chosen and size + len(members) <= EXAM_SIZE:
            chosen.append(key)
            size += len(members)
            tables += table_count(members)

    if size != EXAM_SIZE or tables < MIN_TABLE_TYPE:
        raise ValueError(f"draw failed: {size} acts, {tables} with a company-table type")

    exam = sorted((a for key in chosen for a in cases[key]), key=lambda a: a.celex)
    return Draw(exam=exam, case_of=case_of, table_type_count=tables)


# ------------------------------------------------------------------ files


def read_acts(store: Path) -> list[Act]:
    with (store / "index.csv").open(encoding="utf-8", newline="") as fh:
        titles = {r["celex"]: r["title"] for r in csv.DictReader(fh)}
    with (store / "triage.csv").open(encoding="utf-8", newline="") as fh:
        rows = list(csv.DictReader(fh))
    return [Act(r["celex"], r["kind"], r["act_type"], r["route"], titles[r["celex"]]) for r in rows]


def load_fingerprints(path: Path = FINGERPRINTS) -> frozenset[str]:
    if not path.exists():
        return frozenset()
    lines = path.read_text(encoding="utf-8").splitlines()
    return frozenset(line for line in lines if line and not line.startswith("#"))


def is_sealed(celex: str, path: Path = FINGERPRINTS) -> bool:
    """True if the act is in the sealed exam. Needs the exam key if an exam is sealed."""
    sealed = load_fingerprints(path)
    return bool(sealed) and fingerprint(celex) in sealed


def file_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def seal(store: Path, out: Path, fingerprints: Path, today: date) -> Draw:
    """Draw once and write the files. Refuses if a sealed exam already exists."""
    repo = Path.cwd().resolve()
    if out.resolve().is_relative_to(repo):
        raise ValueError(f"the exam list must live outside the repository, not in {out}")
    exam_file = out / "sealed_exam.csv"
    for existing in (exam_file, fingerprints):
        if existing.exists():
            raise FileExistsError(f"{existing} exists. The exam is drawn once.")

    key = exam_key()  # fail before drawing, not after writing the list
    acts = read_acts(store)
    result = draw(acts)
    triage_sha = file_sha256(store / "triage.csv")

    out.mkdir(parents=True, exist_ok=True)
    with exam_file.open("w", encoding="utf-8", newline="\n") as fh:
        writer = csv.writer(fh, lineterminator="\n")
        writer.writerow(["celex", "case", "act_type", "title"])
        for act in result.exam:
            writer.writerow([act.celex, result.case_of[act.celex], act.act_type, act.title])

    header = [
        HEADER_KEYED,
        f"# Drawn {today.isoformat()} by the exam keeper (lane B).",
        f"# Seed {SEED}; triage rules {RULES_VERSION}; triage.csv sha256 {triage_sha}.",
        f"# {len(result.exam)} acts. The list itself lives outside the repository.",
    ]
    lines = sorted(fingerprint(a.celex, key) for a in result.exam)
    fingerprints.parent.mkdir(parents=True, exist_ok=True)
    fingerprints.write_text("\n".join(header + lines) + "\n", encoding="utf-8", newline="\n")
    return result


HEADER_KEYED = (
    "# Sealed exam (X-09): HMAC-SHA256 of the CELEX number of each exam act, "
    "with a key held by lanes B and C."
)


def rekey(exam_list: Path, fingerprints: Path, today: date) -> int:
    """Turn plain SHA-256 fingerprints into keyed ones. Same exam, same acts.

    Checks first that the list outside the repository gives exactly the old fingerprints,
    so a wrong list can never replace the exam. Returns the number of acts.
    """
    key = exam_key()
    with exam_list.open(encoding="utf-8", newline="") as fh:
        celexes = [row["celex"] for row in csv.DictReader(fh)]
    old_lines = fingerprints.read_text(encoding="utf-8").splitlines()
    header = [line for line in old_lines if line.startswith("#")]
    old = {line for line in old_lines if line and not line.startswith("#")}

    if old == {fingerprint(c, key) for c in celexes}:
        raise FileExistsError(f"{fingerprints} is keyed already with this key")
    if len(celexes) != len(old) or old != {_plain_sha256(c) for c in celexes}:
        raise ValueError("the exam list does not match the fingerprint file; nothing changed")

    header = [HEADER_KEYED if i == 0 else line for i, line in enumerate(header)]
    header.append(
        f"# Rekeyed {today.isoformat()}: the plain SHA-256 file of the first commit stays in "
        "git history (docs/10_EVALUATION.md)."
    )
    lines = sorted(fingerprint(c, key) for c in celexes)
    fingerprints.write_text("\n".join(header + lines) + "\n", encoding="utf-8", newline="\n")
    return len(lines)


def summary(result: Draw) -> str:
    """Counts only. Never the act numbers, so the summary is safe to share."""
    cases = {result.case_of[a.celex] for a in result.exam}
    by_type = Counter(a.act_type for a in result.exam)
    lines = [
        f"Exam drawn: {len(result.exam)} acts from {len(cases)} cases.",
        f"Acts with a company-table type: {result.table_type_count} (rule: at least 12 "
        "with a company table; check each by eye).",
        "By type:",
        *[f"  {t}: {n}" for t, n in sorted(by_type.items())],
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m trade_defence_desk.exam")
    sub = parser.add_subparsers(dest="command", required=True)
    cmd = sub.add_parser("draw", help="draw and seal the exam, once")
    cmd.add_argument("--store", type=Path, default=Path("data/acts"))
    cmd.add_argument("--out", type=Path, required=True, help="a folder outside the repo")
    cmd.add_argument("--fingerprints", type=Path, default=FINGERPRINTS)
    rk = sub.add_parser("rekey", help="turn plain SHA-256 fingerprints into keyed ones")
    rk.add_argument("--list", type=Path, required=True, help="sealed_exam.csv, outside the repo")
    rk.add_argument("--fingerprints", type=Path, default=FINGERPRINTS)
    args = parser.parse_args(argv)
    if args.command == "rekey":
        n = rekey(args.list, args.fingerprints, date.today())
        print(f"Rekeyed {n} fingerprints in {args.fingerprints}.")
        return
    result = seal(args.store, args.out, args.fingerprints, date.today())
    print(summary(result))


if __name__ == "__main__":
    main()
