"""Evaluate the name matcher on the name test pairs: baseline against trained model.

Lane B. Issue B-11. Read first: docs/10_EVALUATION.md ("The other two model pieces") and
data/evaluation/name_pairs/README.md.

The scoring rule (OK from lanes A and C before any result: #113, #41)
---------------------------------------------------------------------
The rule is written down before anyone sees a result.

1. The truth comes from the two label files of X-15, by lanes A and C. Lane B, who built
   the matcher, never labels.
2. A pair is scored only when both labellers wrote the same answer, `same` or `different`.
   Pairs where they disagree, or where either wrote `unsure`, are counted and reported,
   not scored.
3. "Decides alone" means the tiers `identical` and `very_likely`: the desk accepts the
   match without asking. `uncertain` goes to a person. `no_match` gives the fallback rate.
   This is the same rule as `report` in name_matcher_train.py (B-10). A wrong `no_match`
   is not in the main number; it is counted in rule 6 as a true match lost.
4. Both matchers run on the same pairs, with the cut-offs saved in models/name_matcher.
   Nothing is tuned on the test pairs.
5. Main number: how often the matcher is right when it decides alone, with a 95 % interval
   (Wilson; at exactly 0 % or 100 % the exact Clopper-Pearson interval).
   Next to it, a worst case (asked for by lane A): the pairs left out in rule 2 are scored
   too, and every one of them the matcher accepts alone counts as wrong.
6. Also reported: the share sent to a person, the share of true matches found, and the
   true matches lost to `no_match`: the error that hurts most, because the supplier then
   silently gets the fallback rate.
7. The run is done once. The script refuses to overwrite an existing report.

Run it with:  uv run python -m trade_defence_desk.name_matcher_eval
"""

from __future__ import annotations

import argparse
import csv
import math
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from pathlib import Path

from trade_defence_desk.name_matcher import MODEL_DIR, Matcher, tier_of

PAIRS_DIR = Path("data/evaluation/name_pairs")
REPORT = Path("reports/b11_name_matcher.md")
LABELS = {"same", "different", "unsure"}
ALONE = {"identical", "very_likely"}
TIERS = ("identical", "very_likely", "uncertain", "no_match")
Z95 = 1.959963984540054  # the 97.5 % point of the normal curve


# ------------------------------------------------------------------ reading the files


def read_pairs(path: Path) -> dict[str, tuple[str, str]]:
    """pair_id -> (name_a, name_b)."""
    with path.open(encoding="utf-8", newline="") as f:
        return {row["pair_id"]: (row["name_a"], row["name_b"]) for row in csv.DictReader(f)}


def read_labels(path: Path, pair_ids: set[str]) -> dict[str, str]:
    """pair_id -> same, different or unsure. Raises ValueError on a wrong or missing label."""
    with path.open(encoding="utf-8", newline="") as f:
        rows = {
            row["pair_id"]: (row.get("label") or "").strip().lower() for row in csv.DictReader(f)
        }
    problems = []
    if missing := sorted(pair_ids - rows.keys()):
        problems.append(f"{len(missing)} pairs have no row, first {missing[0]}")
    if extra := sorted(rows.keys() - pair_ids):
        problems.append(f"{len(extra)} rows are not test pairs, first {extra[0]}")
    if wrong := sorted(pid for pid, lab in rows.items() if pid in pair_ids and lab not in LABELS):
        problems.append(f"{len(wrong)} pairs have no valid label, first {wrong[0]}")
    if problems:
        raise ValueError(f"{path}: " + "; ".join(problems))
    return rows


def read_kinds(path: Path) -> dict[str, str]:
    """pair_id -> how the pair was built. Used only to break the errors down afterwards."""
    if not path.exists():
        return {}
    with path.open(encoding="utf-8", newline="") as f:
        return {row["pair_id"]: row["kind"] for row in csv.DictReader(f)}


# ------------------------------------------------------------------ the truth


@dataclass
class Truth:
    """The pairs both labellers agree on, and the counts of the rest."""

    agreed: dict[str, bool]  # pair_id -> True if both wrote "same"
    total: int
    disagree: list[str] = field(default_factory=list)
    unsure: list[str] = field(default_factory=list)

    @property
    def agreement(self) -> float:
        """Share of all pairs where the two labellers wrote the same word."""
        return (self.total - len(self.disagree)) / self.total if self.total else 0.0


def combine(labels_a: dict[str, str], labels_c: dict[str, str]) -> Truth:
    """Rule 2: score a pair only when both labellers agree on same or different."""
    truth = Truth(agreed={}, total=len(labels_a))
    for pid in sorted(labels_a):
        a, c = labels_a[pid], labels_c[pid]
        if a != c:
            truth.disagree.append(pid)
        elif a == "unsure":
            truth.unsure.append(pid)
        else:
            truth.agreed[pid] = a == "same"
    return truth


