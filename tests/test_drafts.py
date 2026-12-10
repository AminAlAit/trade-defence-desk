"""
Parser drafts on the sample acts, checked against the hand-written sample label of 2026/2393.
"""

from pathlib import Path

import pytest
import yaml

from trade_defence_desk import drafts
from trade_defence_desk.cli import main
from trade_defence_desk.drafts import draft, write_draft
from trade_defence_desk.labels import check_file

SAMPLE = Path(__file__).parents[1] / "docs" / "examples" / "sample_label_32026R2393.yaml"


@pytest.fixture
def here(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    return tmp_path


def test_the_2393_draft_matches_the_hand_written_label():
    label, problem = draft("32026R2393", "lane_a")
    sample = yaml.safe_load(SAMPLE.read_text(encoding="utf-8"))
    assert problem is None
    for field in ("act_type", "kind", "date_document", "applicable_from_rule", "duty_base"):
        assert label[field] == sample[field], field
    assert label["product"] == sample["product"]
    assert [o.replace("’", "'") for o in label["origins"]] == sample["origins"]
    rows = [{k: v for k, v in row.items() if k != "formula"} for row in label["company_rows"]]
    assert rows == sample["company_rows"]


def test_2311_draft_has_one_rate_for_the_country():
    label, _ = draft("32026R2311", "lane_a")
    assert label["act_type"] == "definitive_expiry_review"
    assert label["origins"] == ["Republic of Korea"]
    [row] = label["company_rows"]
    assert (row["code"], row["category"], row["rate"]) == (None, "country_wide", "15,8")


@pytest.mark.parametrize("celex", ["32026R2393", "32026R2311", "32026R1063", "32025R2409"])
def test_every_sample_draft_passes_the_check(here, celex):
    path = write_draft(celex, "lane_c")
    assert path == Path(f"data/evaluation/practice/labels/{celex}.lane_c.yaml")
    assert check_file(path) == []
    assert path.read_text(encoding="utf-8").startswith("# Parser draft for")


def test_a_draft_never_overwrites(here):
    path = write_draft("32026R2311", "lane_a")
    path.write_text("my own work", encoding="utf-8")
    assert write_draft("32026R2311", "lane_a") is None
    assert path.read_text(encoding="utf-8") == "my own work"


def test_a_table_the_parser_cannot_read_is_left_to_the_labeller(here, monkeypatch):
    def refuse(raw):
        raise ValueError("odd table")

    monkeypatch.setattr(drafts, "parse_duty_rows", refuse)
    path = write_draft("32026R2393", "lane_a")
    text = path.read_text(encoding="utf-8")
    assert "could not read the duty table (odd table)" in text
    assert "needs product and company_rows" in check_file(path)[0]


def test_the_command_drafts_the_practice_set(here, capsys):
    practice = here / "data" / "evaluation" / "practice"
    practice.mkdir(parents=True)
    (practice / "practice_set.csv").write_text(
        "celex,act_type,labelled_by\n32026R2311,definitive_expiry_review,lane_a lane_b\n",
        encoding="utf-8",
    )
    assert main(["labels", "draft"]) == 0
    assert sorted(p.name for p in (practice / "labels").iterdir()) == [
        "32026R2311.lane_a.yaml",
        "32026R2311.lane_b.yaml",
    ]
    assert main(["labels", "draft"]) == 0
    assert "it exists" in capsys.readouterr().out


def test_the_command_refuses_acts_off_the_list(here, capsys):
    assert main(["labels", "draft", "32099R9999", "--labeller", "lane_a"]) == 1
    assert "32099R9999: not on the practice list" in capsys.readouterr().out


def test_the_command_without_a_practice_set(here, capsys):
    assert main(["labels", "draft"]) == 1
    assert "no practice set" in capsys.readouterr().out


@pytest.mark.parametrize(
    "origin, origins",
    [
        ("Bosnia and Herzegovina", ["Bosnia and Herzegovina"]),
        (
            "Trinidad and Tobago and the Republic of Korea",
            ["Trinidad and Tobago", "Republic of Korea"],
        ),
        ("China, Vietnam and Egypt following an expiry review", ["China", "Vietnam", "Egypt"]),
        ("India, Indonesia, and Thailand", ["India", "Indonesia", "Thailand"]),
        ("China, as extended to imports consigned from Malaysia", ["China"]),
    ],
)
def test_origins_from_the_title(origin, origins):
    title = "Regulation imposing a duty on imports of steel wire originating in " + origin
    assert drafts._origins(title) == origins
