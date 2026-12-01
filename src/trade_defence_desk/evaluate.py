"""
The evaluation harness (A-06): scores the three systems against the hand-written labels.

    tdd eval run                                 the practice set, from its label folder
    tdd eval run --offline                       the same, with cached model answers only
    tdd eval exam --acts FILE --labels FOLDER    the sealed exam: once, at holdout-freeze

The rules are fixed in docs/10_EVALUATION.md and in the written promise. Main number: an
act is correct when every company row the system accepted equals the label, name, rate and
code together. Only acts whose label has a company table count. A crash or a missing model
answer counts as wrong, never as missing. Intervals: Wilson, or the exact method at 0 % and
100 %. Row numbers get a bootstrap that redraws whole acts.
"""

from __future__ import annotations

import os
import random
import subprocess
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from math import comb, sqrt
from pathlib import Path

import yaml
from pydantic_ai import AgentRunError

from trade_defence_desk import extract
from trade_defence_desk.acts import NotOnPracticeList, open_act
from trade_defence_desk.combine import combine
from trade_defence_desk.contracts.lane_a import ActExtraction, DutyRow, FieldCheck
from trade_defence_desk.labels import APPLIES_FROM, ActLabel, check_file
from trade_defence_desk.normalise import for_quote, name_key, normalise, to_decimal
from trade_defence_desk.parse_tables import parse_duty_rows
from trade_defence_desk.traces import slow_end

LABELS = Path("data/evaluation/practice/labels")
# The exam lock lives in the repository, wherever the command is run from.
REPO = Path(__file__).resolve().parents[2]
RUN_ID = REPO / "data" / "evaluation" / "exam_run_id.txt"
RERUNS = REPO / "data" / "evaluation" / "exam_reruns.txt"
FREEZE_TAG = "holdout-freeze"
# Whose label is the truth when an act has two: nobody grades their own homework.
PREFERRED = ("lane_b", "lane_c", "lane_a")
Z, ALPHA = 1.959964, 0.05
SEED, DRAWS = 20261204, 2000

Row = tuple[str, Decimal | str, frozenset[str]]


class LabelError(Exception):
    pass


# ------------------------------------------------------------------ comparing


def label_rows(label: ActLabel, category: str | None = None) -> set[Row]:
    """
    The label's rows as (code, rate, names), or only those of one category.
    A row is right only if all three match.
    """
    return {
        (
            row.code or row.category,
            for_quote(row.rate) if row.formula else to_decimal(row.rate),
            frozenset(map(name_key, row.names)),
        )
        for row in label.company_rows
        if category in (None, row.category)
    }


def system_rows(rows: list[DutyRow]) -> set[Row]:
    return {
        (
            row.taric_additional_code or row.category,
            row.rate_pct if row.rate_pct is not None else for_quote(row.rate_text),
            frozenset(map(name_key, row.names)),
        )
        for row in rows
    }


def has_table(label: ActLabel) -> bool:
    """
    Counts for the main number: at least one row with a TARIC additional code.
    """
    return any(row.code for row in label.company_rows)


def row_counts(truth: set[Row], rows: set[Row] | None) -> tuple[int, int, int]:
    """
    Label rows, rows found (same code), rows right (code, rate and names).
    """
    if rows is None:
        return len(truth), 0, 0
    codes = {row[0] for row in rows}
    return len(truth), sum(row[0] in codes for row in truth), len(truth & rows)


# ------------------------------------------------------------------ one act


@dataclass
class ActResult:
    celex: str
    label: ActLabel
    table: bool  # the label has a company table: counts for the main number
    parser_right: bool
    model_right: bool
    accepted: bool  # the combined system accepted the table without a person
    rows: dict[str, tuple[int, int, int]]
    fallback: dict[str, bool]  # the "all other imports" rate right; empty if the label has none
    model: ActExtraction | None
    checks: list[FieldCheck]

    @property
    def combined_right(self) -> bool:
        return self.accepted and self.parser_right


