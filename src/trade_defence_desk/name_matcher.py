"""The name matcher: is the producer on the invoice the same legal entity as a name in the act?

Lane B. Issue B-10. Read first: docs/examples/04_WHOSE_NAME_IS_IT.md, docs/07_TECH_STACK.md
and docs/13_SOURCES.md (OpenSanctions).

Two matchers, the same four tiers
---------------------------------
- Baseline: one `rapidfuzz` spelling score on the cleaned names, with a threshold.
- Trained: a logistic regression and a random forest (scikit-learn) on the signals of
  example 04, each tuned with Optuna. The better one on the validation split is kept.

Both sort a pair into one of four tiers (contracts/lane_b.py, NameTier):

| tier | when | what the desk does |
|---|---|---|
| identical | the same after cleaning | accepts |
| very_likely | score at or above the safe threshold | accepts |
| uncertain | between the two cut-offs | asks a person |
| no_match | below the low cut-off | the fallback rate, and says so |

The cut-offs are set on the validation split, never guessed:
- the safe threshold: the lowest score where at least SAFE_PRECISION of the pairs the
  matcher accepts alone are true matches. "When in doubt, the matcher asks" (example 04).
- the low cut-off: the highest score that still keeps at least LOW_RECALL of the true
  matches above it, so few true matches fall to "no match" without a question.

Training data
-------------
OpenSanctions entity pairs (docs/13_SOURCES.md). 409 MB compressed, CC BY-NC (non-commercial).
Never committed. Read as a stream from the URL (or a local copy), line by line, never
whole. Only pairs of companies and organisations with Latin-script names are used.

OpenSanctions has few negative pairs. So the stream also makes negatives from names it has
seen: random pairs, and look-alikes that share the first word (often the place, as in
"Hubei Unibon" and "Hubei Bushi"). These are labelled by construction, not by a person.

The test pairs of X-15 (data/evaluation/name_pairs) are never used here. They are for B-11.

Every run, and every Optuna trial, is logged in MLflow (local file `mlflow.db`).
"""

from __future__ import annotations

import gzip
import hashlib
import json
import random
import urllib.request
from collections.abc import Iterator
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any, Literal, NamedTuple

import numpy as np
from rapidfuzz import fuzz

from trade_defence_desk.name_pairs import clean_key

SOURCE = "https://data.opensanctions.org/contrib/training/pairs-20251209.json.gz"
MODEL_DIR = Path("models/name_matcher")
ORG_SCHEMAS = {"Company", "Organization", "LegalEntity"}
SAFE_PRECISION = 0.99
LOW_RECALL = 0.98
SEED = 20261202

# Words that say what a company does, not which company it is.
GENERIC = {
    "and",
    "the",
    "of",
    "group",
    "holding",
    "holdings",
    "international",
    "global",
    "trading",
    "trade",
    "import",
    "export",
    "imp",
    "exp",
    "industry",
    "industries",
    "industrial",
    "technology",
    "technologies",
    "tech",
    "science",
    "new",
    "material",
    "materials",
    "chemical",
    "chemicals",
    "manufacturing",
    "manufacture",
    "products",
    "product",
    "development",
    "enterprise",
    "enterprises",
    "investment",
    "energy",
    "steel",
    "metal",
    "metals",
    "textile",
    "textiles",
    "nonwoven",
    "nonwovens",
    "non-woven",
    "machinery",
    "equipment",
    "engineering",
    "services",
    "service",
    "factory",
    "works",
    "electric",
    "electronics",
    "plastic",
    "plastics",
    "paper",
    "glass",
    "fibre",
    "fiber",
    "food",
    "foods",
}
# Places that often open a Chinese company name. Shared places say little about identity.
PLACES = {
    "china",
    "chinese",
    "anhui",
    "beijing",
    "chongqing",
    "fujian",
    "gansu",
    "guangdong",
    "guangxi",
    "guizhou",
    "hainan",
    "hebei",
    "heilongjiang",
    "henan",
    "hubei",
    "hunan",
    "jiangsu",
    "jiangxi",
    "jilin",
    "liaoning",
    "ningxia",
    "qinghai",
    "shaanxi",
    "shandong",
    "shanghai",
    "shanxi",
    "sichuan",
    "tianjin",
    "xinjiang",
    "yunnan",
    "zhejiang",
    "ningbo",
    "shenzhen",
    "suzhou",
    "wuxi",
    "qingdao",
    "xiamen",
    "dalian",
    "hangzhou",
    "guangzhou",
    "changzhou",
    "nantong",
    "jiangyin",
    "zibo",
    "hong",
    "kong",
}

