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
from pydantic_ai import ModelHTTPError
from pydantic_ai.exceptions import ModelConnectionError

from trade_defence_desk import evaluate, extract
from trade_defence_desk.contracts.lane_a import DutyRow
from trade_defence_desk.evaluate import (
    ActResult,
    LabelError,
    bootstrap,
    has_table,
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
    monkeypatch.setattr(evaluate, "RUN_ID", tmp_path / "exam_run_id.txt")
    monkeypatch.setattr(evaluate, "RERUNS", tmp_path / "exam_reruns.txt")
    monkeypatch.setenv("ROUTER_URL", "http://router.invalid/v1")
    monkeypatch.setenv("ROUTER_TOKEN", "only-cached-answers-are-used")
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
    acts, labels = exam_room / "acts.txt", exam_room / "labels"
    assert evaluate.exam(acts, labels) == 0
    assert "Sealed exam, run" in capsys.readouterr().out
    lock = evaluate.RUN_ID.read_text(encoding="utf-8").splitlines()
    assert lock[0].split()[1:] == evaluate.setup().split()  # the commit and prompt version
    assert lock[1].endswith("completed, 0 technical failures")

    assert evaluate.exam(acts, labels) == 1
    assert "ran once already" in capsys.readouterr().out
    assert evaluate.exam(acts, labels, "it looked wrong") == 1  # no second try at a good run
    assert "There is no second run" in capsys.readouterr().out


def test_a_second_run_only_after_a_technical_failure(exam_room, monkeypatch, capsys):
    acts, labels = exam_room / "acts.txt", exam_room / "labels"
    real = evaluate._model
    monkeypatch.setattr(evaluate, "_model", lambda *a, exam: (None, True))  # Groq is down
    assert evaluate.exam(acts, labels) == 0
    assert "the provider failed (technical, may be rerun): 1" in capsys.readouterr().out
    first = evaluate.RUN_ID.read_text(encoding="utf-8").splitlines()[0]

    monkeypatch.setattr(evaluate, "_model", real)
    monkeypatch.setattr(evaluate, "setup", lambda: "another-commit v9")
    assert evaluate.exam(acts, labels, "Groq was down") == 1
    assert "same commit and prompt version" in capsys.readouterr().out

    monkeypatch.undo()
    monkeypatch.setattr(evaluate, "tags_at_head", lambda: {"holdout-freeze"})
    monkeypatch.setattr(evaluate, "tracked_changes", lambda: False)
    monkeypatch.setattr(evaluate, "RUN_ID", exam_room.parent / "exam_run_id.txt")
    monkeypatch.setattr(evaluate, "RERUNS", exam_room.parent / "exam_reruns.txt")
    monkeypatch.setenv("ROUTER_URL", "http://router.invalid/v1")
    monkeypatch.setenv("ROUTER_TOKEN", "only-cached-answers-are-used")
    assert evaluate.exam(acts, labels, "Groq was down for 32026R2393") == 0
    lock = evaluate.RUN_ID.read_text(encoding="utf-8").splitlines()
    assert lock[0] == first  # never overwritten
    assert lock[-1].endswith("completed, 0 technical failures")
    log = evaluate.RERUNS.read_text(encoding="utf-8")
    assert "Groq was down for <act>" in log and "32026R2393" not in log


@pytest.mark.parametrize("broken", ["no acts file", "a bad label", "an unlabelled act", "no key"])
def test_a_broken_setup_does_not_use_up_the_exam(exam_room, monkeypatch, capsys, broken):
    acts = exam_room / "acts.txt"
    if broken == "no acts file":
        acts = exam_room / "missing.txt"
    elif broken == "a bad label":
        (exam_room / "labels" / "32026R2393.lane_b.yaml").write_text("celex: [", encoding="utf-8")
    elif broken == "an unlabelled act":
        acts.write_text("32026R2393\n32026R2311\n", encoding="utf-8")
    else:
        monkeypatch.delenv("ROUTER_TOKEN")
    assert evaluate.exam(acts, exam_room / "labels") == 1
    assert "The exam did not start" in capsys.readouterr().out
    assert not evaluate.RUN_ID.exists()


def test_the_exam_asks_the_model_in_exam_mode(exam_room, monkeypatch):
    modes = []
    real = evaluate._model

    def spy(celex, raw, offline, cache, *, exam):
        modes.append((offline, exam))
        return real(celex, raw, offline, cache, exam=exam)

    monkeypatch.setattr(evaluate, "_model", spy)
    assert evaluate.exam(exam_room / "acts.txt", exam_room / "labels") == 0
    assert modes == [(False, True)]  # a real answer, with traces off


def test_a_model_answer_that_does_not_fit_counts_as_none(tmp_path):
    cache = cache_with_recordings(tmp_path)
    for path in cache.glob("32026R2393.*.json"):
        broken = json.loads(path.read_text(encoding="utf-8"))
        broken["reading"]["duty_rows"][0]["category"] = "sampled"
        path.write_text(json.dumps(broken), encoding="utf-8")
    raw = load_sample("32026R2393")
    assert evaluate._model("32026R2393", raw, True, cache, exam=False) == (None, False)


def test_when_the_act_applies_read_both_ways():
    model = to_extraction(recorded("32026R2393"))
    rule = model.applies_from_rule
    assert rule is not None
    longer = "the day following that of its publication in the Official Journal"
    for value, expected in (
        (longer, "day_after_publication"),
        ("its publication", None),
        ("publication", None),
    ):
        model.applies_from_rule = rule.model_copy(update={"value": value})
        assert evaluate._applies_from(model) == expected, value


def test_combined_needs_the_parser_right_and_the_table_accepted():
    label = ActLabel(**sample())
    result = score_act("32026R2393", load_sample("32026R2393"), label, None)
    accepted_but_wrong = ActResult(**(vars(result) | {"accepted": True, "parser_right": False}))
    assert not accepted_but_wrong.combined_right
    assert ActResult(**(vars(result) | {"accepted": True})).combined_right


def test_only_acts_with_a_coded_row_count():
    assert has_table(ActLabel(**sample()))
    country_wide = sample() | {
        "company_rows": [{"category": "country_wide", "rate": "15,8"}],
        "act_type": "definitive_expiry_review",
    }
    assert not has_table(ActLabel(**country_wide))


def test_the_bootstrap_is_fixed_and_sane():
    acts = [(8, 8), (7, 8), (8, 8), (0, 8), (8, 8)]
    low, high = bootstrap(acts)
    assert bootstrap(acts) == (low, high)  # the same draws every time
    assert 0 <= low < 31 / 40 < high <= 1
    assert bootstrap([(1, 2)] * 10) == (0.5, 0.5)


def test_exam_messages_never_name_an_act(exam_room, capsys):
    (exam_room / "acts.txt").write_text("32026R2393\n32099R0777\n", encoding="utf-8")
    bad = exam_room / "labels" / "32099R0777.lane_b.yaml"
    bad.write_text("celex: [32099R0777", encoding="utf-8")
    assert evaluate.exam(exam_room / "acts.txt", exam_room / "labels") == 1
    out = capsys.readouterr().out
    assert "1 label files fail the check" in out and "1 acts cannot be opened" in out
    assert "32099R0777" not in out and "32026R2393" not in out


@pytest.mark.parametrize("change", [{"labelled_by": "lane_a"}, {"labelled_from": "parser draft"}])
def test_the_exam_takes_only_blind_labels_from_lanes_b_and_c(exam_room, capsys, change):
    label = exam_room / "labels" / "32026R2393.lane_b.yaml"
    label.unlink()
    data = sample() | change
    name = f"32026R2393.{data['labelled_by']}.yaml"
    (exam_room / "labels" / name).write_text(yaml.safe_dump(data), encoding="utf-8")
    assert evaluate.exam(exam_room / "acts.txt", exam_room / "labels") == 1
    assert "labels are by lane A or from a parser draft" in capsys.readouterr().out
    assert not evaluate.RUN_ID.exists()


def test_the_exam_stays_outside_the_repository(exam_room, capsys):
    inside = evaluate.REPO / "docs" / "examples"
    assert evaluate.exam(exam_room / "acts.txt", inside) == 1
    assert "outside the repository" in capsys.readouterr().out


def test_the_dry_run_needs_no_tag_and_leaves_no_lock(exam_room, monkeypatch, capsys):
    monkeypatch.setattr(evaluate, "tags_at_head", lambda: set())
    monkeypatch.setattr(extract, "CACHE", exam_room / "model_cache")
    data = sample() | {"labelled_by": "lane_a", "labelled_from": "parser draft"}
    (exam_room / "labels" / "32026R2393.lane_a.yaml").write_text(
        yaml.safe_dump(data), encoding="utf-8"
    )
    acts, labels = exam_room / "acts.txt", exam_room / "labels"
    assert evaluate.exam(acts, labels, dry_run=True) == 0
    out = capsys.readouterr().out
    assert out.startswith("Dry run of the exam command, on the practice set.")
    assert "Two labels on 1 acts" in out
    assert not evaluate.RUN_ID.exists()


def test_two_labels_are_compared_per_field():
    first = ActLabel(**sample())
    second = ActLabel(**(sample() | {"labelled_by": "lane_c", "kind": "CVD"}))
    n, counts = evaluate.agreement({"32026R2393": {"lane_b": first, "lane_c": second}})
    assert n == 1
    assert counts["kind"] == (0, 1) and counts["company rows"] == (1, 0)


def test_a_rate_limit_is_a_technical_failure(monkeypatch):
    def busy(*args, **kwargs):
        raise ModelHTTPError(status_code=429, model_name="test")

    monkeypatch.setattr(extract, "ask", busy)
    raw = load_sample("32026R2393")
    assert evaluate._model("32026R2393", raw, False, Path("x"), exam=True) == (None, True)


def test_another_model_is_a_technical_failure(monkeypatch):
    def other(*args, **kwargs):
        raise extract.WrongModel(["codestral-latest"])

    monkeypatch.setattr(extract, "ask", other)
    raw = load_sample("32026R2393")
    assert evaluate._model("32026R2393", raw, False, Path("x"), exam=True) == (None, True)


def test_an_act_nothing_can_read_does_not_end_the_exam(exam_room, monkeypatch, capsys):
    def unreadable(raw, celex):
        raise ValueError("no body in this XHTML")

    monkeypatch.setattr(evaluate, "normalise", unreadable)
    assert evaluate.exam(exam_room / "acts.txt", exam_room / "labels") == 0
    assert "acts with no model answer: 1" in capsys.readouterr().out
    lock = evaluate.RUN_ID.read_text(encoding="utf-8").splitlines()
    assert lock[1].endswith("completed, 0 technical failures")


def test_an_unreachable_router_is_a_technical_failure(monkeypatch):
    def down(*args, **kwargs):
        raise ModelConnectionError("glm-5.3", "Connection error.")

    monkeypatch.setattr(extract, "ask", down)
    raw = load_sample("32026R2393")
    assert evaluate._model("32026R2393", raw, False, Path("x"), exam=True) == (None, True)


def test_the_exam_report_is_saved_next_to_the_labels(exam_room, capsys):
    assert evaluate.exam(exam_room / "acts.txt", exam_room / "labels") == 0
    saved = list(exam_room.glob("exam_report_*.md"))
    assert len(saved) == 1
    assert saved[0].read_text(encoding="utf-8").startswith("Sealed exam, run")


def test_a_parser_bug_is_counted_as_a_crash(monkeypatch):
    def broken(raw):
        raise KeyError("oops")

    monkeypatch.setattr(evaluate, "parse_duty_rows", broken)
    result = score_act("32026R2393", load_sample("32026R2393"), ActLabel(**sample()), None)
    assert not result.parser_right and result.crashes == ["parser: KeyError"]
    out = report([result], "t")
    assert "acts where the code crashed (a bug; counted as wrong): 1 (parser: KeyError)" in out


def test_a_refusal_is_not_a_crash(monkeypatch):
    def refuse(raw):
        raise ValueError("odd table")

    monkeypatch.setattr(evaluate, "parse_duty_rows", refuse)
    result = score_act("32026R2393", load_sample("32026R2393"), ActLabel(**sample()), None)
    assert result.crashes == []
    assert "the code crashed (a bug; counted as wrong): 0" in report([result], "t")


def test_a_model_bug_shows_in_the_exam_report(exam_room, monkeypatch, capsys):
    def broken(*args, exam):
        raise KeyError("oops")

    monkeypatch.setattr(evaluate, "_model", broken)
    assert evaluate.exam(exam_room / "acts.txt", exam_room / "labels") == 0
    out = capsys.readouterr().out
    assert "the code crashed (a bug; counted as wrong): 1 (model: KeyError)" in out
