"""
The practice pick, on made-up acts and a made-up exam. Never on the real fingerprint file.
"""

import csv
import hashlib
import hmac
from collections import Counter

import pytest

from trade_defence_desk import practice
from trade_defence_desk.practice import (
    FIXED,
    SIZE,
    TWICE,
    PickError,
    assign,
    case_key,
    fingerprint,
    load_acts,
    pick,
    run,
)

TITLE = "Regulation {n} imposing an anti-dumping duty on imports of {p} originating in {o}"

# A made-up exam: two acts from the "widget 1" case and one from "widget 2".
EXAM = ["32025R0001", "32025R0101", "32025R0002"]


@pytest.fixture(autouse=True)
def no_real_key(tmp_path, monkeypatch):
    """A real exam key on this machine must never reach these tests."""
    monkeypatch.delenv("TDD_EXAM_KEY", raising=False)
    monkeypatch.setattr(practice, "KEY_FILE", tmp_path / "no_key_file")


def fake_acts(tmp_path, exam=EXAM):
    rows = [
        ("32026R2393", "definitive", "PET Spunbond", "China"),
        ("32026R1063", "provisional", "PET Spunbond", "China"),
        ("32026R2311", "definitive_expiry_review", "certain heavyweight thermal paper", "Korea"),
        ("32025R0101", "provisional", "widget 1", "China"),  # the exam case's other act
        ("32025R0201", "correction", "widget 3", "China"),  # sent to a person, not fully read
        ("52025XC00001", "initiation", "widget 4", "China"),  # a notice
    ]
    rows += [(f"32025R{n:04d}", "definitive", f"widget {n}", "India") for n in range(1, 61)]
    acts = tmp_path / "acts"
    acts.mkdir()
    with (acts / "index.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["celex", "title"])
        w.writerows((c, TITLE.format(n=c, p=p, o=o)) for c, _, p, o in rows)
    with (acts / "triage.csv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f)
        w.writerow(["celex", "kind", "act_type", "route"])
        for c, t, _, _ in rows:
            kind = "notice" if c.startswith("5") else "regulation"
            route = (
                "person"
                if t == "correction"
                else ("list_only" if kind == "notice" else "full_extraction")
            )
            w.writerow([c, kind, t, route])
    prints = tmp_path / "fingerprints.txt"
    prints.write_text("# fake exam\n" + "\n".join(fingerprint(c) for c in exam) + "\n")
    return acts, prints


def chosen_ids(tmp_path):
    acts, _ = fake_acts(tmp_path)
    return [a.celex for a in pick(load_acts(acts), {fingerprint(c) for c in EXAM})]


def test_case_key_is_the_product():
    title = "imports of certain PET Spunbond (polyester) originating in People’s Republic of China"
    assert case_key(title) == "pet spunbond"
    assert case_key("imports of PET  spunbond originating in Korea") == "pet spunbond"
    assert case_key("Commission Decision closing a proceeding") is None


def test_pick_gives_40_with_the_fixed_acts_first(tmp_path):
    ids = chosen_ids(tmp_path)
    assert len(ids) == SIZE == len(set(ids))
    assert ids[:2] == list(FIXED)


def test_pick_leaves_out_every_act_of_an_exam_case(tmp_path):
    ids = chosen_ids(tmp_path)
    assert not {"32025R0001", "32025R0101", "32025R0002"} & set(ids)


def test_pick_takes_only_what_the_exam_draw_takes(tmp_path):
    ids = chosen_ids(tmp_path)
    assert "32025R0201" not in ids
    assert "52025XC00001" not in ids


def test_pick_is_the_same_every_time(tmp_path):
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    assert chosen_ids(tmp_path / "a") == chosen_ids(tmp_path / "b")


def test_a_fixed_act_in_an_exam_case_stops_the_pick(tmp_path):
    acts, _ = fake_acts(tmp_path)
    with pytest.raises(PickError, match="fixed practice act"):
        pick(load_acts(acts), {fingerprint("32026R1063")})  # same case as 2393


def test_fingerprints_in_another_format_stop_the_pick(tmp_path):
    acts, _ = fake_acts(tmp_path)
    with pytest.raises(PickError, match="do not match"):
        pick(load_acts(acts), {"sha256:" + fingerprint("32025R0001")})


def test_assign_shares_the_work_evenly(tmp_path):
    acts, _ = fake_acts(tmp_path)
    who = assign(pick(load_acts(acts), {fingerprint(c) for c in EXAM}))
    assert sum(len(names) == 2 for names in who.values()) == TWICE
    assert all(len(set(names)) == len(names) for names in who.values())
    jobs = Counter(name for names in who.values() for name in names)
    assert sorted(jobs.values()) == [16, 17, 17]


def test_run_saves_once_and_says_nothing_about_the_exam(tmp_path, capsys):
    acts, prints = fake_acts(tmp_path)
    out = tmp_path / "practice_set.csv"

    assert run(acts, prints, out) == 0
    printed = capsys.readouterr().out
    for celex in EXAM:
        assert celex not in printed
    assert "widget 1" not in printed
    with out.open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    assert len(rows) == SIZE

    assert run(acts, prints, out) == 1
    assert "exists already" in capsys.readouterr().out


def test_run_without_the_fingerprint_file(tmp_path, capsys):
    acts, _ = fake_acts(tmp_path)
    assert run(acts, tmp_path / "missing.txt", tmp_path / "out.csv") == 1
    assert "exam keeper" in capsys.readouterr().out


KEY = "9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"  # made up


def test_the_key_is_hex():
    expected = hmac.new(bytes.fromhex(KEY), b"32026R2393", hashlib.sha256).hexdigest()
    assert fingerprint("32026R2393", KEY) == expected
    text_way = hmac.new(KEY.encode(), b"32026R2393", hashlib.sha256).hexdigest()
    assert fingerprint("32026R2393", KEY) != text_way


def test_keyed_fingerprints(tmp_path, monkeypatch):
    monkeypatch.setattr(practice, "KEY_FILE", tmp_path / "no_key_file")
    acts, _ = fake_acts(tmp_path)
    keyed = {fingerprint(c, KEY) for c in EXAM}
    assert keyed.isdisjoint({fingerprint(c) for c in EXAM})
    ids = [a.celex for a in pick(load_acts(acts), keyed, KEY)]
    assert not set(EXAM) & set(ids)
    with pytest.raises(PickError, match="do not match"):
        pick(load_acts(acts), keyed)  # the key is missing

    prints = tmp_path / "keyed.txt"
    prints.write_text("\n".join(keyed) + "\n", encoding="utf-8")
    monkeypatch.setenv("TDD_EXAM_KEY", KEY)
    assert run(acts, prints, tmp_path / "out.csv") == 0


def test_the_key_from_its_file(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("TDD_EXAM_KEY", raising=False)
    key_file = tmp_path / "exam_key"
    monkeypatch.setattr(practice, "KEY_FILE", key_file)
    acts, _ = fake_acts(tmp_path)
    prints = tmp_path / "keyed.txt"
    prints.write_text("\n".join(fingerprint(c, KEY) for c in EXAM) + "\n", encoding="utf-8")
    key_file.write_text(KEY + "\n", encoding="utf-8")
    assert run(acts, prints, tmp_path / "out.csv") == 0
    key_file.write_text("not hex", encoding="utf-8")
    assert run(acts, prints, tmp_path / "out2.csv") == 1
    assert "not hex" in capsys.readouterr().out
