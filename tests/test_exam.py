from datetime import date

import pytest

from trade_defence_desk import exam
from trade_defence_desk.exam import Act, case_key, draw, fingerprint, is_sealed, seal

REG = "Commission Implementing Regulation (EU)"
TEST_KEY = "ab" * 32  # a test key only, never the real one


@pytest.fixture(autouse=True)
def exam_key(monkeypatch, tmp_path):
    """Every test gets the test key, and never reads a real key file."""
    monkeypatch.setenv(exam.KEY_ENV, TEST_KEY)
    monkeypatch.setattr(exam, "KEY_FILE", tmp_path / "no_key_file")


def title(product: str, country: str = "the People’s Republic of China") -> str:
    return f"{REG} 2026/1 imposing a duty on imports of {product} originating in {country}"


# ------------------------------------------------------------------ case_key


def test_case_key_reads_the_product():
    assert case_key(title("certain PET Spunbond")) == "pet spunbond"


def test_case_key_joins_bracket_variants():
    a = case_key(title("wires of silico-manganese steel (welding wire)"))
    b = case_key(title("wires of silico-manganese steel"))
    assert a == b == "wires of silico-manganese steel"


def test_case_key_handles_from_and_comma():
    t = f"{REG} 2025/1139 imposing a provisional duty on imports of hardwood plywood from China"
    assert case_key(t) == "hardwood plywood"
    t = f"{REG} 2025/1723 on imports of sweetcorn in kernels, originating in China"
    assert case_key(t) == "sweetcorn in kernels"


def test_case_key_none_without_a_product():
    assert case_key(f"{REG} 2025/329 revoking the exemption granted to Solo Oy") is None


# ------------------------------------------------------------------ draw


def make_pool() -> list[Act]:
    """60 small cases, plus the cases that stay in practice.

    Even cases: one provisional act. Odd cases: a provisional act and its correction.
    """
    acts = []
    for i in range(60):
        product = title(f"product {i:02d}")
        acts.append(Act(f"3P{i:02d}", "regulation", "provisional", "full_extraction", product))
        if i % 2:
            acts.append(Act(f"3C{i:02d}", "regulation", "correction", "full_extraction", product))
    acts += [
        Act("32026R2393", "regulation", "definitive", "full_extraction", title("PET Spunbond")),
        Act("32026R1063", "regulation", "provisional", "full_extraction", title("PET spunbond")),
        Act("3SG01", "regulation", "safeguard", "person", title("steel products")),
        Act("5N001", "notice", "initiation", "list_only", title("product 00")),
        Act("3NOPROD", "decision", "exemption", "full_extraction", "revoking an exemption"),
    ]
    acts += [
        Act(f"3BIG{i}", "regulation", "definitive", "full_extraction", title("biodiesel"))
        for i in range(exam.MAX_CASE_SIZE + 1)
    ]
    acts.append(Act("3ONE", "regulation", "definitive", "full_extraction", title("vanillin")))
    return acts


def test_draw_is_fixed_by_the_seed():
    assert draw(make_pool()).exam == draw(make_pool()).exam


def test_draw_has_the_exam_size_and_enough_table_types():
    result = draw(make_pool())
    assert len(result.exam) == exam.EXAM_SIZE
    assert sum(a.act_type in exam.TABLE_TYPES for a in result.exam) >= exam.MIN_TABLE_TYPE


def test_draw_takes_whole_cases():
    pool = make_pool()
    result = draw(pool)
    exam_cases = {result.case_of[a.celex] for a in result.exam}
    for act in exam.eligible(pool):
        if result.case_of.get(act.celex) in exam_cases:
            assert act in result.exam


def test_draw_keeps_practice_cases_out():
    celexes = {a.celex for a in draw(make_pool()).exam}
    assert not celexes & {"32026R2393", "32026R1063", "3SG01", "5N001", "3NOPROD"}
    assert not any(c.startswith("3BIG") for c in celexes)


def test_draw_fails_loudly_when_the_pool_is_too_small():
    with pytest.raises(ValueError, match="draw failed"):
        draw(make_pool()[:10])


# ------------------------------------------------------------------ seal


def write_store(store, acts: list[Act]) -> None:
    store.mkdir()
    index = ["celex,kind,title"] + [f'{a.celex},{a.kind},"{a.title}"' for a in acts]
    triage = ["celex,kind,act_type,route"] + [
        f"{a.celex},{a.kind},{a.act_type},{a.route}" for a in acts
    ]
    (store / "index.csv").write_text("\n".join(index) + "\n", encoding="utf-8")
    (store / "triage.csv").write_text("\n".join(triage) + "\n", encoding="utf-8")


