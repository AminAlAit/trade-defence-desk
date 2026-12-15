"""
B-15: three ways to find the act type from its title, scored the same way.

Lane B, a study (Should). The plan, the settings and the score were written down first, in
reports/b15_act_type_study.md, "The written promise". This module does what it says.

1. The title rules (B-05, triage.py), frozen on Fri 27 Nov.
2. TF-IDF plus logistic regression, trained on the 40 practice titles only.
3. openai/gpt-oss-120b on Groq, without examples.

    tdd study act-type practice                  # dry run, for information
    tdd study act-type exam LABELS.csv OUT_DIR   # the sealed exam, once

The exam labels (celex,act_type, by the owner of lane C) and every per-act answer stay
outside the repository: OUT_DIR must be outside it. The report names no exam act.
"""

from __future__ import annotations

import csv
import hashlib
import json
import sys
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, get_args

import numpy as np
from pydantic import BaseModel
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.pipeline import Pipeline, make_pipeline

from trade_defence_desk.triage import ACT_TYPES, RULES_VERSION, triage

REPO = Path(__file__).resolve().parents[2]
INDEX = REPO / "data" / "acts" / "index.csv"
PRACTICE = REPO / "data" / "evaluation" / "practice" / "practice_set.csv"
REPORT = REPO / "reports" / "b15_act_type_study.md"
PRACTICE_CACHE = REPO / "data" / "model_cache" / "b15_practice.json"
NOT_RUN = "## Results\n\nNot run yet.\n"

MODEL = "openai/gpt-oss-120b"
DUTY_TYPES = {"provisional", "definitive", "definitive_expiry_review"}
RESAMPLES, SEED = 2000, 0
WAIT = 20  # seconds between two tries of a model call

ActType = Literal[
    "registration",
    "initiation",
    "provisional",
    "definitive",
    "definitive_expiry_review",
    "extension",
    "amendment",
    "correction",
    "repeal",
    "termination",
    "undertaking",
    "exemption",
    "safeguard",
    "other",
]
assert get_args(ActType) == ACT_TYPES, "the study's types must be the rules' types"

# ------------------------------------------------------------------ the data


@dataclass(frozen=True)
class Act:
    celex: str
    title: str
    act_type: str  # the label, by a person


def titles(index: Path = INDEX) -> dict[str, str]:
    with index.open(encoding="utf-8") as f:
        return {row["celex"]: " ".join(row["title"].split()) for row in csv.DictReader(f)}


def labelled(labels: Path, index: Path = INDEX) -> list[Act]:
    """
    The acts of a label file (columns celex and act_type), with their stored titles.
    """
    known = titles(index)
    with labels.open(encoding="utf-8") as f:
        rows = list(csv.DictReader(f))
    acts = []
    for row in rows:
        celex, act_type = row["celex"].strip(), row["act_type"].strip()
        if act_type not in ACT_TYPES:
            raise ValueError(f"{labels.name}: {act_type!r} is not one of the 14 act types")
        if not known.get(celex):
            raise ValueError(f"{labels.name}: no stored title for one of the acts")
        acts.append(Act(celex, known[celex], act_type))
    return acts


# ------------------------------------------------------------------ the three methods


def by_rules(act: Act) -> str:
    # The CELEX number only tells a notice from an act; every act here is a regulation
    # or a decision, so the rules read the title alone.
    return triage(act.celex, act.title).act_type


def trained_model() -> Pipeline:
    """
    The settings of the written promise. Not tuned.
    """
    return make_pipeline(
        TfidfVectorizer(
            lowercase=True,
            ngram_range=(1, 2),
            token_pattern=r"(?u)\b[a-z][a-z-]+\b",
            sublinear_tf=True,
        ),
        LogisticRegression(C=10, class_weight="balanced", max_iter=5000, random_state=0),
    )


def train(acts: Sequence[Act]) -> Pipeline:
    model = trained_model()
    model.fit([a.title for a in acts], [a.act_type for a in acts])
    return model


MEANINGS = {
    "registration": "makes imports subject to registration, so a duty may be collected later",
    "initiation": "starts an investigation or a proceeding",
    "provisional": "imposes a provisional anti-dumping or countervailing duty",
    "definitive": "imposes a definitive anti-dumping or countervailing duty",
    "definitive_expiry_review": "imposes a definitive duty following an expiry review",
    "extension": "extends a duty to other goods, or to goods sent from another country",
    "amendment": "amends an earlier act",
    "correction": "corrects an earlier act, or is a corrigendum",
    "repeal": "repeals an earlier act",
    "termination": "terminates an investigation, a proceeding or a measure",
    "undertaking": "accepts a price undertaking",
    "exemption": "grants, revokes or concerns exemptions from an extended duty",
    "safeguard": "concerns a safeguard measure",
    "other": "none of the above",
}
assert tuple(MEANINGS) == ACT_TYPES

