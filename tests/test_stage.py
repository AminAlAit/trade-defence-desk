"""
The stage page's logic: the allow-list, the act as fetched, the checks before the model, and
the verdict after it. The acts are copies fetched on 14 Dec; no test here asks the AI Router.
"""

import gzip
from decimal import Decimal
from pathlib import Path

import pytest

from trade_defence_desk import combine, demo, demo_parts, ingest, stage
from trade_defence_desk.parse_tables import parse_duty_rows

ACTS = Path(__file__).parent / "fixtures" / "stage"
TWO_RATES = "one TARIC additional code with two rates, a person reads this act"


def fetched(celex: str) -> stage.Fetched:
    return stage.prepare(celex, gzip.decompress((ACTS / f"{celex}.xhtml.gz").read_bytes()))


def answer_like_python(f: stage.Fetched, rate: str | None = None) -> dict:
    """
    A model answer that reads the table as Python does, or with the first rate changed.
    """
    rows = [
        {
            "taric_additional_code": row.taric_additional_code,
            "category": row.category,
            "rate_text": row.rate_text,
            "names": row.names,
            "section_id": row.section_id,
        }
        for row in f.rows
    ]
    if rate is not None:
        rows[0]["rate_text"] = rate
    return {
        "celex": f.celex,
        "provider": "ai-router",
        "model": "glm-5.3",
        "prompt_version": "test",
        "tokens_in": 0,
        "tokens_out": 0,
        "latency_ms": 0,
        "reading": {"duty_rows": rows},
    }


def test_only_the_five_acts_pass_the_guard():
    assert stage.ALLOWED == {"32026R2656", "32026R2311", "32026R2393", "32026R2647", "32026R2650"}
    assert stage.guard("32026R2656").origin == "CN"
    assert stage.guard("32026R2311").origin == "KR"
    for celex in ("32025R0261", "32026R2394", "", "../data"):
        with pytest.raises(ValueError):
            stage.guard(celex)


def test_fetch_refuses_before_the_network(monkeypatch):
    def no_network(*args, **kwargs):
        raise AssertionError("no request for an act outside the list")

    monkeypatch.setattr(stage.httpx, "get", no_network)
    with pytest.raises(ValueError):
        stage.fetch("32025R0261")


def test_fetch_asks_like_ingest_with_a_short_timeout(monkeypatch):
    seen = {}

    class Response:
        content = b"<html/>"

        def raise_for_status(self):
            pass

    def get(url, headers, follow_redirects, timeout):
        seen.update(url=url, headers=headers, timeout=timeout)
        return Response()

    monkeypatch.setattr(stage.httpx, "get", get)
    assert stage.fetch("32026R2650") == b"<html/>"
    assert seen["url"] == ingest.act_url("32026R2650")
    assert seen["headers"]["Accept"] == "application/xhtml+xml"
    assert seen["headers"]["Accept-Language"] == "eng"
    assert seen["timeout"] == 15


def test_the_catalogue():
    assert [c.name for c in stage.COUNTRIES if c.active] == ["Germany"]
    assert [c.name for c in stage.companies("DE")] == ["Lidl", "BASF", "Jack Wolfskin", "BMW"]
    assert stage.companies("FR") == []
    assert stage.company("lidl").acts == ("32026R2656", "32026R2311")
    assert set(stage.all_acts()) == stage.ALLOWED
    assert all(stage.ACTS[c].company == k.key for k in stage.companies("DE") for c in k.acts)
    with pytest.raises(ValueError):
        stage.company("aldi")


def test_the_act_as_fetched():
    f = fetched("32026R2656")
    assert f.heading == "Commission Implementing Regulation (EU) 2026/2656"
    assert f.date == "3 December 2026"
    assert f.refusal is None and not f.registration
    assert [(r["code"], r["rate"]) for r in stage.python_table(f)] == [
        ("88FO", "28,8 %"),
        ("8999", "70,5 %"),
    ]
    korea = fetched("32026R2311")
    assert korea.date == "19 October 2026"
    assert stage.python_table(korea)[0]["company"] == "All imports from the country"


def test_a_registration_has_no_rows_and_no_refusal():
    f = fetched("32026R2647")
    assert f.rows == [] and f.refusal is None and f.registration


def test_a_parser_refusal_keeps_its_reason(monkeypatch):
    def refuse(raw):
        raise ValueError(TWO_RATES)

    monkeypatch.setattr(stage, "parse_duty_rows", refuse)
    f = fetched("32026R2656")
    assert f.rows == [] and f.refusal == TWO_RATES


def test_a_parser_crash_is_a_refusal_too(monkeypatch):
    def crash(raw):
        raise KeyError("rate")

    monkeypatch.setattr(stage, "parse_duty_rows", crash)
    f = fetched("32026R2656")
    assert f.rows == [] and f.refusal == "KeyError('rate')"


