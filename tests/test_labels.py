"""
Label files and `tdd labels check`, checked against the sample from 2026/2393.
"""

from pathlib import Path

import pytest
import yaml

from trade_defence_desk.cli import main
from trade_defence_desk.labels import ActLabel, check_file

SAMPLE = Path(__file__).parents[1] / "docs" / "examples" / "sample_label_32026R2393.yaml"


def sample() -> dict:
    return yaml.safe_load(SAMPLE.read_text(encoding="utf-8"))


def write(tmp_path: Path, data: dict, name: str = "32026R2393.lane_b.yaml") -> Path:
    path = tmp_path / name
    path.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return path


def test_the_sample_fits():
    label = ActLabel(**sample())
    assert len(label.company_rows) == 8
    assert label.company_rows[1].names == [
        "Changde Tiandingfeng Nonwovens Co Ltd",
        "Tiandingfeng Nonwovens Co Ltd",
    ]


def test_a_good_file_has_no_problems(tmp_path):
    assert check_file(write(tmp_path, sample())) == []


def test_the_file_name_says_act_and_labeller(tmp_path):
    problems = check_file(write(tmp_path, sample(), name="2393.yaml"))
    assert problems == ["file name should be 32026R2393.lane_b.yaml"]


@pytest.mark.parametrize(
    "change, where",
    [
        ({"rate": "39.8"}, "company_rows[0]"),  # a dot instead of the act's comma
        ({"names": []}, "company_rows[0]"),  # an individual rate with no company
        ({"code": "88cb"}, "company_rows[0].code"),
        ({"category": "sampled"}, "company_rows[0].category"),
        ({"rates": "39,8"}, "company_rows[0].rates"),  # a typo in a field name
    ],
)
def test_a_bad_row_is_named(tmp_path, change, where):
    data = sample()
    data["company_rows"][0].update(change)
    problems = check_file(write(tmp_path, data))
    assert len(problems) == 1
    assert problems[0].startswith(where + ":")


def test_a_formula_rate_is_allowed():
    data = sample()
    data["company_rows"][0].update({"rate": "EUR 12/t", "formula": True})
    ActLabel(**data)


def test_the_same_code_twice_is_an_error(tmp_path):
    data = sample()
    data["company_rows"][1]["code"] = "88CB"
    assert "88CB" in check_file(write(tmp_path, data))[0]


def test_taric_must_extend_the_cn_code(tmp_path):
    data = sample()
    data["product"]["cn_codes"][0]["taric"] = "5603 14 90 70"
    assert "does not start with 5603 13 90" in check_file(write(tmp_path, data))[0]


def test_a_duty_act_needs_its_rows(tmp_path):
    data = sample()
    data["company_rows"] = []
    assert "needs product and company_rows" in check_file(write(tmp_path, data))[0]


def test_a_registration_needs_no_rows():
    data = sample()
    data.update(act_type="registration", company_rows=[], product=None)
    ActLabel(**data)


def test_broken_yaml_is_reported(tmp_path):
    path = tmp_path / "32026R2393.lane_b.yaml"
    path.write_text("celex: [32026R2393", encoding="utf-8")
    assert check_file(path)[0].startswith("not valid YAML")


def test_the_command_checks_a_folder(tmp_path, capsys):
    write(tmp_path, sample())
    bad = sample()
    bad["labelled_by"] = "lane_a"
    bad["company_rows"][0]["rate"] = "39.8"
    write(tmp_path, bad, name="32026R2393.lane_a.yaml")

    assert main(["labels", "check", str(tmp_path)]) == 1
    out = capsys.readouterr().out
    assert "1 of 2 label files are fine" in out
    assert "32026R2393.lane_a.yaml" in out


def test_the_command_passes_good_files(tmp_path, capsys):
    write(tmp_path, sample())
    assert main(["labels", "check", str(tmp_path)]) == 0
    assert "1 of 1 label files are fine" in capsys.readouterr().out


def test_a_missing_path_is_reported_not_raised(tmp_path, capsys):
    missing = tmp_path / "32026R2393.lane_b.yaml"
    assert check_file(missing) == ["no such file"]
    assert main(["labels", "check", str(missing)]) == 1
    assert "no such file" in capsys.readouterr().out
