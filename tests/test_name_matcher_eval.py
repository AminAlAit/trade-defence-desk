"""Tests for the name matcher evaluation (B-11).

Every pair and label here is made up for the test. The real labels of lanes A and C are
never read by the tests.
"""

import csv
import math
from pathlib import Path

import pytest

from trade_defence_desk.name_matcher import Cutoffs, Matcher
from trade_defence_desk.name_matcher_eval import (
    combine,
    evaluate,
    interval95,
    main,
    read_labels,
    report,
)

# Made-up pairs. With the baseline and cut-offs safe 0.9, low 0.5 their tiers are fixed:
PAIRS = {
    "P1": ("Alpha Textiles Co Ltd", "ALPHA TEXTILES CO., LTD."),  # identical after cleaning
    "P2": ("Alpha Textiles Co Ltd", "Alpha Textile Co Ltd"),  # very_likely
    "P3": ("Hubei Bravo Fibre Co Ltd", "Hubei Brava Fibres Co Ltd"),  # very_likely, wrong
    "P4": ("Charlie Steel Co Ltd", "Charlie Steel Trading Co Ltd"),  # uncertain
    "P5": ("Delta Glass Co Ltd", "Zhejiang Omega Ceramics Co Ltd"),  # no_match, truly same
    "P6": ("Echo Paper Co Ltd", "Foxtrot Mining Co Ltd"),  # no_match, truly different
}
BASELINE = Matcher("baseline-test", Cutoffs(safe=0.9, low=0.5))


def labels(**overrides: str) -> dict[str, str]:
    base = {
        "P1": "same",
        "P2": "same",
        "P3": "different",
        "P4": "same",
        "P5": "same",
        "P6": "different",
    }
    return base | overrides


def write_csv(path: Path, header: list[str], rows: list[list[str]]) -> Path:
    with path.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(header)
        w.writerows(rows)
    return path


# ------------------------------------------------------------------ the interval


def test_interval_at_100_percent_is_the_exact_one():
    # docs/10_EVALUATION.md: 25 of 25 gives an interval that starts at about 86 %.
    low, high = interval95(25, 25)
    assert low == pytest.approx(0.8628, abs=1e-4)
    assert high == 1.0


def test_interval_at_0_percent():
    low, high = interval95(0, 25)
    assert low == 0.0
    assert high == pytest.approx(1 - 0.8628, abs=1e-4)


def test_interval_wilson_in_the_middle():
    low, high = interval95(9, 10)
    assert low == pytest.approx(0.5958, abs=1e-4)
    assert high == pytest.approx(0.9821, abs=1e-4)


def test_interval_with_no_pairs_is_not_a_number():
    assert all(math.isnan(x) for x in interval95(0, 0))


# ------------------------------------------------------------------ the truth


def test_only_agreed_pairs_are_scored():
    truth = combine(labels(), labels(P2="different", P4="unsure", P6="unsure") | {})
    assert set(truth.agreed) == {"P1", "P3", "P5"}
    assert truth.disagree == ["P2", "P4", "P6"]


def test_pairs_both_marked_unsure_are_counted_not_scored():
    truth = combine(labels(P4="unsure"), labels(P4="unsure"))
    assert "P4" not in truth.agreed
    assert truth.unsure == ["P4"]
    assert truth.agreement == 1.0


def test_agreement_counts_every_pair():
    truth = combine(labels(), labels(P1="different"))
    assert truth.agreement == pytest.approx(5 / 6)


def test_read_labels_refuses_a_blank_label(tmp_path):
    path = write_csv(
        tmp_path / "l.csv", ["pair_id", "label", "note"], [["P1", "same", ""], ["P2", "", ""]]
    )
    with pytest.raises(ValueError, match="no valid label"):
        read_labels(path, {"P1", "P2"})