def score_act(celex: str, raw: bytes, label: ActLabel, model: ActExtraction | None) -> ActResult:
    sections = normalise(raw, celex)
    truth = label_rows(label)
    try:
        parsed: set[Row] | None = system_rows(parse_duty_rows(raw))
    except Exception:
        parsed = None  # any crash counts as wrong, never as missing
    read = system_rows(model.duty_rows) if model else None
    outcome = combine(celex, raw, sections, model)
    fallback = label_rows(label, "residual")
    systems = {"parser": parsed, "model": read}
    return ActResult(
        celex=celex,
        label=label,
        table=has_table(label),
        parser_right=parsed == truth,
        model_right=read == truth,
        accepted=outcome.accepted,
        rows={name: row_counts(truth, rows) for name, rows in systems.items()},
        fallback={name: bool(rows) and fallback <= rows for name, rows in systems.items()}
        if fallback
        else {},
        model=model,
        checks=outcome.checks,
    )


# ------------------------------------------------------------------ statistics


def interval(k: int, n: int) -> tuple[float, float]:
    """
    95 % interval for k of n: Wilson, and the exact (Clopper-Pearson) end at 0 or n.
    """
    if n == 0:
        return 0.0, 1.0
    if k == n:
        return (ALPHA / 2) ** (1 / n), 1.0
    if k == 0:
        return 0.0, 1 - (ALPHA / 2) ** (1 / n)
    p = k / n
    centre = (p + Z * Z / (2 * n)) / (1 + Z * Z / n)
    half = Z * sqrt(p * (1 - p) / n + Z * Z / (4 * n * n)) / (1 + Z * Z / n)
    return centre - half, centre + half


def mcnemar(b: int, c: int) -> float:
    """
    Exact two-sided McNemar p-value from the two kinds of disagreement.
    """
    if b + c == 0:
        return 1.0
    tail = sum(comb(b + c, i) for i in range(min(b, c) + 1)) / 2 ** (b + c)
    return min(1.0, 2 * tail)


def bootstrap(counts: list[tuple[int, int]]) -> tuple[float, float]:
    """
    95 % interval of sum(a) / sum(b), redrawing whole acts.
    """
    rng = random.Random(SEED)
    shares = []
    for _ in range(DRAWS):
        drawn = [counts[rng.randrange(len(counts))] for _ in counts]
        below = sum(b for _, b in drawn)
        shares.append(sum(a for a, _ in drawn) / below if below else 0.0)
    shares.sort()
    return shares[int(DRAWS * 0.025)], shares[int(DRAWS * 0.975) - 1]


# ------------------------------------------------------------------ the report


def _pct(x: float) -> str:
    return f"{x * 100:.0f} %"


def _share(k: int, n: int) -> str:
    return f"{k} of {n}" + (f" ({_pct(k / n)})" if n else "")


def _model_values(model: ActExtraction | None, field: str) -> set[str]:
    if model is None:
        return set()
    return {name_key(q.value) for q in getattr(model, field)}


def _applies_from(model: ActExtraction | None) -> str | None:
    if model is None or model.applies_from_rule is None:
        return None
    value = for_quote(model.applies_from_rule.value).lower()
    if len(value.split()) < 3:  # "publication" alone says nothing
        return None
    for rule, words in APPLIES_FROM.items():
        core = words.removeprefix("on ")
        if value in core or core in value:
            return rule
    return None


