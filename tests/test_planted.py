"""
The planted-error test on the recorded 2026/2393 answer, with plants like example 03's.
"""

import shutil
from pathlib import Path

import pytest
import yaml

from trade_defence_desk import planted
from trade_defence_desk.cli import main
from trade_defence_desk.extract import act_text, cache_key
from trade_defence_desk.normalise import load_sample, normalise
from trade_defence_desk.planted import Plant, PlantError, apply, caught_by, fields, steps

RECORDED = Path(__file__).parent / "fixtures" / "model_answers" / "32026R2393.json"


@pytest.fixture
def cache(tmp_path):
    """The recorded answer for 2026/2393, where the cache looks for it."""
    folder = tmp_path / "cache"
    folder.mkdir()
    text = act_text(normalise(load_sample("32026R2393"), "32026R2393"))
    shutil.copy(RECORDED, folder / f"32026R2393.{cache_key(text)}.json")
    return folder


def plant(**changes) -> Plant:
    base = {
        "id": "B01",
        "by": "lane_b",
        "celex": "32026R2393",
        "field": "duty_rows[0].rate_text",
        "was": "39,8",
        "now": "38,9",
        "expect_caught": True,
    }
    return Plant(**(base | changes))


def write(folder: Path, *plants: Plant) -> Path:
    for p in plants:
        lane = folder / p.by
        lane.mkdir(parents=True, exist_ok=True)
        data = p.model_dump(exclude_defaults=True)
        (lane / f"{p.id}.yaml").write_text(
            yaml.safe_dump(data, allow_unicode=True), encoding="utf-8"
        )
    return folder


def test_field_paths():
    assert steps("duty_rows[1].names[0]") == ["duty_rows", 1, "names", 0]
    assert steps("conditions.invoice_declaration.value") == [
        "conditions",
        "invoice_declaration",
        "value",
    ]
    with pytest.raises(PlantError):
        steps("duty rows[1]")
    assert ("duty_rows[0].rate_text", "39,8") in fields({"duty_rows": [{"rate_text": "39,8"}]})


def test_a_changed_rate_is_caught(cache):
    new = caught_by(plant(), cache)
    assert any("parser 39,8" in flag for flag in new)


def test_a_shortened_quote_is_missed(cache):
    shortened = plant(
        field="stage.quote",
        was="imposing a definitive anti-dumping duty",
        now="a definitive anti-dumping duty",
        expect_caught=False,
    )
    assert caught_by(shortened, cache) == set()


def test_a_removed_row_is_caught(cache):
    removed = plant(field="duty_rows[7]", was=None, now=None, remove=True)
    assert any("8999" in flag for flag in caught_by(removed, cache))


def test_a_value_that_breaks_the_shape_is_caught(cache):
    broken = plant(field="duty_rows[0].category", was="individual", now="sampled")
    assert any("no longer fits its shape" in flag for flag in caught_by(broken, cache))


def test_was_must_match_the_answer(cache):
    import json

    answer = json.loads(RECORDED.read_text(encoding="utf-8"))
    with pytest.raises(PlantError, match="is '39,8' in the answer, not '40,0'"):
        apply(answer, plant(was="40,0"))
    assert answer["reading"]["duty_rows"][0]["rate_text"] == "39,8"  # the original is untouched


def test_the_count(tmp_path, cache, capsys):
    folder = write(
        tmp_path / "planted",
        plant(),
        plant(
            id="C01",
            by="lane_c",
            field="stage.quote",
            was="imposing a definitive anti-dumping duty",
            now="a definitive anti-dumping duty",
        ),
    )
    assert planted.run(folder, cache=cache) == 0
    out = capsys.readouterr().out
    assert "B01 (lane_b, 32026R2393, duty_rows[0].rate_text): caught, as expected" in out
    assert "C01 (lane_c, 32026R2393, stage.quote): missed, NOT as expected" in out
    assert "Caught 1 of 2 planted errors." in out


def test_check_only_says_nothing_about_the_verifier(tmp_path, cache, capsys):
    folder = write(tmp_path / "planted", plant())
    assert planted.run(folder, check_only=True, cache=cache) == 0
    out = capsys.readouterr().out
    assert out.strip() == "1 plant files are fine."


def test_problems_stop_the_run(tmp_path, cache, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    folder = write(
        tmp_path / "planted",
        plant(was="40,0"),
        plant(id="C01", by="lane_c", celex="32099R9999"),
    )
    (folder / "lane_c" / "C02.yaml").write_text("id: C02\nby: lane_d\n", encoding="utf-8")
    assert planted.run(folder, cache=cache) == 1
    out = capsys.readouterr().out
    assert "is '39,8' in the answer, not '40,0'" in out
    assert "C01: not on the practice list" in out
    assert "C02.yaml" in out


def test_show_lists_the_fields(cache, capsys):
    assert planted.show("32026R2393", cache) == 0
    assert "duty_rows[0].rate_text = '39,8'" in capsys.readouterr().out


def test_the_command_without_plants(tmp_path, capsys):
    assert main(["eval", "planted", str(tmp_path / "none"), "--check"]) == 1
    assert "no plant files" in capsys.readouterr().out