def test_seal_writes_list_outside_and_only_fingerprints_inside(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.chdir(repo)
    write_store(repo / "store", make_pool())
    prints = repo / "fingerprints.txt"
    out = tmp_path / "outside"

    result = seal(repo / "store", out, prints, date(2026, 11, 30))

    text = prints.read_text(encoding="utf-8")
    for act in result.exam:
        assert act.celex not in text
        assert is_sealed(act.celex, prints)
    assert not is_sealed("32026R2393", prints)
    assert len((out / "sealed_exam.csv").read_text(encoding="utf-8").splitlines()) == 26


def test_seal_refuses_a_second_draw(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir()
    monkeypatch.chdir(repo)
    write_store(repo / "store", make_pool())
    args = (repo / "store", tmp_path / "outside", repo / "fp.txt", date(2026, 11, 30))
    seal(*args)
    with pytest.raises(FileExistsError):
        seal(*args)


def test_seal_refuses_a_folder_inside_the_repo(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    write_store(tmp_path / "store", make_pool())
    with pytest.raises(ValueError, match="outside the repository"):
        seal(tmp_path / "store", tmp_path / "exam", tmp_path / "fp.txt", date(2026, 11, 30))


def test_fingerprint_is_keyed_and_cannot_be_guessed_by_plain_hashing():
    assert fingerprint("32026R2393") == fingerprint("32026R2393")
    assert len(fingerprint("32026R2393")) == 64
    assert fingerprint("32026R2393") != exam._plain_sha256("32026R2393")
    assert fingerprint("32026R2393") != fingerprint("32026R2393", bytes.fromhex("cd" * 32))


def test_fingerprint_without_a_key_refuses(monkeypatch):
    monkeypatch.delenv(exam.KEY_ENV)
    with pytest.raises(exam.MissingKeyError, match="no exam key"):
        fingerprint("32026R2393")


def test_key_can_come_from_the_key_file(monkeypatch, tmp_path):
    monkeypatch.delenv(exam.KEY_ENV)
    key_file = tmp_path / "exam_key"
    key_file.write_text(TEST_KEY + "\n", encoding="utf-8")
    monkeypatch.setattr(exam, "KEY_FILE", key_file)
    assert fingerprint("32026R2393") == fingerprint("32026R2393", bytes.fromhex(TEST_KEY))


def test_a_short_key_is_refused(monkeypatch):
    monkeypatch.setenv(exam.KEY_ENV, "abcd")
    with pytest.raises(exam.MissingKeyError, match="64 hex"):
        fingerprint("32026R2393")


def test_is_sealed_without_an_exam_needs_no_key(monkeypatch, tmp_path):
    monkeypatch.delenv(exam.KEY_ENV)
    assert not is_sealed("32026R2393", tmp_path / "no_fingerprints.txt")


def write_plain_exam(tmp_path, celexes):
    """An exam list outside, and a fingerprint file in the old plain SHA-256 form."""
    exam_list = tmp_path / "sealed_exam.csv"
    exam_list.write_text("celex,case\n" + "".join(f"{c},x\n" for c in celexes), encoding="utf-8")
    prints = tmp_path / "fp.txt"
    header = ["# Sealed exam (X-09): SHA-256 of the CELEX number of each exam act.", "# Seed 1"]
    lines = sorted(exam._plain_sha256(c) for c in celexes)
    prints.write_text("\n".join(header + lines) + "\n", encoding="utf-8")
    return exam_list, prints


def test_rekey_keeps_the_same_acts_and_drops_the_plain_hashes(tmp_path):
    celexes = ["32025R0001", "32025R0002", "32025R0003"]
    exam_list, prints = write_plain_exam(tmp_path, celexes)

    assert exam.rekey(exam_list, prints, date(2026, 12, 2)) == 3

    text = prints.read_text(encoding="utf-8")
    assert "HMAC-SHA256" in text and "# Seed 1" in text and "Rekeyed 2026-12-02" in text
    for c in celexes:
        assert is_sealed(c, prints)
        assert exam._plain_sha256(c) not in text
    assert not is_sealed("32026R2393", prints)


def test_rekey_refuses_a_list_that_does_not_match(tmp_path):
    exam_list, prints = write_plain_exam(tmp_path, ["32025R0001", "32025R0002"])
    exam_list.write_text("celex,case\n32025R0001,x\n32025R0009,x\n", encoding="utf-8")
    before = prints.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="does not match"):
        exam.rekey(exam_list, prints, date(2026, 12, 2))
    assert prints.read_text(encoding="utf-8") == before


def test_rekey_twice_refuses(tmp_path):
    exam_list, prints = write_plain_exam(tmp_path, ["32025R0001"])
    exam.rekey(exam_list, prints, date(2026, 12, 2))
    with pytest.raises(FileExistsError, match="keyed already"):
        exam.rekey(exam_list, prints, date(2026, 12, 2))