def test_read_labels_refuses_a_missing_pair(tmp_path):
    path = write_csv(tmp_path / "l.csv", ["pair_id", "label", "note"], [["P1", "Same ", ""]])
    with pytest.raises(ValueError, match="no row"):
        read_labels(path, {"P1", "P2"})


# ------------------------------------------------------------------ scoring


def test_tiers_of_the_made_up_pairs():
    r = evaluate(BASELINE, PAIRS, combine(labels(), labels()))
    assert r.tiers == {
        "P1": "identical",
        "P2": "very_likely",
        "P3": "very_likely",
        "P4": "uncertain",
        "P5": "no_match",
        "P6": "no_match",
    }


def test_the_numbers():
    r = evaluate(BASELINE, PAIRS, combine(labels(), labels()))
    assert (r.n, r.n_same) == (6, 4)
    assert (r.alone, r.right_alone) == (3, 2)  # P1, P2 right; P3 accepted but different
    assert r.right_when_alone == pytest.approx(2 / 3)
    assert r.to_person == 1
    assert r.same_found_alone == 2
    assert r.same_found_with_person == 3
    assert r.lost == ["P5"]  # the error that hurts most
    assert r.wrong_accepts == ["P3"]


def test_worst_case_counts_left_out_pairs_accepted_alone_as_wrong():
    # P2 (accepted alone) is a disagreement; P4 (sent to a person) is unsure for both.
    truth = combine(labels(P4="unsure"), labels(P2="different", P4="unsure"))
    r = evaluate(BASELINE, PAIRS, truth)
    assert (r.right_alone, r.alone) == (1, 2)  # main number: P1 right, P3 wrong
    assert r.left_out_alone == ["P2"]  # P4 went to a person, so it does not count
    assert r.worst_alone == 3  # worst case: 1 of 3
    assert r.worst_interval == interval95(1, 3)


def test_worst_case_equals_main_number_when_nothing_is_left_out():
    r = evaluate(BASELINE, PAIRS, combine(labels(), labels()))
    assert r.left_out_alone == []
    assert r.worst_alone == r.alone


def test_report_shows_the_counts_and_the_errors():
    truth = combine(labels(), labels())
    text = report([evaluate(BASELINE, PAIRS, truth)], truth, {"P5": "spelling_made"}, PAIRS)
    assert "2 of 3" in text
    assert "true matches lost to no match** | 1 of 4" in text
    assert "spelling_made 1" in text
    assert "\u2013" not in text and "\u2014" not in text  # no en- or em-dashes


# ------------------------------------------------------------------ the command


def test_main_runs_once_and_refuses_a_second_run(tmp_path):
    pairs = write_csv(
        tmp_path / "pairs.csv", ["pair_id", "name_a", "name_b"], [[k, *v] for k, v in PAIRS.items()]
    )
    rows = [[k, v, ""] for k, v in labels().items()]
    la = write_csv(tmp_path / "a.csv", ["pair_id", "label", "note"], rows)
    lc = write_csv(tmp_path / "c.csv", ["pair_id", "label", "note"], rows)
    models = tmp_path / "models"
    BASELINE.save(models / "baseline")
    BASELINE.save(models)
    out = tmp_path / "report.md"
    argv = ["--pairs", str(pairs), "--labels-a", str(la), "--labels-c", str(lc)]
    argv += [
        "--build",
        str(tmp_path / "none.csv"),
        "--models",
        str(models),
        "--out",
        str(out),
        "--no-mlflow",
    ]

    assert main(argv) == 0
    first = out.read_text(encoding="utf-8")
    assert main(argv) == 1
    assert out.read_text(encoding="utf-8") == first


def test_main_stops_when_a_label_file_is_missing(tmp_path, capsys):
    out = tmp_path / "report.md"
    assert main(["--labels-a", str(tmp_path / "none.csv"), "--out", str(out), "--no-mlflow"]) == 1
    assert "missing" in capsys.readouterr().out
    assert not out.exists()
