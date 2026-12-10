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

import dataclasses
import os
import random
import re
import subprocess
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from math import comb, sqrt
from pathlib import Path

import yaml
from pydantic_ai import AgentRunError, ModelAPIError, ModelHTTPError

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
CELEX_LIKE = re.compile(r"\b\d{5}[A-Z]{1,2}\d{4,5}\S*")  # kept out of the rerun log
# Whose label is the truth when an act has two: nobody grades their own homework.
PREFERRED = ("lane_b", "lane_c", "lane_a")
Z, ALPHA = 1.959964, 0.05
SEED, DRAWS = 20261204, 2000

Row = tuple[str, Decimal | str, frozenset[str]]


class LabelError(Exception):
    pass


# ------------------------------------------------------------------ comparing


# The rows for "all other companies" are compared by their kind, not their code: an act with
# several countries gives each country its own 8999 row, and a label can write a code once.
CATCH_ALL = {"residual", "country_wide"}


def _key(code: str | None, category: str) -> str:
    return category if category in CATCH_ALL or not code else code


def label_rows(label: ActLabel, category: str | None = None) -> set[Row]:
    """
    The label's rows as (code, rate, names), or only those of one category.
    A row is right only if all three match.
    """
    return {
        (
            _key(row.code, row.category),
            for_quote(row.rate) if row.formula else to_decimal(row.rate),
            frozenset(map(name_key, row.names)),
        )
        for row in label.company_rows
        if category in (None, row.category)
    }