# ------------------------------------------------------------------ the interval


def interval95(k: int, n: int) -> tuple[float, float]:
    """95 % interval for k right out of n: Wilson, or exact Clopper-Pearson at 0 or n."""
    if n == 0:
        return (math.nan, math.nan)
    if k == 0:
        return (0.0, 1 - 0.025 ** (1 / n))
    if k == n:
        return (0.025 ** (1 / n), 1.0)
    p = k / n
    centre = p + Z95**2 / (2 * n)
    spread = Z95 * math.sqrt(p * (1 - p) / n + Z95**2 / (4 * n * n))
    below = 1 + Z95**2 / n
    return ((centre - spread) / below, (centre + spread) / below)


# ------------------------------------------------------------------ scoring one matcher


@dataclass
class Result:
    version: str
    tiers: dict[str, str]  # pair_id -> tier
    n: int
    n_same: int
    alone: int
    right_alone: int
    to_person: int
    same_found_alone: int
    same_found_with_person: int
    lost: list[str]  # true matches that fell to no_match: the error that hurts most
    wrong_accepts: list[str]  # different entities accepted alone
    left_out_alone: list[str] = field(default_factory=list)  # left-out pairs accepted alone

    @property
    def right_when_alone(self) -> float:
        return self.right_alone / self.alone if self.alone else math.nan

    @property
    def interval(self) -> tuple[float, float]:
        return interval95(self.right_alone, self.alone)

    @property
    def worst_alone(self) -> int:
        """Worst case: every left-out pair accepted alone counts as a wrong decision."""
        return self.alone + len(self.left_out_alone)

    @property
    def worst_interval(self) -> tuple[float, float]:
        return interval95(self.right_alone, self.worst_alone)


def evaluate(matcher: Matcher, pairs: dict[str, tuple[str, str]], truth: Truth) -> Result:
    """Score one matcher on the agreed pairs."""
    tiers = {}
    for pid in truth.agreed:
        a, b = pairs[pid]
        tiers[pid] = tier_of(a, b, matcher.score(a, b), matcher.cutoffs)
    same = {pid for pid, s in truth.agreed.items() if s}
    alone = {pid for pid, t in tiers.items() if t in ALONE}
    asked = {pid for pid, t in tiers.items() if t == "uncertain"}
    left_out_alone = []
    for pid in truth.disagree + truth.unsure:
        a, b = pairs[pid]
        if tier_of(a, b, matcher.score(a, b), matcher.cutoffs) in ALONE:
            left_out_alone.append(pid)
    return Result(
        version=matcher.version,
        tiers=tiers,
        n=len(tiers),
        n_same=len(same),
        alone=len(alone),
        right_alone=len(alone & same),
        to_person=len(asked),
        same_found_alone=len(alone & same),
        same_found_with_person=len((alone | asked) & same),
        lost=sorted(pid for pid in same if tiers[pid] == "no_match"),
        wrong_accepts=sorted(alone - same),
        left_out_alone=sorted(left_out_alone),
    )


# ------------------------------------------------------------------ the report


def _pct(x: float) -> str:
    return "n/a" if math.isnan(x) else f"{100 * x:.1f} %"


def _share(k: int, n: int) -> str:
    return f"{k} of {n} ({_pct(k / n if n else math.nan)})"