INSTRUCTIONS = (
    "You read the title of an EU trade defence act and give its type. Decide by the act's "
    "main action: the words right after the act's own date. Answer with exactly one type.\n\n"
    "Types:\n" + "\n".join(f"- {name}: {meaning}" for name, meaning in MEANINGS.items())
)
PROMPT_VERSION = hashlib.sha256(INSTRUCTIONS.encode()).hexdigest()[:12]


class Answer(BaseModel):
    act_type: ActType


Ask = Callable[[str], str]


def groq_asker() -> Ask:
    """
    One question per title to openai/gpt-oss-120b on Groq, temperature 0.
    """
    from pydantic_ai import Agent
    from pydantic_ai.models.groq import GroqModel

    from trade_defence_desk.demo import load_env

    load_env()
    agent = Agent(
        GroqModel(MODEL),
        output_type=Answer,
        instructions=INSTRUCTIONS,
        model_settings={"temperature": 0},
    )
    return lambda title: agent.run_sync(title).output.act_type


def by_language_model(acts: Sequence[Act], ask: Ask, cache: Path) -> list[str]:
    """
    The model's type for each act, cached by title and prompt version. A call that fails
    three times is "failed", which counts as wrong.
    """
    stored = json.loads(cache.read_text(encoding="utf-8")) if cache.exists() else {}
    answers = []
    for act in acts:
        key = hashlib.sha256(f"{PROMPT_VERSION}\n{act.title}".encode()).hexdigest()[:16]
        if key not in stored:
            stored[key] = _ask_three_times(ask, act.title)
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(stored, indent=1, sort_keys=True) + "\n", "utf-8")
        answers.append(stored[key])
    return answers


def _ask_three_times(ask: Ask, title: str) -> str:
    for attempt in range(3):
        try:
            return ask(title)
        except Exception as e:  # rate limit, time-out, an answer outside the 14 types
            print(
                f"  model call failed ({type(e).__name__}), try {attempt + 1} of 3", file=sys.stderr
            )
            if attempt < 2:
                time.sleep(WAIT)
    return "failed"


# ------------------------------------------------------------------ the score


@dataclass(frozen=True)
class Score:
    n: int
    macro_f1: float
    low: float
    high: float
    right: int
    duty_as_other: int
    duty_acts: int


def macro_f1(truth: Sequence[str], answers: Sequence[str], types: Sequence[str]) -> float:
    """
    The same number as sklearn's f1_score(labels=types, average="macro", zero_division=0),
    written out: the bootstrap calls it 2,000 times, and sklearn is slow at that.
    """
    t, a = np.asarray(truth), np.asarray(answers)
    scores = []
    for name in types:
        true_pos = int(np.sum((t == name) & (a == name)))
        both = int(np.sum(t == name)) + int(np.sum(a == name))
        scores.append(2 * true_pos / both if both else 0.0)
    return float(np.mean(scores)) if scores else 0.0


def score(truth: Sequence[str], answers: Sequence[str]) -> Score:
    """
    Macro-F1 over the types in the labels, with a 95 % percentile bootstrap interval.
    """
    types = sorted(set(truth))
    rng = np.random.default_rng(SEED)
    t, a = np.array(truth), np.array(answers)
    # Each resample is scored as defined: over the types in its own labels. With the
    # full list, a type a resample happens to miss would score 0 for every method.
    samples = []
    for i in rng.integers(0, len(t), (RESAMPLES, len(t))):
        samples.append(macro_f1(t[i], a[i], sorted(set(t[i]))))
    duty = [(x, y) for x, y in zip(truth, answers, strict=True) if x in DUTY_TYPES]
    return Score(
        n=len(truth),
        macro_f1=macro_f1(truth, answers, types),
        low=float(np.percentile(samples, 2.5)),
        high=float(np.percentile(samples, 97.5)),
        right=sum(x == y for x, y in zip(truth, answers, strict=True)),
        duty_as_other=sum(y == "other" for _, y in duty),
        duty_acts=len(duty),
    )


def leave_one_out(acts: Sequence[Act]) -> list[str]:
    """
    The trained model on each practice act, trained on the 39 others.
    """
    return [str(train([b for b in acts if b is not a]).predict([a.title])[0]) for a in acts]


# ------------------------------------------------------------------ the report


