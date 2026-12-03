"""
The demo's logic: the recorded reading of 2026/2393, the planted slip, and the sums of
example 06 for the made-up importer. No test here asks the AI Router.
"""

import os
import re
from decimal import Decimal

import pytest

from trade_defence_desk import demo, demo_parts, extract
from trade_defence_desk.demo_parts import NameMatch

EXAMPLE_CSV = demo_parts.EXAMPLE.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def act() -> demo.Act:
    return demo.load(demo.DEFAULT_ACT)


@pytest.fixture(scope="module")
def reading(act) -> demo.Reading:
    found = demo.recorded(act)
    assert found is not None, "the recorded answer for 2026/2393 is in data/model_cache"
    return found


@pytest.fixture(scope="module")
def outcome(act, reading):
    return demo.check(act, reading.answer)


@pytest.fixture(scope="module")
def found(act, outcome):
    """
    The stakes of the example importer, with the stand-ins, so teammates' code cannot move them.
    """
    lines, problems = demo_parts._stand_in_rows(EXAMPLE_CSV)
    assert problems == []
    scope_of = demo_parts._stand_in_scope(
        outcome.extraction.origin_countries, demo_parts.products(act.sections)
    )
    return demo.stakes(lines, outcome.extraction.duty_rows, scope_of, demo_parts._stand_in_best)


def by_line(stakes, line_id):
    return next(s for s in stakes if s.line.line_id == line_id)


# ------------------------------------------------------------------ the acts


def test_the_demo_opens_only_sample_acts():
    assert demo.demo_acts()[0] == demo.DEFAULT_ACT
    assert len(demo.demo_acts()) == 4
    with pytest.raises(ValueError, match="not a sample act"):
        demo.load("32099R0001")


def test_the_number_of_an_act(act):
    assert act.number == "2026/2393"
    assert act.section("art_1.2") is not None
    assert act.section("no_such_section") is None


def test_a_section_is_named_as_a_reader_says_it(act):
    assert act.place("tit") == "the title"
    assert act.place("art_1.2") == "Article 1(2)"
    assert act.place("art_4.1") == "Article 4"  # one paragraph, not numbered in the act
    assert act.place("anx_1.2") == "the Annex, part 2"
    assert act.place("rct_12") == "recital 12"


# ------------------------------------------------------------------ the recorded reading


def test_the_recorded_reading_is_accepted(reading, outcome):
    assert reading.live is False
    assert reading.served == "glm-5.3"
    counts = demo.tally(outcome)
    assert (counts.rows_agree, counts.rows) == (8, 8)
    assert counts.quotes_found == counts.quotes
    assert counts.accepted


def test_each_row_says_where_it_comes_from(outcome):
    views = demo.rows(outcome)
    first = views[0]
    assert (first.code, first.rate, first.section_id) == ("88CB", "39,8\u00a0%", "art_1.2")
    assert first.accepted and first.reason == ""
    assert {v.kind for v in views} == {
        "named company",
        "other cooperating (annex)",
        "all other imports",
    }


def test_the_rest_of_the_act_comes_with_found_quotes(outcome):
    labels = {f.label: f for f in demo.fields(outcome)}
    assert labels["Kind of duty"].value == "definitive"
    assert all(f.found for f in labels.values())


def test_a_reading_is_the_same_as_itself(reading):
    assert demo.differences(reading.answer, reading.answer) == []


def test_a_changed_rate_is_a_difference(reading):
    other = demo.plant(reading.answer, "88CB", "38,9")
    assert demo.differences(reading.answer, other) == ["duty rows: 1 differ"]


# ------------------------------------------------------------------ the source box


def test_table_lines_puts_one_row_per_line():
    text = (
        "Company rate code \u2014 Hubei Ltd 39,8 88CB \u2014 Changde Ltd \u2014 Tian Ltd "
        "48,1 88CC Other cooperating companies 47,1 See Annex All other imports 48,1 8999"
    )
    starts = ["Hubei Ltd", "Changde Ltd", *demo.OPENS.values()]
    assert demo.table_lines(text, starts) == [
        "Company rate code",
        "Hubei Ltd 39,8 88CB",
        "Changde Ltd / Tian Ltd 48,1 88CC",
        "Other cooperating companies 47,1 See Annex",
        "All other imports 48,1 8999",
    ]


def test_highlight_escapes_the_act_and_marks_the_needles():
    assert demo.highlight("A <b> & 39,8", ["39,8", ""]) == "A &lt;b&gt; &amp; <mark>39,8</mark>"


