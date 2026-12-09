"""
The harness: the interval numbers of example 09, the counting on 2026/2393, and the exam lock.
The end-to-end runs use the recorded model answers, as in the automatic checks.
"""

import json
import shutil
from decimal import Decimal
from pathlib import Path

import pytest
import yaml

from trade_defence_desk import evaluate
from trade_defence_desk.contracts.lane_a import DutyRow
from trade_defence_desk.evaluate import (
    LabelError,
    interval,
    label_rows,
    load_labels,
    mcnemar,
    report,
    score_act,
    system_rows,
)
from trade_defence_desk.extract import act_text, cache_key, to_extraction
from trade_defence_desk.labels import ActLabel
from trade_defence_desk.normalise import load_sample, normalise
from trade_defence_desk.parse_tables import parse_duty_rows

DOCS = Path(__file__).parents[1] / "docs" / "examples" / "sample_label_32026R2393.yaml"
RECORDED = Path(__file__).parent / "fixtures" / "model_answers"


def sample() -> dict:
    return yaml.safe_load(DOCS.read_text(encoding="utf-8"))


def recorded(celex: str) -> dict:
    return json.loads((RECORDED / f"{celex}.json").read_text(encoding="utf-8"))


def cache_with_recordings(folder: Path) -> Path:
    """The recorded answers, named the way the model cache names them."""
    folder.mkdir(parents=True, exist_ok=True)
    for path in RECORDED.glob("*.json"):
        celex = path.stem
        text = act_text(normalise(load_sample(celex), celex))
        shutil.copy(path, folder / f"{celex}.{cache_key(text)}.json")
    return folder


@pytest.mark.parametrize(
    "k, n, low, high",
    [(10, 12, 0.55, 0.95), (8, 12, 0.39, 0.86), (9, 9, 0.66, 1.0), (25, 25, 0.86, 1.0)],
)
def test_intervals_from_example_09(k, n, low, high):
    got = interval(k, n)
    assert (round(got[0], 2), round(got[1], 2)) == (low, high)


def test_the_exact_end_at_zero():
    assert interval(0, 10) == (0.0, pytest.approx(1 - 0.025**0.1))


def test_mcnemar_exact():
    assert mcnemar(0, 0) == 1.0
    assert mcnemar(2, 0) == 0.5
    assert mcnemar(5, 1) == pytest.approx(2 * 7 / 64)


def test_the_parser_matches_the_hand_written_2393():
    label = ActLabel(**sample())
    assert label_rows(label) == system_rows(parse_duty_rows(load_sample("32026R2393")))


def test_one_wrong_row_makes_the_act_wrong():
    label = ActLabel(**sample())
    model = to_extraction(recorded("32026R2393"))
    model.duty_rows[1].names = model.duty_rows[1].names[:1]  # the grouped cell, half read
    result = score_act("32026R2393", load_sample("32026R2393"), label, model)
    assert (result.parser_right, result.model_right) == (True, False)
    assert not result.accepted and not result.combined_right  # sent to a person
    assert result.rows["model"] == (8, 8, 7)
    assert result.fallback == {"parser": True, "model": True}


def _rows(*rows: tuple[str | None, str, str, str]) -> list[DutyRow]:
    return [
        DutyRow(
            taric_additional_code=code,
            origin_country=country,
            category=category,
            rate_pct=Decimal(rate),
            rate_text=f"{rate} %",
            names=["Foo Co., Ltd"] if category == "individual" else [],
            section_id="art_1.2",
        )
        for code, country, category, rate in rows
    ]


def test_two_countries_share_the_catch_all_code():
    # Each country has its own 8999 row; the label can write 8999 only once.
    label = ActLabel(
        **sample()
        | {
            "company_rows": [
                {"code": "8999", "category": "residual", "rate": "50,0"},
                {"code": None, "category": "residual", "rate": "30,0"},
            ]
        }
    )
    rows = _rows(("8999", "CN", "residual", "50.0"), ("8999", "IN", "residual", "30.0"))
    assert label_rows(label) == system_rows(rows)


def test_a_company_row_still_needs_its_own_code():
    label = ActLabel(
        **sample()
        | {
            "company_rows": [
                {
                    "code": "C123",
                    "category": "individual",
                    "rate": "10,0",
                    "names": ["Foo Co., Ltd"],
                }
            ]
        }
    )
    assert label_rows(label) != system_rows(_rows(("C124", "CN", "individual", "10.0")))