def report(results: list[ActResult], title: str) -> str:
    tabled = [r for r in results if r.table]
    n = len(tabled)
    lines = [title, f"{len(results)} acts, n = {n} with a company table.", ""]
    lines += ["| System | Correct | Coverage | 95 % interval |", "|---|---|---|---|"]
    systems = {
        "Parser only": (sum(r.parser_right for r in tabled), n),
        "Model only": (sum(r.model_right for r in tabled), n),
        "Combined": (sum(r.combined_right for r in tabled), sum(r.accepted for r in tabled)),
    }
    for name, (k, accepted) in systems.items():
        low, high = interval(k, accepted)
        coverage = _pct(accepted / n) if n else "-"
        spread = f"{_pct(low)} to {_pct(high)}" if accepted else "-"
        lines.append(f"| {name} | {k} of {accepted} | {coverage} | {spread} |")

    net = {
        "the parser was right, and the combined system accepted the act": (True, True),
        "the parser was wrong, and the combined system sent the act to a person": (False, False),
        "the parser was right, and the combined system still sent it to a person": (True, False),
        "the parser was wrong, and the combined system accepted the act": (False, True),
    }
    lines += ["", "What the safety net did:"]
    for words, (right, accepted) in net.items():
        count = sum(r.parser_right == right and r.accepted == accepted for r in tabled)
        lines.append(f"- {words}: {count}")
    b = sum(r.parser_right and not r.model_right for r in tabled)
    c = sum(r.model_right and not r.parser_right for r in tabled)
    lines.append(
        f"- parser and model differ on {b + c} acts (only the parser right: {b}, only the "
        f"model right: {c}); exact McNemar p = {mcnemar(b, c):.2f}"
    )

    lines += ["", "For information:"]
    for system in ("parser", "model"):
        counts = [r.rows[system] for r in tabled]
        found = sum(f for _, f, _ in counts)
        rows = sum(t for t, _, _ in counts)
        right = sum(k for _, _, k in counts)
        low, high = bootstrap([(f, t) for t, f, _ in counts]) if counts else (0.0, 1.0)
        lines.append(
            f"- {system} rows: found {_share(found, rows)}, 95 % {_pct(low)} to {_pct(high)}; "
            f"right among found {_share(right, found)}"
        )
    fallback = [r for r in results if r.fallback]
    for system in ("parser", "model"):
        k = sum(r.fallback[system] for r in fallback)
        lines.append(f"- {system}, the all other imports rate: {_share(k, len(fallback))}")
    coded = [r for r in results if r.label.product]
    codes = sum(_codes(r.label) == _model_values(r.model, "cn_codes") for r in coded)
    origins = sum(
        {name_key(o) for o in r.label.origins} == _model_values(r.model, "origins") for r in results
    )
    dated = [r for r in results if r.label.applicable_from_rule]
    dates = sum(_applies_from(r.model) == r.label.applicable_from_rule for r in dated)
    lines.append(f"- model, product codes as an exact set: {_share(codes, len(coded))}")
    lines.append(f"- model, origins: {_share(origins, len(results))}")
    lines.append(f"- model, when the act applies: {_share(dates, len(dated))}")
    gate = [c for r in results for c in r.checks if "duty_rows" not in c.field_path]
    lines.append(f"- quote gate: {_share(sum(c.status == 'quote_found' for c in gate), len(gate))}")
    models = [r.model for r in results if r.model]
    if models:
        cost = sum(float(m.cost_eur or 0) for m in models) / len(models)
        slow = slow_end([(m.latency_ms or 0) / 1000 for m in models])
        lines.append(f"- cost per act {cost:.5f} EUR; slowest 5 % of acts above {slow:.1f} s")
    lines.append(f"- acts with no model answer: {sum(r.model is None for r in results)}")
    return "\n".join(lines)


def _codes(label: ActLabel) -> set[str]:
    cn_codes = label.product.cn_codes if label.product else []
    return {name_key(("ex " if c.ex else "") + c.code) for c in cn_codes}


# ------------------------------------------------------------------ running it


def load_labels(folder: Path) -> dict[str, ActLabel]:
    """
    One label per act, from a folder of label files. Two labels for one act: PREFERRED wins.
    """
    found: dict[str, dict[str, ActLabel]] = {}
    for path in sorted(folder.glob("*.yaml")):
        problems = check_file(path)
        if problems:
            raise LabelError(f"{path}: {problems[0]}. Run: tdd labels check {folder}")
        label = ActLabel(**yaml.safe_load(path.read_text(encoding="utf-8")))
        found.setdefault(label.celex, {})[label.labelled_by] = label
    return {celex: next(by[w] for w in PREFERRED if w in by) for celex, by in found.items()}


