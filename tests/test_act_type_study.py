"""
B-15, the act-type study: the three methods and the score, with a fake language model.

No test calls Groq. The stand-in for the sealed exam is a few practice acts in tmp_path.
"""

import csv

import pytest

from trade_defence_desk import act_type_study as study
from trade_defence_desk.act_type_study import Act

TITLE = (
    "Commission Implementing Regulation (EU) 2026/2393 of 29 October 2026 imposing a "
    "definitive anti-dumping duty on imports of certain non-woven needle-punched sheets"
)


def test_the_rules_read_the_title():
    assert study.by_rules(Act("32026R2393", TITLE, "definitive")) == "definitive"


def test_the_trained_model_learns_from_the_practice_set_only():
    acts = study.labelled(study.PRACTICE)
    assert len(acts) == 40
    model = study.train(acts)
    assert set(model.classes_) == {a.act_type for a in acts}
    assert set(model.classes_) <= set(study.ACT_TYPES)


def test_leave_one_out_answers_every_practice_act_without_seeing_it():
    acts = study.labelled(study.PRACTICE)[:12]
    answers = study.leave_one_out(acts)
    assert len(answers) == 12 and set(answers) <= set(study.ACT_TYPES)


def test_a_perfect_answer_scores_one():
    truth = ["definitive", "provisional", "amendment", "definitive"]
    result = study.score(truth, truth)
    assert (result.macro_f1, result.low, result.high, result.right) == (1.0, 1.0, 1.0, 4)


def test_a_duty_act_read_as_other_is_counted():
    truth = ["definitive", "provisional", "amendment", "definitive_expiry_review"]
    answers = ["other", "provisional", "other", "definitive"]
    result = study.score(truth, answers)
    assert (result.duty_as_other, result.duty_acts, result.right) == (1, 3, 1)
    assert 0 < result.macro_f1 < 1
    assert result.low <= result.macro_f1 <= result.high


def test_macro_f1_counts_only_the_types_in_the_labels():
    # "repeal" is never a label: answering it lowers recall, it adds no type of its own
    assert (
        study.macro_f1(
            ["definitive", "amendment"], ["definitive", "repeal"], ["amendment", "definitive"]
        )
        == 0.5
    )


def test_macro_f1_is_sklearns_number():
    from sklearn.metrics import f1_score

    truth = ["definitive", "provisional", "amendment", "definitive", "correction"] * 3
    answers = ["definitive", "other", "amendment", "provisional", "failed"] * 3
    types = sorted(set(truth))
    expected = f1_score(truth, answers, labels=types, average="macro", zero_division=0)
    assert study.macro_f1(truth, answers, types) == pytest.approx(expected)


def test_the_model_answers_are_cached(tmp_path):
    calls = []

    def ask(title):
        calls.append(title)
        return "definitive"

    acts = [Act("x", TITLE, "definitive")] * 2
    cache = tmp_path / "cache.json"
    assert study.by_language_model(acts, ask, cache) == ["definitive", "definitive"]
    assert study.by_language_model(acts, ask, cache) == ["definitive", "definitive"]
    assert len(calls) == 1


def test_a_call_that_fails_three_times_counts_as_failed(tmp_path, monkeypatch):
    monkeypatch.setattr(study, "WAIT", 0)
    calls = []

    def ask(title):
        calls.append(title)
        raise TimeoutError

    acts = [Act("x", TITLE, "definitive")]
    assert study.by_language_model(acts, ask, tmp_path / "c.json") == ["failed"]
    assert len(calls) == 3
    assert study.score(["definitive"], ["failed"]).right == 0


def test_a_label_outside_the_14_types_is_refused(tmp_path):
    labels = tmp_path / "labels.csv"
    labels.write_text("celex,act_type\n32026R2393,new_duty\n", encoding="utf-8")
    with pytest.raises(ValueError, match="not one of the 14"):
        study.labelled(labels)


# ------------------------------------------------------------------ the exam, once


@pytest.fixture
def stand_in(tmp_path):
    """Five practice acts as a stand-in exam, and a fresh copy of the report."""
    acts = study.labelled(study.PRACTICE)[:5]
    labels = tmp_path / "labels.csv"
    with labels.open("w", newline="", encoding="utf-8") as f:
        writer = csv.writer(f)
        writer.writerow(["celex", "act_type"])
        writer.writerows([a.celex, a.act_type] for a in acts)
    report = tmp_path / "report.md"
    report.write_text("# B-15\n\n" + study.NOT_RUN, encoding="utf-8")
    return acts, labels, report, tmp_path / "out"


def test_the_exam_writes_counts_and_names_no_act(stand_in):
    acts, labels, report, out = stand_in
    assert study.exam(labels, out, ask=lambda title: "definitive", report=report) == 0
    text = report.read_text(encoding="utf-8")
    assert "**macro-F1**" in text and study.NOT_RUN not in text
    assert not any(a.celex in text or a.title in text for a in acts)
    (answers,) = out.glob("b15_exam_answers_*.csv")
    assert all(a.celex in answers.read_text(encoding="utf-8") for a in acts)


def test_the_exam_runs_once(stand_in):
    _, labels, report, out = stand_in
    study.exam(labels, out, ask=lambda title: "definitive", report=report)
    assert study.exam(labels, out, ask=lambda title: "definitive", report=report) == 1


def test_the_exam_refuses_a_folder_inside_the_repository(stand_in):
    _, labels, report, _ = stand_in
    inside = study.REPO / "data" / "b15_out"
    assert study.exam(labels, inside, ask=lambda title: "definitive", report=report) == 1
    assert not inside.exists()
    assert study.NOT_RUN in report.read_text(encoding="utf-8")
