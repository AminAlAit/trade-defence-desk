"""
The practice set (X-08): 40 acts from cases that have no act in the sealed exam.

Lane A wrote this, but never runs it on the real fingerprint file. The exam keeper runs
`tdd practice pick` once and commits the list. It prints only the chosen acts: nothing about
the exam, the pool, or the cases it left out. Fixed seed and no options, so a rerun gives
the same list and cannot be used to probe the pool.

The fingerprints are keyed (HMAC-SHA256). The key is written as hex and decoded to bytes,
the way the exam keeper's own code does it. It comes from TDD_EXAM_KEY, or from the file
~/.tdd/exam_key. Without a key the pick reads plain SHA-256, the format before the key.
If the key and the fingerprints ever disagree, the pick stops; it never guesses a list.
"""

from __future__ import annotations

import csv
import hashlib
import hmac
import os
import random
import re
from dataclasses import dataclass
from pathlib import Path

from trade_defence_desk.labels import LABELLERS

ACTS = Path("data/acts")
FINGERPRINTS = Path("data/sealed_exam_fingerprints.txt")
PRACTICE_SET = Path("data/evaluation/practice/practice_set.csv")

SEED = 20261201
SIZE = 40
TWICE = 10  # acts labelled by two people, to see how often labellers agree
# The two example acts always belong to the practice set (docs/09_ROADMAP.md, week 1).
FIXED = ("32026R2393", "32026R2311")
KEY = "TDD_EXAM_KEY"  # the exam keeper's secret, never in the repository
KEY_FILE = Path.home() / ".tdd" / "exam_key"

_PRODUCT = re.compile(r"imports of (?P<product>.+?)(?: originating in |$)", re.IGNORECASE)


class PickError(Exception):
    pass


@dataclass(frozen=True)
class Act:
    celex: str
    act_type: str
    case: str
    kind: str = "regulation"
    route: str = "full_extraction"

    @property
    def eligible(self) -> bool:
        """The exam draw's rule, so both sets come from one pool: not a notice, fully read."""
        return self.kind != "notice" and self.route == "full_extraction"


def case_key(title: str) -> str | None:
    """
    The product an act is about, in plain lower-case words. None if the title names none.
    Acts about one product are one case. Product alone, not product plus origin, keeps cases
    large, so an exam case is less likely to split across both sets. The keeper checks.
    """
    match = _PRODUCT.search(" ".join(title.split()))
    if not match:
        return None
    product = re.sub(r"\([^)]*\)", " ", match.group("product").lower())
    words = [w for w in re.findall(r"[a-z0-9]+", product) if w != "certain"]
    return " ".join(words) or None


def exam_key() -> str | None:
    """
    The exam keeper's key, as hex text: TDD_EXAM_KEY first, then ~/.tdd/exam_key.
    """
    if os.environ.get(KEY):
        return os.environ[KEY].strip()
    if KEY_FILE.exists():
        return KEY_FILE.read_text(encoding="utf-8").strip() or None
    return None


def fingerprint(celex: str, key: str | None = None) -> str:
    if key:
        secret = bytes.fromhex(key)  # the key is hex, as in the exam keeper's code
        return hmac.new(secret, celex.encode("utf-8"), hashlib.sha256).hexdigest()
    return hashlib.sha256(celex.encode("utf-8")).hexdigest()


def load_acts(acts_dir: Path) -> list[Act]:
    with (acts_dir / "index.csv").open(encoding="utf-8", newline="") as f:
        titles = {row["celex"]: row["title"] for row in csv.DictReader(f)}
    with (acts_dir / "triage.csv").open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    return [
        Act(
            r["celex"],
            r["act_type"],
            case_key(titles.get(r["celex"], "")) or r["celex"],
            r["kind"],
            r["route"],
        )
        for r in rows
    ]


def read_fingerprints(path: Path) -> set[str]:
    lines = path.read_text(encoding="utf-8").splitlines()
    return {line.strip().lower() for line in lines if line.strip() and not line.startswith("#")}


def pick(acts: list[Act], sealed: set[str], key: str | None = None) -> list[Act]:
    """The fixed acts, then a seeded draw from the eligible acts in cases with no exam act."""
    by_celex = {a.celex: a for a in acts}
    prints = {a.celex: fingerprint(a.celex, key) for a in acts}
    if not sealed or not sealed <= set(prints.values()):
        raise PickError("the fingerprints do not match the act list; check their format")
    closed = {a.case for a in acts if prints[a.celex] in sealed}

    fixed = [by_celex[c] for c in FIXED]
    if any(a.case in closed for a in fixed):
        raise PickError("a fixed practice act shares a case with the exam; check the case split")

    pool = [a for a in acts if a.eligible and a.case not in closed and a not in fixed]
    pool.sort(key=lambda a: a.celex)
    if len(pool) < SIZE - len(fixed):
        raise PickError("not enough acts outside the exam")
    return fixed + random.Random(SEED).sample(pool, SIZE - len(fixed))


def assign(chosen: list[Act]) -> dict[str, list[str]]:
    """Who labels which act. TWICE acts get two labellers, the rest one; shares stay even."""
    twice = random.Random(SEED + 1).sample([a.celex for a in chosen], TWICE)
    pairs = [(0, 1), (1, 2), (0, 2)]
    jobs: dict[str, int] = dict.fromkeys(LABELLERS, 0)
    who: dict[str, list[str]] = {}
    for i, celex in enumerate(twice):
        who[celex] = [LABELLERS[k] for k in pairs[i % len(pairs)]]
        for name in who[celex]:
            jobs[name] += 1
    for act in chosen:
        if act.celex not in who:
            name = min(LABELLERS, key=lambda n: jobs[n])
            who[act.celex] = [name]
            jobs[name] += 1
    return {a.celex: who[a.celex] for a in chosen}


def run(acts_dir: Path, fingerprints: Path, out: Path) -> int:
    """Pick, assign, save and print the practice set. Refuses to overwrite one."""
    if out.exists():
        print(f"{out} exists already. Edit it by hand, or delete it to draw again.")
        return 1
    if not fingerprints.exists():
        print(f"no fingerprint file at {fingerprints}. The exam keeper runs this.")
        return 1
    try:
        key = exam_key()
        if key is not None:
            try:
                bytes.fromhex(key)
            except ValueError:
                print("no practice set: the exam key is not hex text")
                return 1
        chosen = pick(load_acts(acts_dir), read_fingerprints(fingerprints), key)
    except PickError as e:
        print(f"no practice set: {e}")
        return 1
    who = assign(chosen)

    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as f:
        writer = csv.writer(f, lineterminator="\n")
        writer.writerow(["celex", "act_type", "labelled_by"])
        for act in chosen:
            writer.writerow([act.celex, act.act_type, " ".join(who[act.celex])])

    print(f"Practice set: {len(chosen)} acts, {TWICE} of them labelled twice.")
    for act in chosen:
        print(f"  {act.celex}  {act.act_type:<26} {' '.join(who[act.celex])}")
    jobs = {n: sum(n in names for names in who.values()) for n in LABELLERS}
    print("Acts per labeller: " + ", ".join(f"{n} {k}" for n, k in jobs.items()))
    print(f"Saved to {out}")
    return 0