def _model(celex: str, raw: bytes, offline: bool, cache: Path, exam: bool) -> ActExtraction | None:
    sections = normalise(raw, celex)
    try:
        if offline:
            answer = extract.cached(celex, sections, cache)
        else:
            answer, _ = extract.ask(celex, sections, cache=cache, exam=exam)
        return extract.to_extraction(answer) if answer else None
    except (AgentRunError, ValueError):  # no answer, or one that does not fit: wrong
        return None


def practice(folder: Path = LABELS, offline: bool = False, cache: Path = extract.CACHE) -> int:
    """
    The dry run on the practice set. Every act must be on the practice list.
    """
    try:
        labels = load_labels(folder)
    except LabelError as e:
        print(e)
        return 1
    if not labels:
        print(f"no label files in {folder}")
        return 1
    results = []
    for celex, label in sorted(labels.items()):
        try:
            raw = open_act(celex)
            model = _model(celex, raw, offline, cache, False)
        except NotOnPracticeList as e:
            print(f"{celex}: {e}; its label is left out")
            continue
        except extract.MissingKey as e:
            print(f"{e} Or score cached answers only: tdd eval run --offline")
            return 1
        results.append(score_act(celex, raw, label, model))
    print(report(results, "Practice set, tuned on. Not a result: the sealed exam is."))
    return 0


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=REPO).stdout


def tags_at_head() -> set[str]:
    return set(_git("tag", "--points-at", "HEAD").split())


def tracked_changes() -> bool:
    return bool(_git("status", "--porcelain", "--untracked-files=no").strip())


def exam(acts_file: Path, folder: Path, after_failure: str | None = None) -> int:
    """
    The sealed exam, run once. Refuses without the holdout-freeze tag, with changed files,
    or when it has run before. A second run only after a technical failure, and logged.
    Everything that can fail before the model is asked is checked first, so a broken
    setup does not use up the one run. Messages give counts, never exam act ids.
    """
    if FREEZE_TAG not in tags_at_head():
        print(f"The exam runs only on the commit tagged {FREEZE_TAG}.")
        return 1
    if tracked_changes():
        print("The exam runs only on the tagged files: commit or undo your changes first.")
        return 1
    if RUN_ID.exists() and not after_failure:
        first = RUN_ID.read_text(encoding="utf-8").strip()
        print(
            f"The exam ran once already (run {first}). A second run is allowed only after "
            f'a technical failure: --after-failure "what failed".'
        )
        return 1

    try:
        lines = acts_file.read_text(encoding="utf-8").splitlines()
        celexes = sorted({line.strip() for line in lines if line.strip()})
        labels = load_labels(folder)
        raws = {celex: open_act(celex, allowed=set(celexes)) for celex in celexes}
    except (OSError, LabelError) as e:
        print(f"The exam did not start: {e}")
        return 1
    unlabelled = sum(celex not in labels for celex in celexes)
    if unlabelled:
        print(f"The exam did not start: {unlabelled} acts have no label.")
        return 1
    if not os.environ.get("GROQ_API_KEY"):
        print(f"The exam did not start: {extract.MissingKey()}")
        return 1

    run_id = uuid.uuid4().hex[:12]
    if RUN_ID.exists():
        with RERUNS.open("a", encoding="utf-8") as f:
            f.write(f"{run_id} {datetime.now(UTC).isoformat()} {after_failure}\n")
    else:
        RUN_ID.parent.mkdir(parents=True, exist_ok=True)
        with RUN_ID.open("x", encoding="utf-8") as f:
            f.write(run_id + "\n")

    cache = folder.parent / "model_cache"  # outside the repository, like the labels
    results = []
    for celex in celexes:
        model = _model(celex, raws[celex], False, cache, True)
        results.append(score_act(celex, raws[celex], labels[celex], model))
    print(report(results, f"Sealed exam, run {run_id}, at tag {FREEZE_TAG}."))
    return 0
