"""
X-18: the labelling viewer shows the act text and a blank answer file, nothing else, and
never writes a sealed exam act inside the repository.
"""

import hashlib
import hmac

import pytest

from trade_defence_desk import label_viewer as lv

KEY = bytes.fromhex("11" * 32)  # a test key, not the exam key
EXAM = {hmac.new(KEY, b"32026R2393", hashlib.sha256).hexdigest()}


@pytest.fixture(autouse=True)
def no_real_key(monkeypatch, tmp_path):
    """Tests never read the exam key of the laptop they run on."""
    monkeypatch.delenv("TDD_EXAM_KEY", raising=False)
    monkeypatch.setattr(lv, "KEY_FILE", tmp_path / "no_exam_key")


def test_page_has_the_act_text_and_the_blank_label(tmp_path):
    page = lv.build("32026R2393", tmp_path, fingerprints=set()).read_text(encoding="utf-8")
    assert "non-woven needle-punched sheets" in page
    assert '"celex: 32026R2393' in page or "celex: 32026R2393" in page
    assert "CELEX_HERE" not in page


def test_no_model_or_parser_output_in_view(tmp_path):
    page = lv.build("32026R2393", tmp_path, fingerprints=set()).read_text(encoding="utf-8")
    # The rates appear once in the act's own table text, but no parsed row, no verdict.
    for word in ("rate_pct", "verdict", "quote_found", "llm"):
        assert word not in page


def test_page_loads_nothing_from_the_network(tmp_path):
    page = lv.build("32026R2311", tmp_path, fingerprints=set()).read_text(encoding="utf-8")
    assert "default-src 'none'" in page
    assert "http://" not in page.split("<main>")[0]
    assert "<script src" not in page and "<link" not in page


def test_text_cannot_break_out_of_the_page():
    page = lv.render(
        "X", [("art_1.1", "</script><script>alert(1)</script>")], "a: '</script>'", False
    )
    assert "<script>alert(1)" not in page
    assert page.count("</script>") == 1


def test_exam_act_is_refused_inside_the_repository():
    with pytest.raises(lv.ViewerError, match="sealed exam"):
        lv.build("32026R2393", lv.ROOT / "labelling", fingerprints=EXAM, key=KEY)


def test_exam_act_is_written_outside_with_a_banner(tmp_path):
    page = lv.build("32026R2393", tmp_path, fingerprints=EXAM, key=KEY).read_text(encoding="utf-8")
    assert "Sealed exam act" in page


def test_fingerprint_file_skips_comments(tmp_path):
    f = tmp_path / "fp.txt"
    f.write_text("# header\nabc\n\n def \n", encoding="utf-8")
    assert lv.exam_fingerprints(f) == {"abc", "def"}


def test_unknown_act_is_a_clear_error(tmp_path):
    with pytest.raises(lv.ViewerError, match="no stored act"):
        lv.build("32099R0001", tmp_path, fingerprints=set(), key=KEY)


def test_bad_celex_is_refused():
    with pytest.raises(lv.ViewerError, match="CELEX"):
        lv.find_act("../../etc/passwd")


def test_cli_returns_1_on_any_error(tmp_path, capsys, monkeypatch):
    monkeypatch.setenv("TDD_EXAM_KEY", "11" * 32)
    assert lv.main(["32026R2393", "32099R0001", "--out", str(tmp_path)]) == 1
    assert (tmp_path / "32026R2393.html").exists()
    assert "no stored act" in capsys.readouterr().err


def test_template_is_valid_yaml():
    yaml = pytest.importorskip("yaml")
    data = yaml.safe_load(lv.blank_label("32026R2393"))
    assert data["celex"] == "32026R2393"
    assert set(data) >= {"product", "company_rows", "conditions", "minutes_spent"}


def test_every_paragraph_and_table_row_is_shown():
    raw = lv.gzip.decompress(lv.find_act("32026R2393").read_bytes())
    texts = [t for _, t in lv.plain_sections(raw)]
    assert any("88CB" in t and "39,8" in t for t in texts)  # a duty-table row, as text
    assert any(t.startswith("(1)") or "Whereas" in t for t in texts)  # the recitals too
    assert any("invoice" in t.lower() for t in texts)


def test_all_stored_acts_render(tmp_path):
    folder = lv.ROOT / "data" / "acts"
    if not folder.exists():
        pytest.skip("no data/acts on this branch")
    for path in sorted(folder.glob("*.xhtml.gz"))[:40]:
        raw = lv.gzip.decompress(path.read_bytes())
        assert lv.plain_sections(raw), path.name


def test_plain_sha256_no_longer_counts():
    plain = {hashlib.sha256(b"32026R2393").hexdigest()}
    assert not lv.is_exam_act("32026R2393", plain, KEY)


def test_key_is_hex_bytes_like_lane_b(monkeypatch):
    monkeypatch.setenv("TDD_EXAM_KEY", "11" * 32)
    assert lv.exam_key() == KEY
    assert lv.is_exam_act("32026R2393", EXAM, lv.exam_key())


def test_without_a_key_nothing_is_marked_exam(monkeypatch, tmp_path):
    monkeypatch.delenv("TDD_EXAM_KEY", raising=False)
    monkeypatch.setattr(lv, "KEY_FILE", tmp_path / "none")
    assert lv.exam_key() is None
    assert not lv.is_exam_act("32026R2393", EXAM, None)


def test_without_the_key_only_practice_acts_open(monkeypatch, tmp_path):
    monkeypatch.setattr(lv, "practice_acts", lambda: {"32026R2393"})
    assert lv.build("32026R2393", tmp_path, fingerprints=set(), key=None).exists()
    with pytest.raises(lv.ViewerError, match="not on the practice list"):
        lv.build("32026R2311", tmp_path, fingerprints=set(), key=None)


def test_with_the_key_any_stored_act_opens(monkeypatch, tmp_path):
    monkeypatch.setattr(lv, "practice_acts", lambda: set())
    assert lv.build("32026R2311", tmp_path, fingerprints=set(), key=KEY).exists()


def test_sample_acts_are_the_fallback_practice_list():
    assert {"32026R2393", "32026R2311"} <= lv.practice_acts()


def test_download_name_follows_the_label_check(tmp_path):
    page = lv.build("32026R2393", tmp_path, fingerprints=set(), key=None, by="lane_a")
    text = page.read_text(encoding="utf-8")
    assert '"32026R2393.lane_a.yaml"' in text
    assert "labelled_by: lane_a" in text


def test_optional_fields_are_null_not_empty_text():
    yaml = pytest.importorskip("yaml")
    data = yaml.safe_load(lv.blank_label("32026R2393"))
    assert data["date_publication"] is None and data["duty_base"] is None
    assert all(v is None for v in data["conditions"].values())
    assert data["labelled_by"] == "lane_c"


def test_key_file_with_an_invisible_mark_still_works(monkeypatch, tmp_path):
    key_file = tmp_path / "exam_key"
    key_file.write_text("\ufeff" + "11" * 32 + "\r\n", encoding="utf-8")
    monkeypatch.setattr(lv, "KEY_FILE", key_file)
    assert lv.exam_key() == KEY


def test_a_broken_key_says_what_is_wrong(monkeypatch):
    monkeypatch.setenv("TDD_EXAM_KEY", "not a key")
    with pytest.raises(lv.ViewerError, match="64 hex characters"):
        lv.exam_key()