def results_table(scores: dict[str, Score]) -> str:
    names = list(scores)
    lines = ["| | " + " | ".join(names) + " |", "|---" * (len(names) + 1) + "|"]

    def row(label: str, cell: Callable[[Score], str]) -> None:
        lines.append(f"| {label} | " + " | ".join(cell(scores[n]) for n in names) + " |")

    row("**macro-F1**", lambda s: f"**{s.macro_f1:.2f}**")
    row("95 % interval", lambda s: f"{s.low:.2f} to {s.high:.2f}")
    row("acts typed right", lambda s: f"{s.right} of {s.n} ({100 * s.right / s.n:.0f} %)")
    row('duty acts read as "other"', lambda s: f"{s.duty_as_other} of {s.duty_acts}")
    return "\n".join(lines)


def confusion(truth: Sequence[str], answers: Sequence[str]) -> str:
    """
    The wrong answers as type pairs, with counts: no act is named.
    """
    pairs: dict[tuple[str, str], int] = {}
    for x, y in zip(truth, answers, strict=True):
        if x != y:
            pairs[(x, y)] = pairs.get((x, y), 0) + 1
    if not pairs:
        return "No wrong answers."
    lines = ["| true type | answered | acts |", "|---|---|---|"]
    lines += [f"| {x} | {y} | {n} |" for (x, y), n in sorted(pairs.items())]
    return "\n".join(lines)


METHODS = ("title rules", "TF-IDF + logistic regression", MODEL)


def practice(ask: Ask | None = None) -> int:
    """
    The dry run on the practice set. For information: it changes no setting.
    """
    acts = labelled(PRACTICE)
    truth = [a.act_type for a in acts]
    answers = {METHODS[0]: [by_rules(a) for a in acts], METHODS[1]: leave_one_out(acts)}
    answers[METHODS[2]] = by_language_model(acts, ask or groq_asker(), PRACTICE_CACHE)
    print(f"Practice set, {len(acts)} acts. The trained model: leave-one-out.\n")
    print(results_table({name: score(truth, a) for name, a in answers.items()}))
    for name, a in answers.items():
        print(f"\n{name}, wrong answers:\n\n{confusion(truth, a)}")
    return 0


def _outside_repo(path: Path) -> bool:
    return not path.resolve().is_relative_to(REPO)


def exam(labels: Path, out: Path, ask: Ask | None = None, report: Path = REPORT) -> int:
    """
    The sealed exam, once. Writes the results into the report, the per-act answers to OUT.
    """
    text = report.read_text(encoding="utf-8")
    if NOT_RUN not in text:
        print("The report already has results: the exam runs once.", file=sys.stderr)
        return 1
    if not (_outside_repo(labels) and _outside_repo(out)):
        print("The labels and OUT must be outside the repository.", file=sys.stderr)
        return 1
    out.mkdir(parents=True, exist_ok=True)
    acts = labelled(labels)
    truth = [a.act_type for a in acts]
    model = train(labelled(PRACTICE))
    answers = {
        METHODS[0]: [by_rules(a) for a in acts],
        METHODS[1]: [str(x) for x in model.predict([a.title for a in acts])],
        METHODS[2]: by_language_model(acts, ask or groq_asker(), out / "b15_llm_cache.json"),
    }
    run_id = uuid.uuid4().hex[:12]
    with (out / f"b15_exam_answers_{run_id}.csv").open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["celex", "title", "label", *METHODS])
        for i, a in enumerate(acts):
            writer.writerow([a.celex, a.title, a.act_type, *(answers[m][i] for m in METHODS)])

    scores = {name: score(truth, a) for name, a in answers.items()}
    body = [
        "## Results",
        "",
        f"Run `{run_id}` on {datetime.now(UTC):%Y-%m-%d %H:%M} UTC, once, on the "
        f"{len(acts)} exam acts. Rules version `{RULES_VERSION}`, prompt version "
        f"`{PROMPT_VERSION}`. Act types in the labels: {len(set(truth))}.",
        "",
        results_table(scores),
        "",
        "### Wrong answers, as type pairs",
        "",
    ]
    for name, a in answers.items():
        body += [f"**{name}**", "", confusion(truth, a), ""]
    failed = sum(x == "failed" for x in answers[METHODS[2]])
    if failed:
        body += [f"The language model failed three times on {failed} acts: counted as wrong.", ""]
    report.write_text(text.replace(NOT_RUN, "\n".join(body)), encoding="utf-8")
    print(f"Run {run_id}: results in {report}, per-act answers in {out}", file=sys.stderr)
    return 0
