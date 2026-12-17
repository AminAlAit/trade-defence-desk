"""
Property tests for the quote gate. Sections and extractions are built by hand, and only
fields that never load the CN code lists are used (stage, origins, product_text,
conditions).
"""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from trade_defence_desk.contracts.lane_a import (
    ActConditions,
    ActExtraction,
    ActSection,
    Quoted,
)
from trade_defence_desk.verify import quote_gate

CELEX = "32026R0001"
IDS = {
    "title": "tit",
    "article": "art_1.1",
    "annex": "anx_1.1",
    "recital": "rct_1",
    "citation": "cit_1",
    "final": "fin_1",
}

# A token never starts with a mark the gate drops the space before, so the cleaned text
# is the cleaned tokens joined by one space.
first_char = st.sampled_from(list("abcXYZ019'’“("))
rest_chars = st.text(alphabet=list("abcXYZ019,.;:)'’“”-/%"), max_size=6)
tokens = st.lists(st.builds(str.__add__, first_char, rest_chars), min_size=1, max_size=10)


def _section(kind: str, text: str) -> ActSection:
    return ActSection(celex=CELEX, section_id=IDS[kind], kind=kind, order=0, text=text)


def _extraction(**fields) -> ActExtraction:
    return ActExtraction(
        extraction_id="x-llm-1", celex=CELEX, system="llm", provider="t", model="t", **fields
    )


@given(tokens, st.data(), st.sampled_from(["title", "article", "annex"]))
def test_a_token_of_the_section_quoted_whole_is_found(words, data, kind):
    text = " ".join(words)
    value = data.draw(st.sampled_from(words))
    for variant in (value, value.upper(), value.lower()):
        checks = quote_gate(
            _extraction(stage=Quoted(value=variant, quote=text, section_id=IDS[kind])),
            [_section(kind, text)],
        )
        assert [c.status for c in checks] == ["quote_found"], checks[0].detail
        assert checks[0].section_id == IDS[kind]


@given(tokens, st.data())
def test_a_value_outside_its_quote_is_never_found(words, data):
    text = " ".join(words)
    value = data.draw(st.sampled_from(words)) + "#"  # "#" is never in the text
    checks = quote_gate(
        _extraction(stage=Quoted(value=value, quote=text, section_id="art_1.1")),
        [_section("article", text)],
    )
    assert [c.status for c in checks] == ["not_verified"]
    assert checks[0].detail == "the value is not inside its quote"


@given(tokens, tokens)
def test_a_quote_not_in_the_section_is_not_verified(words, extra):
    text = " ".join(words)
    quote = f"{text} # {' '.join(extra)}"
    checks = quote_gate(
        _extraction(stage=Quoted(value=words[0], quote=quote, section_id="art_1.1")),
        [_section("article", text)],
    )
    assert [c.status for c in checks] == ["not_verified"]
    assert "not word for word" in checks[0].detail


@given(tokens, st.data(), st.sampled_from(["recital", "citation", "final"]))
def test_sections_outside_title_article_annex_never_verify(words, data, kind):
    text = " ".join(words)
    value = data.draw(st.sampled_from(words))
    checks = quote_gate(
        _extraction(stage=Quoted(value=value, quote=text, section_id=IDS[kind])),
        [_section(kind, text)],
    )
    assert [c.status for c in checks] == ["not_verified"]
    assert checks[0].section_id is None


quoted = st.builds(
    Quoted,
    value=st.sampled_from(["a", "b", "zz"]),
    quote=st.sampled_from(["a b", "a", "q"]),
    section_id=st.sampled_from(["art_1.1", "rct_1", "anx_9.9"]),
)
maybe = st.one_of(st.none(), quoted)


@given(maybe, st.lists(quoted, max_size=4), maybe, maybe, maybe)
def test_one_check_per_quoted_field(stage, origins, product, declaration, provisional):
    conditions = ActConditions(invoice_declaration=declaration, provisional_collection=provisional)
    extraction = _extraction(
        stage=stage, origins=origins, product_text=product, conditions=conditions
    )
    sections = [_section("article", "a b"), _section("recital", "a b")]
    checks = quote_gate(extraction, sections)

    expected = [f"origins[{i}]" for i in range(len(origins))]
    named = {
        "stage": stage,
        "product_text": product,
        "conditions.invoice_declaration": declaration,
        "conditions.provisional_collection": provisional,
    }
    expected += [path for path, item in named.items() if item is not None]
    assert sorted(c.field_path for c in checks) == sorted(expected)
    assert len({c.check_id for c in checks}) == len(checks)
    assert all(c.status in {"quote_found", "not_verified"} for c in checks)