def test_a_crash_counts_as_wrong(monkeypatch):
    def refuse(raw):
        raise ValueError("odd table")

    monkeypatch.setattr(evaluate, "parse_duty_rows", refuse)
    result = score_act("32026R2393", load_sample("32026R2393"), ActLabel(**sample()), None)
    assert not result.parser_right and result.rows["parser"] == (8, 0, 0)


def test_the_report_states_n_and_coverage():
    label = ActLabel(**sample())
    model = to_extraction(recorded("32026R2393"))
    model.duty_rows[1].names = list(label.company_rows[1].names)
    result = score_act("32026R2393", load_sample("32026R2393"), label, model)
    text = report([result], "Test")
    assert "n = 1 with a company table" in text
    assert "| Parser only | 1 of 1 | 100 % | 2 % to 100 % |" in text  # 0.025 ** (1 / 1)
    assert "| Combined | 1 of 1 | 100 % |" in text


def test_the_label_of_another_lane_wins(tmp_path):
    for who in ("lane_a", "lane_b"):
        data = sample() | {"labelled_by": who}
        (tmp_path / f"32026R2393.{who}.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    assert load_labels(tmp_path)["32026R2393"].labelled_by == "lane_b"


def test_a_bad_label_stops_the_run(tmp_path):
    data = sample()
    data["company_rows"][0]["rate"] = "39.8"
    (tmp_path / "32026R2393.lane_b.yaml").write_text(yaml.safe_dump(data), encoding="utf-8")
    with pytest.raises(LabelError, match="tdd labels check"):
        load_labels(tmp_path)


def test_the_practice_dry_run_from_recorded_answers(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    labels = tmp_path / "labels"
    labels.mkdir()
    (labels / "32026R2393.lane_b.yaml").write_text(yaml.safe_dump(sample()), encoding="utf-8")
    cache = cache_with_recordings(tmp_path / "cache")
    assert evaluate.practice(labels, offline=True, cache=cache) == 0
    out = capsys.readouterr().out
    assert out.startswith("Practice set, tuned on.")
    assert "acts with no model answer: 0" in out


@pytest.fixture
def exam_room(tmp_path, monkeypatch):
    """A fake exam: one act, its label and cache outside the repo, and a tagged commit."""
    monkeypatch.chdir(tmp_path)
    outside = tmp_path / "keeper"
    (outside / "labels").mkdir(parents=True)
    (outside / "labels" / "32026R2393.lane_b.yaml").write_text(
        yaml.safe_dump(sample()), encoding="utf-8"
    )
    cache_with_recordings(outside / "model_cache")
    (outside / "acts.txt").write_text("32026R2393\n", encoding="utf-8")
    monkeypatch.setattr(evaluate, "tags_at_head", lambda: {"holdout-freeze"})
    monkeypatch.setattr(evaluate, "tracked_changes", lambda: False)
    return outside


def test_the_exam_refuses_without_the_tag(exam_room, monkeypatch, capsys):
    monkeypatch.setattr(evaluate, "tags_at_head", lambda: set())
    assert evaluate.exam(exam_room / "acts.txt", exam_room / "labels") == 1
    assert "only on the commit tagged holdout-freeze" in capsys.readouterr().out
    assert not evaluate.RUN_ID.exists()


def test_the_exam_refuses_changed_files(exam_room, monkeypatch, capsys):
    monkeypatch.setattr(evaluate, "tracked_changes", lambda: True)
    assert evaluate.exam(exam_room / "acts.txt", exam_room / "labels") == 1


def test_the_exam_runs_once(exam_room, capsys):
    assert evaluate.exam(exam_room / "acts.txt", exam_room / "labels") == 0
    first = evaluate.RUN_ID.read_text(encoding="utf-8")
    assert "Sealed exam, run" in capsys.readouterr().out

    assert evaluate.exam(exam_room / "acts.txt", exam_room / "labels") == 1
    assert "ran once already" in capsys.readouterr().out

    reason = "Groq timed out on every act"
    assert evaluate.exam(exam_room / "acts.txt", exam_room / "labels", reason) == 0
    assert evaluate.RUN_ID.read_text(encoding="utf-8") == first  # never overwritten
    assert reason in evaluate.RERUNS.read_text(encoding="utf-8")