def test_the_source_marks_only_the_clicked_row(act, outcome):
    views = demo.rows(outcome)
    residual = next(v for v in views if v.code == "8999")
    [(section_id, lines)] = demo.quotes(act, views, residual)
    assert section_id == "art_1.2"
    marked = [line for line in lines if "<mark>" in line]
    assert len(marked) == 1
    assert marked[0].startswith("<mark>All other imports</mark>")
    assert "<mark>48,1</mark>" in marked[0]


def test_an_annex_row_also_shows_its_rate_in_the_article(act, outcome):
    views = demo.rows(outcome)
    annex = next(v for v in views if v.code == "88CD")
    found = dict(demo.quotes(act, views, annex))
    assert list(found) == ["anx_1.2", "art_1.2"]
    assert any("<mark>88CD</mark>" in line for line in found["anx_1.2"])
    [rate_line] = [line for line in found["art_1.2"] if "<mark>" in line]
    assert "<mark>Other cooperating companies</mark> <mark>47,1</mark>" in rate_line


def test_a_quote_never_shows_a_dash(act, outcome):
    views = demo.rows(outcome)
    for view in views:
        for _, lines in demo.quotes(act, views, view):
            assert not any("\u2014" in line or "\u2013" in line for line in lines)


# ------------------------------------------------------------------ the planted slip


@pytest.mark.parametrize(
    ("before", "after"),
    [("39,8", "38,9"), ("48,1", "41,8"), ("15,8", "18,5"), ("50,0", "51,0"), ("7", "70")],
)
def test_swapped_makes_a_tired_readers_slip(before, after):
    assert demo.swapped(before) == after


def test_a_planted_slip_is_caught(act, reading):
    planted = demo.check(act, demo.plant(reading.answer, "88CB", "38,9"))
    hit = next(v for v in demo.rows(planted) if v.code == "88CB")
    assert not hit.accepted
    assert "39,8" in hit.reason and "38,9" in hit.reason
    assert not planted.accepted
    assert reading.answer["reading"]["duty_rows"][0]["rate_text"] == "39,8"  # a copy only


def test_a_slip_into_a_missing_row_is_refused(reading):
    with pytest.raises(StopIteration):
        demo.plant(reading.answer, "XXXX", "1,0")


# ------------------------------------------------------------------ example 06


def test_the_sums_of_example_06(found):
    stakes, _ = found
    low, high = demo.totals(stakes)
    assert (low, high) == (Decimal(215720), Decimal(250120))
    assert demo.between(low, high) == "215,720 to 250,120\u00a0euros"
    assert [s.line.line_id for s in stakes if s.counted] == ["L01", "L02"]


def test_l01_waits_for_the_same_legal_entity(found):
    stakes, questions = found
    l01 = by_line(stakes, "L01")
    assert (l01.low, l01.high) == (Decimal(159200), Decimal(192400))
    assert l01.rate == "39,8\u00a0% to 48,1\u00a0%"
    assert l01.match is not None and l01.match.tier == "uncertain"
    ask = next(q for q in questions if q.about == "L01")
    assert (ask.kind, ask.at_stake) == ("same_legal_entity", Decimal(33200))


def test_lines_a_person_must_place_are_not_counted(found):
    stakes, questions = found
    waiting = [s.line.line_id for s in stakes if s.scope.status == "unsure"]
    assert waiting == ["L03", "L06", "L08", "L09"]
    assert demo.pending(stakes) == (4, Decimal(221260))
    asks = {q.about: q for q in questions if q.kind == "outside_scope"}
    assert asks["L06"].at_stake == Decimal(144300)


def test_the_decisions_list_puts_the_most_money_first(found):
    _, questions = found
    ordered = demo.decision_list(questions)
    assert [q.about for q in ordered] == ["L06", "L03", "L01", "L08", "L09", "L02"]
    assert ordered[-1].at_stake == Decimal(1200)


def test_an_act_with_no_duty_table_asks_nothing(found):
    stakes, _ = found
    lines = [s.line for s in stakes]

    def scope_of(_line):
        return demo_parts.Scope("in_scope", "cn_listed", "")

    again, questions = demo.stakes(lines, [], scope_of, demo_parts._stand_in_best)
    assert questions == []
    assert not any(s.counted for s in again)