def report(
    results: list[Result], truth: Truth, kinds: dict[str, str], pairs: dict[str, tuple[str, str]]
) -> str:
    """The report as Markdown. Numbers only from the code above, never typed by hand."""
    lines = [
        "# B-11 Name matcher evaluation",
        "",
        f"Run on {date.today().isoformat()} by `trade_defence_desk.name_matcher_eval`, once.",
        "The scoring rule is in the module text, written before the run.",
        "",
        "## The test pairs",
        "",
        f"- {truth.total} pairs, labelled by lanes A and C (X-15).",
        f"- The two labellers wrote the same word on {_pct(truth.agreement)} of the pairs.",
        f"- Scored: {len(truth.agreed)} pairs where both agree"
        f" ({sum(truth.agreed.values())} same, {len(truth.agreed) - sum(truth.agreed.values())}"
        " different).",
        f"- Not scored: {len(truth.disagree)} pairs where they disagree,"
        f" {len(truth.unsure)} pairs both marked unsure.",
        "",
        "## Results",
        "",
        "| | " + " | ".join(r.version for r in results) + " |",
        "|---|" + "---|" * len(results),
        "| right when deciding alone | "
        + " | ".join(f"{_share(r.right_alone, r.alone)}" for r in results)
        + " |",
        "| 95 % interval | "
        + " | ".join(f"{_pct(r.interval[0])} to {_pct(r.interval[1])}" for r in results)
        + " |",
        "| worst case: left-out pairs accepted alone count as wrong | "
        + " | ".join(
            f"{_share(r.right_alone, r.worst_alone)},"
            f" {_pct(r.worst_interval[0])} to {_pct(r.worst_interval[1])}"
            for r in results
        )
        + " |",
        "| decides alone | " + " | ".join(_share(r.alone, r.n) for r in results) + " |",
        "| sent to a person | " + " | ".join(_share(r.to_person, r.n) for r in results) + " |",
        "| true matches found alone | "
        + " | ".join(_share(r.same_found_alone, r.n_same) for r in results)
        + " |",
        "| true matches found, with a person | "
        + " | ".join(_share(r.same_found_with_person, r.n_same) for r in results)
        + " |",
        "| **true matches lost to no match** | "
        + " | ".join(_share(len(r.lost), r.n_same) for r in results)
        + " |",
        "| different entities accepted alone | "
        + " | ".join(str(len(r.wrong_accepts)) for r in results)
        + " |",
        "",
        "## Tiers",
        "",
        "| tier | " + " | ".join(r.version for r in results) + " |",
        "|---|" + "---|" * len(results),
    ]
    for t in TIERS:
        counts = [sum(1 for v in r.tiers.values() if v == t) for r in results]
        lines.append(f"| {t} | " + " | ".join(str(c) for c in counts) + " |")
    lines += ["", "## The errors, for the failure analysis", ""]
    for r in results:
        for title, ids in (
            ("true matches lost to no match", r.lost),
            ("different entities accepted alone", r.wrong_accepts),
        ):
            lines.append(f"### {r.version}: {title} ({len(ids)})")
            lines.append("")
            by_kind = Counter(kinds.get(pid, "?") for pid in ids)
            if by_kind:
                lines.append(
                    "By how the pair was built: "
                    + ", ".join(f"{k} {v}" for k, v in sorted(by_kind.items()))
                )
                lines.append("")
            for pid in ids:
                a, b = pairs[pid]
                lines.append(f"- {pid} ({r.tiers[pid]}): {a} / {b}")
            lines.append("")
    return "\n".join(lines)


def log_to_mlflow(results: list[Result], truth: Truth, report_path: Path) -> None:
    import mlflow

    mlflow.set_tracking_uri("sqlite:///mlflow.db")
    mlflow.set_experiment("name-matcher-b11")
    for r in results:
        with mlflow.start_run(run_name=f"b11-{r.version}"):
            mlflow.log_params({"matcher": r.version, "pairs_scored": r.n})
            mlflow.log_metrics(
                {
                    "right_when_alone": r.right_when_alone,
                    "right_when_alone_low": r.interval[0],
                    "right_when_alone_high": r.interval[1],
                    "worst_case_right_when_alone": r.right_alone / r.worst_alone
                    if r.worst_alone
                    else math.nan,
                    "left_out_accepted_alone": len(r.left_out_alone),
                    "share_alone": r.alone / r.n if r.n else math.nan,
                    "share_to_a_person": r.to_person / r.n if r.n else math.nan,
                    "true_matches_lost": len(r.lost),
                    "wrong_accepts": len(r.wrong_accepts),
                    "labeller_agreement": truth.agreement,
                }
            )
            mlflow.log_artifact(str(report_path))


# ------------------------------------------------------------------ the command


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--pairs", type=Path, default=PAIRS_DIR / "pairs.csv")
    parser.add_argument("--labels-a", type=Path, default=PAIRS_DIR / "labels_lane_a.csv")
    parser.add_argument("--labels-c", type=Path, default=PAIRS_DIR / "labels_lane_c.csv")
    parser.add_argument("--build", type=Path, default=PAIRS_DIR / "build.csv")
    parser.add_argument("--models", type=Path, default=MODEL_DIR)
    parser.add_argument("--out", type=Path, default=REPORT)
    parser.add_argument("--no-mlflow", action="store_true", help="skip the MLflow log")
    args = parser.parse_args(argv)

    if args.out.exists():
        print(f"{args.out} exists. The evaluation runs once; it is not run again.")
        return 1
    for path in (args.labels_a, args.labels_c):
        if not path.exists():
            print(f"{path} is missing. Both label files must be on main first.")
            return 1

    pairs = read_pairs(args.pairs)
    ids = set(pairs)
    truth = combine(read_labels(args.labels_a, ids), read_labels(args.labels_c, ids))
    matchers = [Matcher.load(args.models / "baseline"), Matcher.load(args.models)]
    results = [evaluate(m, pairs, truth) for m in matchers]

    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(
        report(results, truth, read_kinds(args.build), pairs) + "\n", encoding="utf-8"
    )
    print(f"report written to {args.out}")
    if not args.no_mlflow:
        log_to_mlflow(results, truth, args.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
