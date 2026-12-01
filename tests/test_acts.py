"""
The guard in front of every act lane A reads. Fake acts and a fake practice list only.
"""

import gzip
import inspect

import pytest

from trade_defence_desk import acts
from trade_defence_desk.acts import NotOnPracticeList, open_act, practice_list


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A folder like the repo: two fake acts, one of them on a fake practice list."""
    monkeypatch.chdir(tmp_path)
    folder = tmp_path / "data" / "acts"
    folder.mkdir(parents=True)
    for celex in ("32025R0005", "32025R0006"):
        (folder / f"{celex}.xhtml.gz").write_bytes(gzip.compress(f"<html>{celex}</html>".encode()))
    practice = tmp_path / "data" / "evaluation" / "practice"
    practice.mkdir(parents=True)
    (practice / "practice_set.csv").write_text(
        "celex,act_type,labelled_by\n32025R0005,definitive,lane_a\n", encoding="utf-8"
    )
    return tmp_path


def test_the_sample_acts_open_without_a_list(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    assert practice_list() >= {"32026R2393", "32026R2311", "32026R1063"}
    assert open_act("32026R2393").startswith(b"<")


def test_an_act_on_the_list_opens(repo):
    assert open_act("32025R0005") == b"<html>32025R0005</html>"


def test_every_other_act_gets_the_same_answer(repo):
    answers = []
    for celex in ("32025R0006", "32099R9999"):  # one file exists, one does not
        with pytest.raises(NotOnPracticeList) as refused:
            open_act(celex)
        answers.append(str(refused.value))
    assert answers == ["not on the practice list"] * 2


def test_the_exam_run_brings_its_own_list(repo):
    assert open_act("32025R0006", allowed={"32025R0006"}) == b"<html>32025R0006</html>"
    with pytest.raises(NotOnPracticeList):
        open_act("32025R0005", allowed={"32025R0006"})


def test_the_guard_never_reads_the_fingerprints():
    source = inspect.getsource(acts)
    assert "FINGERPRINTS" not in source
    assert "fingerprint(" not in source