FEATURES = [
    "ratio",
    "partial_ratio",
    "token_sort_ratio",
    "token_set_ratio",
    "identical",
    "same_compact",
    "compact_ratio",
    "distinct_jaccard",
    "distinct_shared",
    "distinct_missing",
    "business_jaccard",
    "first_word_equal",
    "length_ratio",
    "word_count_gap",
]


# ------------------------------------------------------------------ the signals of example 04


def _singular(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _words(clean: str) -> set[str]:
    """The words, with a hyphen joined ('non-woven' is 'nonwoven') and no plural s."""
    return {_singular(w) for w in clean.replace("-", "").split()}


_SKIP_GENERIC = {_singular(w.replace("-", "")) for w in GENERIC}
_SKIP_PLACES = {_singular(w) for w in PLACES}


def compact(clean: str) -> str:
    """No spaces, hyphens or plural s: 'non-woven' and 'nonwovens' become one word."""
    return "".join(_singular(w) for w in clean.replace("-", "").split())


def distinctive(clean: str) -> set[str]:
    """The words that name this company: not a place, not a business word."""
    return {w for w in _words(clean) if w not in _SKIP_GENERIC | _SKIP_PLACES and len(w) > 1}


def business(clean: str) -> set[str]:
    """The business words: 'new materials' against 'nonwovens' (example 04, pair 7)."""
    return {w for w in _words(clean) if w in _SKIP_GENERIC}


def _jaccard(x: set[str], y: set[str]) -> float:
    return len(x & y) / len(x | y) if x | y else 1.0


def signals(a: str, b: str) -> list[float]:
    """The numbers the trained model reads for one pair, in the order of FEATURES."""
    ca, cb = clean_key(a), clean_key(b)
    xa, xb = compact(ca), compact(cb)
    da, db = distinctive(ca), distinctive(cb)
    wa, wb = ca.split(), cb.split()
    return [
        fuzz.ratio(ca, cb) / 100,
        fuzz.partial_ratio(ca, cb) / 100,
        fuzz.token_sort_ratio(ca, cb) / 100,
        fuzz.token_set_ratio(ca, cb) / 100,
        float(ca == cb),
        float(xa == xb),
        fuzz.ratio(xa, xb) / 100,
        _jaccard(da, db) if da | db else 0.0,
        float(bool(da & db)),
        float(not da or not db),
        _jaccard(business(ca), business(cb)),
        float(bool(wa) and bool(wb) and wa[0] == wb[0]),
        min(len(ca), len(cb)) / max(len(ca), len(cb), 1),
        abs(len(wa) - len(wb)) / max(len(wa), len(wb), 1),
    ]


def baseline_score(a: str, b: str) -> float:
    """The baseline: one spelling score on the cleaned names, from 0 to 1."""
    return fuzz.ratio(clean_key(a), clean_key(b)) / 100


# ------------------------------------------------------------------ the training stream


@dataclass(frozen=True)
class Pair:
    a: str
    b: str
    label: int  # 1: the same legal entity, 0: not
    source: str  # "opensanctions", "random" or "lookalike"
    group: str  # pairs with the same group stay in one split


def _latin(name: str) -> bool:
    letters = [c for c in name if c.isalpha()]
    return bool(letters) and sum(c.isascii() for c in letters) / len(letters) > 0.95


def _open(source: str | Path):
    """A text stream of the file, from a URL or a local path. Never read whole."""
    if str(source).startswith("http"):
        request = urllib.request.Request(
            str(source), headers={"User-Agent": "trade-defence-desk (student project)"}
        )
        raw = urllib.request.urlopen(request, timeout=60)
    else:
        raw = open(source, "rb")  # noqa: SIM115 - closed by the caller's with
    return gzip.open(raw, "rt", encoding="utf-8")


def _org_name(entity: dict) -> str | None:
    if entity.get("schema") not in ORG_SCHEMAS:
        return None
    name = entity.get("caption") or next(iter(entity.get("properties", {}).get("name", [])), None)
    if not name or not _latin(name) or len(clean_key(name)) < 3:
        return None
    return name


def stream_pairs(
    source: str | Path = SOURCE, max_pairs: int = 30_000, seed: int = SEED
) -> Iterator[Pair]:
    """Company pairs from OpenSanctions, plus made negatives, one at a time.

    Stops after max_pairs OpenSanctions pairs. For each of them, one made negative is
    added: a look-alike that shares the first word when one is at hand, else a random one.
    """
    rng = random.Random(seed)
    seen: list[str] = []  # a bounded pool of names, to make negatives from
    by_first: dict[str, list[str]] = {}
    taken = 0
    with _open(source) as lines:
        for line in lines:
            record = json.loads(line)
            if record.get("judgement") not in ("positive", "negative"):
                continue
            a, b = _org_name(record["left"]), _org_name(record["right"])
            if a is None or b is None:
                continue
            group = record["left"].get("id", a)
            yield Pair(a, b, int(record["judgement"] == "positive"), "opensanctions", group)
            taken += 1

            made = _made_negative(a, seen, by_first, rng)
            if made is not None:
                yield Pair(a, made[0], 0, made[1], group)

            for name in (a, b):
                if len(seen) < 50_000:
                    seen.append(name)
                    first = clean_key(name).split()[0]
                    by_first.setdefault(first, []).append(name)
            if taken >= max_pairs:
                return


def _made_negative(
    name: str, seen: list[str], by_first: dict[str, list[str]], rng: random.Random
) -> tuple[str, str] | None:
    """A name that is surely another company: same first word if possible, else random."""
    key = clean_key(name)
    first = key.split()[0]
    same_first = [
        n for n in by_first.get(first, []) if distinctive(clean_key(n)) != distinctive(key)
    ]
    if same_first and first not in GENERIC and rng.random() < 0.5:
        other = rng.choice(same_first)
        if fuzz.token_set_ratio(clean_key(other), key) < 95:
            return other, "lookalike"
    if seen:
        other = rng.choice(seen)
        if fuzz.token_set_ratio(clean_key(other), key) < 60:
            return other, "random"
    return None


def split_of(group: str) -> str:
    """'train' or 'validation', fixed by the group, so one entity never sits in both."""
    digest = hashlib.sha256(group.encode("utf-8")).digest()
    return "validation" if digest[0] < 51 else "train"  # about 20 %


# ------------------------------------------------------------------ cut-offs and tiers


@dataclass(frozen=True)
class Cutoffs:
    safe: float  # at or above: very_likely, the matcher decides alone
    low: float  # below: no_match


def choose_cutoffs(
    scores: np.ndarray,
    labels: np.ndarray,
    safe_precision: float = SAFE_PRECISION,
    low_recall: float = LOW_RECALL,
) -> Cutoffs:
    """Set both cut-offs on validation scores. See the module text."""
    order = np.argsort(-scores)
    s, y = scores[order], labels[order]
    true_above = np.cumsum(y)
    precision = true_above / np.arange(1, len(y) + 1)
    # The lowest score where everything at or above it is still precise enough.
    safe = 1.0
    for i in range(len(s)):
        if i + 1 < len(s) and s[i + 1] == s[i]:
            continue  # decide only at the end of a run of equal scores
        if precision[i] >= safe_precision:
            safe = float(s[i])
    # The highest score that keeps enough true matches at or above it.
    total = y.sum()
    low = 0.0
    for i in range(len(s)):
        if total and true_above[i] / total >= low_recall:
            low = float(s[i])
            break
    return Cutoffs(safe=safe, low=min(low, safe))


def tier_of(a: str, b: str, score: float, cutoffs: Cutoffs) -> str:
    if clean_key(a) == clean_key(b):
        return "identical"
    if score >= cutoffs.safe:
        return "very_likely"
    if score >= cutoffs.low:
        return "uncertain"
    return "no_match"


def related_hint(invoice_name: str, act_names: list[str]) -> str | None:
    """'No match, but one name in the act looks related' (example 04, pair 7):
    the same first two words, for example place and brand."""
    head = clean_key(invoice_name).split()[:2]
    if len(head) < 2:
        return None
    for name in act_names:
        if clean_key(name).split()[:2] == head:
            return name
    return None


# ------------------------------------------------------------------ the matcher


@dataclass
class Matcher:
    """A ready matcher: the baseline (model None) or a trained model."""

    version: str
    cutoffs: Cutoffs
    model: Any = None  # a fitted scikit-learn model, or None for the baseline

    def score(self, a: str, b: str) -> float:
        if self.model is None:
            return baseline_score(a, b)
        return float(self.model.predict_proba(np.array([signals(a, b)]))[0, 1])

    def best(self, invoice_name: str, act_names: list[str]) -> tuple[str | None, str, float]:
        """The closest act name, its tier and its score. (None, 'no_match', score) if none."""
        if not act_names:
            return None, "no_match", 0.0
        scored = [(self.score(invoice_name, n), n) for n in act_names]
        score, name = max(scored)
        tier = tier_of(invoice_name, name, score, self.cutoffs)
        return (None if tier == "no_match" else name), tier, score

    def save(self, folder: Path = MODEL_DIR) -> None:
        import joblib

        folder.mkdir(parents=True, exist_ok=True)
        meta = {
            "version": self.version,
            "safe": self.cutoffs.safe,
            "low": self.cutoffs.low,
            "features": FEATURES,
        }
        (folder / "meta.json").write_text(json.dumps(meta, indent=2) + "\n", encoding="utf-8")
        if self.model is not None:
            joblib.dump(self.model, folder / "model.joblib", compress=3)  # small enough for git

    @classmethod
    def load(cls, folder: Path = MODEL_DIR) -> Matcher:
        import joblib

        meta = json.loads((folder / "meta.json").read_text(encoding="utf-8"))
        path = folder / "model.joblib"
        model = joblib.load(path) if path.exists() else None
        return cls(meta["version"], Cutoffs(meta["safe"], meta["low"]), model)


# ------------------------------------------------------------------ one call for the app

Decision = Literal["accepted", "to a person", "no match"]
DECISION_OF_TIER: dict[str, Decision] = {
    "identical": "accepted",
    "very_likely": "accepted",
    "uncertain": "to a person",
    "no_match": "no match",
}


class SupplierMatch(NamedTuple):
    """
    The answer for one producer on an invoice.

    company: the name as the act writes it. Set when accepted, and as a suggestion when the
    match goes to a person. None for no match.
    related: for no match only, a name in the act that looks related (example 04, pair 7),
    so a person can check it.
    """

    company: str | None
    decision: Decision
    score: float
    tier: str
    related: str | None = None


@cache
def _saved_matcher() -> Matcher:
    return Matcher.load(MODEL_DIR)


def match_supplier(
    producer_name: str, act_names: list[str], matcher: Matcher | None = None
) -> SupplierMatch:
    """
    Match the producer named on the invoice against the company names of one act.

    Pass the producer, not the trader who sold the goods: the rate follows the producer
    named on the invoice. Without a matcher, the trained one in models/name_matcher is
    loaded once.
    """
    m = matcher or _saved_matcher()
    if not act_names:
        return SupplierMatch(None, "no match", 0.0, "no_match")
    scored = [(m.score(producer_name, n), n) for n in act_names]
    score, name = max(scored)
    tier = tier_of(producer_name, name, score, m.cutoffs)
    decision = DECISION_OF_TIER[tier]
    if decision == "no match":
        return SupplierMatch(None, decision, score, tier, related_hint(producer_name, act_names))
    return SupplierMatch(name, decision, score, tier)