def test_cost_needs_a_plain_rate(outcome):
    row = outcome.extraction.duty_rows[0].model_copy(update={"rate_pct": None})
    with pytest.raises(ValueError, match="not a plain percentage"):
        demo.cost(Decimal(100), row)


def test_euros_never_breaks_before_the_word():
    assert demo.euros(Decimal(1200)) == "1,200\u00a0euros"
    assert demo.euros(None) == ""
    assert demo.between(Decimal(5), Decimal(5)) == "5\u00a0euros"
    assert demo.between(None, Decimal(5)) == ""


# ------------------------------------------------------------------ the stand-ins


def test_the_stand_in_matcher_never_accepts_a_near_name_alone():
    act_names = ["Hubei Unibon nonwovens Co Ltd", "Hebei Saikefu Nonwovens Co., Ltd."]
    assert demo_parts._stand_in_best("HUBEI UNIBON NONWOVENS CO LTD", act_names) == NameMatch(
        "Hubei Unibon nonwovens Co Ltd", "identical", 1.0
    )
    for close in ("Hubei Unibon nonwovens Co., Ltd", "Hubei Unibon Non-Woven Co., Ltd."):
        near = demo_parts._stand_in_best(close, act_names)
        assert (near.name, near.tier) == ("Hubei Unibon nonwovens Co Ltd", "uncertain")
    assert demo_parts._stand_in_best("Lucky Gnome Garden Co Ltd", act_names).tier == "no_match"
    assert demo_parts._stand_in_best("Anyone", []).tier == "no_match"


def test_the_stand_in_row_check_names_the_bad_row():
    header, first, *_ = EXAMPLE_CSV.splitlines()
    broken = first.replace("400000", "a lot", 1)
    lines, problems = demo_parts._stand_in_rows("\n".join([header, first, broken]))
    assert len(lines) == 1
    assert [(p.row, p.line_id) for p in problems] == [(3, "L01")]
    assert "annual_customs_value_eur" in problems[0].reason


@pytest.mark.parametrize(
    ("changes", "reason"),
    [
        ({"origin": "VN"}, "country_not_listed"),
        ({"cn_code": None, "taric_code": None}, "no_product_code"),
        ({"cn_code": "56031420", "taric_code": None}, "cn_listed"),
        ({"cn_code": "56031390", "taric_code": None}, "ex_code_needs_taric"),
        ({"cn_code": "56031390", "taric_code": "5603139070"}, "taric_listed"),
        ({"cn_code": "56031390", "taric_code": "5603139010"}, "taric_not_listed"),
        ({"cn_code": "56031420", "taric_code": "5603139070"}, "codes_disagree"),
        ({"cn_code": "39269097", "taric_code": None}, "cn_not_listed"),
    ],
)
def test_the_stand_in_product_check(act, found, changes, reason):
    stakes, _ = found
    line = by_line(stakes, "L01").line.model_copy(update=changes)
    scope_of = demo_parts._stand_in_scope(["CN"], demo_parts.products(act.sections))
    scope = scope_of(line)
    assert scope.reason == reason
    assert scope.status == demo_parts.STATUS.get(reason, "unsure")
    assert scope.text == demo_parts.SCREEN[reason]


def test_the_parts_say_who_made_them():
    _, source = demo_parts.importer_csv()
    assert source.step == "Purchase lines"
    _, _, checked = demo_parts.check_rows(EXAMPLE_CSV)
    assert checked.step == "Row check"
    _, matched = demo_parts.matcher()
    assert matched.step == "Name matcher"


# ------------------------------------------------------------------ the live read


@pytest.mark.parametrize(
    ("error", "says"),
    [
        (extract.MissingKey(), "no AI Router address or token"),
        (extract.WrongModel(["gpt-oss-120b"]), "so the answer does not count"),
        (TimeoutError(), "gave no answer (TimeoutError)"),
    ],
)
def test_a_failed_live_read_says_why(monkeypatch, act, error, says):
    def ask(*_args, **_kwargs):
        raise error

    monkeypatch.setattr(extract, "ask", ask)
    with pytest.raises(demo.LiveFailed, match=re.escape(says)):
        demo.read_live(act)


def test_a_live_read_never_uses_the_cache(monkeypatch, act, reading):
    seen = {}

    def ask(celex, sections, cache, exam):
        seen.update(celex=celex, cache=cache, exam=exam)
        return reading.answer, None

    monkeypatch.setattr(extract, "ask", ask)
    live = demo.read_live(act)
    assert live.live and live.answer is reading.answer
    assert seen["exam"] is False
    assert seen["cache"] != extract.CACHE and not seen["cache"].exists()  # a fresh, gone folder