def test_the_tyres_act_is_refused_by_the_parser():
    f = fetched("32026R2650")
    assert f.rows == [] and f.refusal == TWO_RATES
    v = stage.verdict("bmw", f, None)
    assert v.status == "to_person" and v.reason.startswith("The parser could not read the table")


@pytest.mark.parametrize("key", ["lidl", "basf", "jack_wolfskin", "bmw"])
def test_each_company_has_a_few_clean_lines(key):
    lines, problems, _ = demo_parts.check_rows(stage.purchases(key), key)
    assert problems == [] and 3 <= len(lines) <= 6


@pytest.mark.parametrize("celex", ["32026R2656", "32026R2311", "32026R2393", "32026R2647"])
def test_the_lines_use_the_acts_own_codes(celex):
    f = fetched(celex)
    codes = {c["cn"] for c in demo_parts.products(f.act.sections)}
    lines, _, _ = demo_parts.check_rows(stage.purchases(stage.ACTS[celex].company))
    assert codes & {line.cn_code for line in lines}


def test_lidl_before_the_model():
    china = stage.check("lidl", fetched("32026R2656"))
    korea = stage.check("lidl", fetched("32026R2311"))
    by_id = {c.line.line_id: c for c in china.lines}
    assert by_id["L01"].match.tier == "very_likely"
    assert by_id["L01"].match.name == "Guangdong Guanhao High-Tech Co."
    assert by_id["L02"].match.tier == "no_match"
    assert by_id["L03"].scope.status == "out_of_scope" and by_id["L03"].match is None
    assert [c.line.line_id for c in korea.covered] == ["L03"]
    assert korea.covered[0].match is None  # one rate for the whole country, no names
    assert [line.line_id for line in stage.not_covered([china, korea])] == ["L04"]


def test_jack_wolfskin_before_the_model():
    found = stage.check("jack_wolfskin", fetched("32026R2393"))
    tiers = {c.line.line_id: c.match.tier if c.match else None for c in found.lines}
    assert tiers == {"J01": "uncertain", "J02": "identical", "J03": "no_match", "J04": None}


def test_basf_before_the_model():
    found = stage.check("basf", fetched("32026R2647"))
    status = {c.line.line_id: c.scope.status for c in found.lines}
    assert status == {"B01": "in_scope", "B02": "in_scope", "B03": "out_of_scope"}


def test_the_product_check_is_shiars_for_a_new_act():
    found = stage.check("basf", fetched("32026R2647"))
    assert [s.real for s in found.sources][1]


def test_an_accepted_read_gives_a_range():
    f = fetched("32026R2656")
    v = stage.verdict("lidl", f, answer_like_python(f))
    assert v.status == "accepted" and v.reason == ""
    assert (v.tally.rows, v.tally.rows_agree) == (2, 2)
    # L01: 1 850 000 at 28,8 % to 70,5 %; L02: 640 000 at 70,5 %
    assert (v.low, v.high) == (Decimal(984000), Decimal(1755450))
    assert v.counted == 2
    assert v.euros == "984,000 to 1,755,450 euros"


def test_two_reads_that_differ_go_to_a_person():
    f = fetched("32026R2656")
    v = stage.verdict("lidl", f, answer_like_python(f, rate="18,8"))
    assert v.status == "to_person" and v.reason == stage.DIFFER
    assert v.low is None and v.euros == ""


def test_a_registration_sums_nothing():
    f = fetched("32026R2647")
    v = stage.verdict("basf", f, answer_like_python(f))
    assert v.status == "registered" and v.reason == stage.REGISTERED
    assert v.low is None and v.counted == 0
    assert {s.note for s in v.stakes if s.scope.status != "out_of_scope"} == {stage.REGISTERED}


def test_a_parser_refusal_says_the_parsers_reason(monkeypatch):
    f = fetched("32026R2656")
    answer = answer_like_python(f)

    def refuse(raw):
        raise ValueError(TWO_RATES)

    monkeypatch.setattr(combine, "parse_duty_rows", refuse)
    v = stage.verdict("lidl", f, answer)
    assert v.status == "to_person"
    assert v.reason == (
        "The parser could not read the table: one TARIC additional code with two rates. "
        "A person reads this act. No euros are summed until then."
    )
    assert v.low is None
    assert "This act sets no duty rate." not in {s.note for s in v.stakes}


def test_no_answer_goes_to_a_person():
    v = stage.verdict("lidl", fetched("32026R2656"), None)
    assert v.status == "to_person" and v.low is None
    assert v.reason == (
        "The AI answer could not be used. A person reads this act. No euros are summed until then."
    )


def test_why_not_summed_keeps_no_sums_otherwise():
    f = fetched("32026R2647")
    outcome = demo.check(f.act, answer_like_python(f))
    assert demo.why_not_summed(f.act, outcome) == demo.no_sums(f.act, outcome, None)
    assert parse_duty_rows(f.act.raw) == []