def system_rows(rows: list[DutyRow]) -> set[Row]:
    return {
        (
            _key(row.taric_additional_code, row.category),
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
    technical: bool = False  # the provider failed on this act: counted apart, may be rerun
    crashes: list[str] = dataclasses.field(
        default_factory=list
    )  # bugs, not answers: "parser: KeyError"

    @property
    def combined_right(self) -> bool:
        return self.accepted and self.parser_right


def score_act(
    celex: str,
    raw: bytes,
    label: ActLabel,
    model: ActExtraction | None,
    technical: bool = False,
    crashes: list[str] | None = None,
) -> ActResult:
    """
    One act scored. A refusal (ValueError) is a wrong answer; any other error is a crash: also
    wrong, never missing, and counted in the report so that a bug cannot hide as "wrong".
    """
    crashes = list(crashes or [])
    truth = label_rows(label)
    parsed: set[Row] | None = None
    try:
        parsed = system_rows(parse_duty_rows(raw))
    except ValueError:  # the parser stops on a layout it does not know
        pass
    except Exception as e:
        crashes.append(f"parser: {type(e).__name__}")
    read = system_rows(model.duty_rows) if model else None
    accepted, checks = False, []  # an act the desk cannot read at all goes to a person
    try:
        outcome = combine(celex, raw, normalise(raw, celex), model)
        accepted, checks = outcome.accepted, outcome.checks
    except ValueError:
        pass
    except Exception as e:
        crashes.append(f"combined: {type(e).__name__}")
    fallback = label_rows(label, "residual")
    systems = {"parser": parsed, "model": read}
    return ActResult(
        celex=celex,
        label=label,
        table=has_table(label),
        parser_right=parsed == truth,
        model_right=read == truth,
        accepted=accepted,
        rows={name: row_counts(truth, rows) for name, rows in systems.items()},
        fallback={name: bool(rows) and fallback <= rows for name, rows in systems.items()}
        if fallback
        else {},
        model=model,
        checks=checks,
        technical=technical,
        crashes=crashes,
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


def report(results: list[ActResult], title: str, extra: list[str] | None = None) -> str:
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
    gate = [c for r in results for c in r.checks if c.quote is not None]  # quoted fields only
    lines.append(f"- quote gate: {_share(sum(c.status == 'quote_found' for c in gate), len(gate))}")
    models = [r.model for r in results if r.model]
    if models:
        costs = [float(m.cost_eur) for m in models if m.cost_eur is not None]
        cost = f"{sum(costs) / len(costs):.5f} EUR" if costs else "no cost per call"
        slow = slow_end([(m.latency_ms or 0) / 1000 for m in models])
        lines.append(f"- cost per act: {cost}; slowest 5 % of acts above {slow:.1f} s")
    lines.append(f"- acts with no model answer: {sum(r.model is None for r in results)}")
    technical = sum(r.technical for r in results)
    lines.append(f"- of those, the provider failed (technical, may be rerun): {technical}")
    crashed = sorted({c for r in results for c in r.crashes})
    lines.append(
        f"- acts where the code crashed (a bug; counted as wrong): "
        f"{sum(bool(r.crashes) for r in results)}" + (f" ({', '.join(crashed)})" if crashed else "")
    )
    return "\n".join(lines + (extra or []))


def _codes(label: ActLabel) -> set[str]:
    cn_codes = label.product.cn_codes if label.product else []
    return {name_key(("ex " if c.ex else "") + c.code) for c in cn_codes}


# ------------------------------------------------------------------ the labels


def scan_labels(folder: Path) -> tuple[dict[str, dict[str, ActLabel]], int]:
    """
    Every label in a folder, by act and labeller, and how many files fail `tdd labels check`.
    """
    found: dict[str, dict[str, ActLabel]] = {}
    bad = 0
    for path in sorted(folder.glob("*.yaml")):
        if check_file(path):
            bad += 1
            continue
        label = ActLabel(**yaml.safe_load(path.read_text(encoding="utf-8")))
        found.setdefault(label.celex, {})[label.labelled_by] = label
    return found, bad


def truth(by_labeller: dict[str, ActLabel]) -> ActLabel:
    """
    The label that is scored, when an act has more than one: nobody grades their own homework.
    """
    return next(by_labeller[who] for who in PREFERRED if who in by_labeller)


def load_labels(folder: Path) -> dict[str, ActLabel]:
    """
    The scored label per act. Stops when any file fails `tdd labels check`.
    """
    found, bad = scan_labels(folder)
    if bad:
        raise LabelError(f"{bad} label files fail the check. Run: tdd labels check {folder}")
    return {celex: truth(by) for celex, by in found.items()}


def _fields(label: ActLabel) -> dict[str, object]:
    conditions = label.conditions.model_dump() if label.conditions else {}
    return {
        "act_type": label.act_type,
        "kind": label.kind,
        "date_document": label.date_document,
        "date_publication": label.date_publication,
        "applicable_from_rule": label.applicable_from_rule,
        "product codes": _codes(label),
        "origins": {name_key(o) for o in label.origins},
        "duty_base": for_quote(label.duty_base or "").lower(),
        "company rows": label_rows(label),
        **{
            f"conditions.{key}": for_quote(value).lower() if isinstance(value, str) else value
            for key, value in conditions.items()
        },
    }


def agreement(found: dict[str, dict[str, ActLabel]]) -> tuple[int, dict[str, tuple[int, int]]]:
    """
    Where two people labelled one act: per field, how often they wrote the same thing.
    """
    pairs = [
        sorted(by.values(), key=lambda label: PREFERRED.index(label.labelled_by))[:2]
        for by in found.values()
        if len(by) > 1
    ]
    counts: dict[str, tuple[int, int]] = {}
    for first, second in pairs:
        a, b = _fields(first), _fields(second)
        for field in a:
            same, different = counts.get(field, (0, 0))
            counts[field] = (same + 1, different) if a[field] == b[field] else (same, different + 1)
    return len(pairs), counts


def agreement_lines(found: dict[str, dict[str, ActLabel]]) -> list[str]:
    n, counts = agreement(found)
    if not n:
        return []
    lines = ["", f"Two labels on {n} acts. Per field:"]
    return lines + [
        f"- {field}: {same} same, {diff} different" for field, (same, diff) in counts.items()
    ]


# ------------------------------------------------------------------ running it


def _model(
    celex: str, raw: bytes, offline: bool, cache: Path, *, exam: bool
) -> tuple[ActExtraction | None, bool]:
    """
    The model's reading, and True when the provider failed (a rate limit, an outage). That is
    a technical failure, not a wrong answer: the act is counted apart, and may be rerun.
    """
    try:
        sections = normalise(raw, celex)
        if offline:
            answer = extract.cached(celex, sections, cache)
        else:
            answer, _ = extract.ask(celex, sections, cache=cache, exam=exam)
        return (extract.to_extraction(answer) if answer else None), False
    except extract.WrongModel:  # another model answered: ask again later
        return None, True
    except ModelHTTPError as e:
        return None, e.status_code == 429 or e.status_code >= 500
    except ModelAPIError:  # the router cannot be reached: ask again later
        return None, True
    except (AgentRunError, ValueError):  # no answer, one that does not fit, an act it cannot read
        return None, False


def _read(
    celex: str, raw: bytes, offline: bool, cache: Path, *, exam: bool
) -> tuple[ActExtraction | None, bool, list[str]]:
    """
    _model, with any other error caught: a bug, not an answer. Wrong, and counted as a crash.
    """
    try:
        return *_model(celex, raw, offline, cache, exam=exam), []
    except extract.MissingKey:
        raise
    except Exception as e:
        return None, False, [f"model: {type(e).__name__}"]


def practice(folder: Path = LABELS, offline: bool = False, cache: Path = extract.CACHE) -> int:
    """
    The dry run on the practice set. Every act must be on the practice list.
    """
    found, bad = scan_labels(folder)
    if bad:
        print(f"{bad} label files fail the check. Run: tdd labels check {folder}")
        return 1
    if not found:
        print(f"no label files in {folder}")
        return 1
    results = []
    for celex, by in sorted(found.items()):
        try:
            raw = open_act(celex)
            model, technical, crashes = _read(celex, raw, offline, cache, exam=False)
        except NotOnPracticeList as e:
            print(f"{celex}: {e}; its label is left out")
            continue
        except extract.MissingKey as e:
            print(f"{e} Or score cached answers only: tdd eval run --offline")
            return 1
        results.append(score_act(celex, raw, truth(by), model, technical, crashes))
    title = "Practice set, tuned on. Not a result: the sealed exam is."
    print(report(results, title, agreement_lines(found)))
    return 0


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, cwd=REPO).stdout


def tags_at_head() -> set[str]:
    return set(_git("tag", "--points-at", "HEAD").split())


def tracked_changes() -> bool:
    return bool(_git("status", "--porcelain", "--untracked-files=no").strip())


def setup() -> str:
    """
    The commit and the prompt version: a second run must use the same as the first.
    """
    return f"{_git('rev-parse', 'HEAD').strip()} {extract.PROMPT_VERSION}"


def _lock_refuses(after_failure: str | None) -> str | None:
    """
    Why the lock stops this run, or None. The first line of the lock is the first run and
    its setup; every run adds a "completed" line when it finishes.
    """
    lock = RUN_ID.read_text(encoding="utf-8").splitlines() if RUN_ID.exists() else []
    if not lock:
        return None
    if not after_failure:
        return (
            f"The exam ran once already (run {lock[0].split()[0]}). A second run is allowed only "
            'after a technical failure: --after-failure "what failed".'
        )
    if lock[-1].endswith(" completed, 0 technical failures"):
        return "The last exam run completed without a technical failure. There is no second run."
    if lock[0].split()[1:] != setup().split():
        return "A second run needs the same commit and prompt version as the first."
    return None


def _start(run_id: str, after_failure: str | None) -> None:
    """
    Write the run into the lock before the first model call. No line is ever overwritten.
    """
    RUN_ID.parent.mkdir(parents=True, exist_ok=True)
    if not RUN_ID.exists():
        with RUN_ID.open("x", encoding="utf-8") as f:
            f.write(f"{run_id} {setup()}\n")
        return
    reason = CELEX_LIKE.sub("<act>", after_failure or "")[:200]
    with RUN_ID.open("a", encoding="utf-8") as f:
        f.write(f"{run_id} started again after: {reason}\n")
    with RERUNS.open("a", encoding="utf-8") as f:
        f.write(f"{run_id} {datetime.now(UTC).isoformat()} {reason}\n")


def _cannot_start(celexes: list[str], found: dict, bad: int, missing: int, blind: bool) -> str:
    """
    Everything that would spoil the run, as counts. Empty when the run can start.
    """
    router = os.environ.get("ROUTER_URL") and os.environ.get("ROUTER_TOKEN")
    unlabelled = sum(celex not in found for celex in celexes)
    seen = 0
    if blind:
        labels = [label for celex in celexes for label in found.get(celex, {}).values()]
        seen = sum(x.labelled_by == "lane_a" or x.labelled_from == "parser draft" for x in labels)
    problems = [
        f"{bad} label files fail the check" if bad else "",
        f"{unlabelled} acts have no label" if unlabelled else "",
        f"{seen} labels are by lane A or from a parser draft" if seen else "",
        f"{missing} acts cannot be opened" if missing else "",
        "no AI Router address or token" if not router else "",
    ]
    return "; ".join(p for p in problems if p)


def exam(
    acts_file: Path, folder: Path, after_failure: str | None = None, dry_run: bool = False
) -> int:
    """
    The sealed exam, run once. Refuses without the holdout-freeze tag, with changed files,
    or when it has run before. A second run only after a technical failure, with the same
    setup, and logged. Everything that can fail before the model is asked is checked first,
    so a broken setup does not use up the run. Messages give counts, never exam act ids.

    --dry-run runs the same command on the practice set, before the tag: no lock, no exam.
    """
    cache = extract.CACHE if dry_run else folder.parent / "model_cache"
    if not dry_run:
        if FREEZE_TAG not in tags_at_head():
            print(f"The exam runs only on the commit tagged {FREEZE_TAG}.")
            return 1
        if tracked_changes():
            print("The exam runs only on the tagged files: commit or undo your changes first.")
            return 1
        if any(p.resolve().is_relative_to(REPO) for p in (acts_file, folder, cache)):
            print("Keep the exam act list, its labels and its answers outside the repository.")
            return 1
        if refused := _lock_refuses(after_failure):
            print(refused)
            return 1

    try:
        lines = acts_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        print("The exam did not start: the act list cannot be read.")
        return 1
    celexes = sorted({line.strip() for line in lines if line.strip()})
    found, bad = scan_labels(folder)
    raws, missing = {}, 0
    for celex in celexes:
        try:
            raws[celex] = open_act(celex) if dry_run else open_act(celex, allowed=set(celexes))
        except (OSError, NotOnPracticeList):
            missing += 1
    if problems := _cannot_start(celexes, found, bad, missing, blind=not dry_run):
        print(f"The exam did not start: {problems}.")
        return 1

    run_id = uuid.uuid4().hex[:12]
    if dry_run:
        title = "Dry run of the exam command, on the practice set. Not a result."
    else:
        _start(run_id, after_failure)
        title = f"Sealed exam, run {run_id}, at tag {FREEZE_TAG}."
    results = []
    for celex in celexes:
        model, technical, crashes = _read(celex, raws[celex], False, cache, exam=not dry_run)
        label = truth(found[celex])
        results.append(score_act(celex, raws[celex], label, model, technical, crashes))
    text = report(results, title, agreement_lines({c: found[c] for c in celexes}))
    print(text)
    if not dry_run:
        saved = folder.parent / f"exam_report_{run_id}.md"  # next to the labels, outside the repo
        saved.write_text(text + "\n", encoding="utf-8")
        print(f"Saved to {saved}")
        failed = sum(r.technical for r in results)
        with RUN_ID.open("a", encoding="utf-8") as f:
            f.write(f"{run_id} completed, {failed} technical failures\n")
    return 0