# ------------------------------------------------------------------ setup


def test_load_env_never_overrides_the_shell(tmp_path, monkeypatch):
    env = tmp_path / ".env"
    env.write_text('# a comment\nDEMO_A="one"\nDEMO_B=two\nnot a pair\n', encoding="utf-8")
    monkeypatch.setenv("DEMO_B", "from the shell")
    monkeypatch.delenv("DEMO_A", raising=False)
    demo.load_env(env)
    assert os.environ["DEMO_A"] == "one"
    assert os.environ["DEMO_B"] == "from the shell"
    demo.load_env(tmp_path / "missing.env")  # no file: nothing happens


def test_router_up_is_false_without_an_address(monkeypatch):
    monkeypatch.delenv("ROUTER_URL", raising=False)
    monkeypatch.delenv("ROUTER_TOKEN", raising=False)
    assert demo.router_up() is False


def test_router_up_asks_the_health_check(monkeypatch):
    monkeypatch.setenv("ROUTER_URL", "http://router.test:20128/v1")
    monkeypatch.setenv("ROUTER_TOKEN", "t")
    asked = []

    class Answer:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def urlopen(url, timeout):
        asked.append(url)
        return Answer()

    monkeypatch.setattr(demo.urllib.request, "urlopen", urlopen)
    assert demo.router_up() is True
    assert asked == ["http://router.test:20128/health"]

    def down(url, timeout):
        raise OSError("no route")

    monkeypatch.setattr(demo.urllib.request, "urlopen", down)
    assert demo.router_up() is False


def test_router_up_is_false_on_any_failure(monkeypatch):
    import http.client

    monkeypatch.setenv("ROUTER_URL", "router-without-a-scheme")
    monkeypatch.setenv("ROUTER_TOKEN", "t")
    assert demo.router_up() is False  # urllib raises ValueError here, not OSError

    def odd(url, timeout):
        raise http.client.BadStatusLine("not http")

    monkeypatch.setenv("ROUTER_URL", "http://router.test/v1")
    monkeypatch.setattr(demo.urllib.request, "urlopen", odd)
    assert demo.router_up() is False


# ------------------------------------------------------------------ review fixes


def test_a_named_rate_that_is_not_a_percentage_goes_to_a_person(act, outcome):
    lines, _ = demo_parts._stand_in_rows(EXAMPLE_CSV)
    rows = [
        r.model_copy(update={"rate_pct": None}) if r.taric_additional_code == "88CB" else r
        for r in outcome.extraction.duty_rows
    ]
    scope_of = demo_parts._stand_in_scope(["CN"], demo_parts.products(act.sections))
    found, questions = demo.stakes(lines, rows, scope_of, demo_parts._stand_in_best)
    l01 = by_line(found, "L01")
    assert not l01.counted and l01.low is None
    ask = next(q for q in questions if q.about == "L01")
    assert ask.kind == "measure_needs_review"
    assert "not a plain percentage" in ask.question


def test_the_question_names_the_company_the_matcher_found(act, outcome):
    lines, _ = demo_parts._stand_in_rows(EXAMPLE_CSV)
    second = "Tiandingfeng Nonwovens Co Ltd"  # the second name of the 88CC row

    def best(invoice_name, act_names):
        return NameMatch(second, "uncertain", 0.9)

    scope_of = demo_parts._stand_in_scope(["CN"], demo_parts.products(act.sections))
    _, questions = demo.stakes(lines[:1], outcome.extraction.duty_rows, scope_of, best)
    [ask] = [q for q in questions if q.kind == "same_legal_entity"]
    assert ask.question.endswith(f"the same legal entity as {second}?")


def test_only_a_definitive_act_is_summed():
    def why(celex):
        act = demo.load(celex)
        reading = demo.recorded(act)
        outcome = demo.check(act, reading.answer if reading else None)
        return demo.no_sums(act, outcome, demo.followed_by(act))

    assert why("32026R2393") is None
    assert why("32026R2311") is None
    assert why("32026R1063").startswith("This act set a provisional duty")
    assert "Regulation (EU) 2026/2393 follows it" in why("32026R1063")
    assert why("32025R2409").startswith("Imports are registered: duty may be collected later")
    assert demo.no_sums(demo.load("32026R2393"), None, None).startswith("This act sets no duty")
