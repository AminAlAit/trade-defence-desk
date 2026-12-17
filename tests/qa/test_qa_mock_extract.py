"""
ask() with a scripted stand-in model: what is cached, what fails, and what the verifier
makes of a quote the act does not contain.
"""

from __future__ import annotations

import json

import pytest
from pydantic_ai import AgentRunError
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from trade_defence_desk import extract, verify
from trade_defence_desk.contracts.lane_a import ActSection
from trade_defence_desk.traces import tracing_on

CELEX = "32026R0001"
SECTIONS = [
    ActSection(
        celex=CELEX,
        section_id="tit",
        kind="title",
        order=0,
        text="Commission Implementing Regulation imposing a definitive anti-dumping duty",
    ),
    ActSection(
        celex=CELEX,
        section_id="rct_1",
        kind="recital",
        order=1,
        text="The Commission received a complaint.",
    ),
    ActSection(
        celex=CELEX,
        section_id="art_1.1",
        kind="article",
        order=2,
        text="A definitive anti-dumping duty is imposed on imports of steel wire.",
    ),
]
GOOD = {
    "stage": {
        "value": "definitive",
        "quote": "A definitive anti-dumping duty is imposed",
        "section_id": "art_1.1",
    },
    "product_text": {
        "value": "steel wire",
        "quote": "imports of steel wire",
        "section_id": "art_1.1",
    },
}


def scripted(calls: list[int], answer: str):
    """Checks one quote first, then answers with the given text. Counts its calls."""

    def reply(messages, _info: AgentInfo) -> ModelResponse:
        calls.append(1)
        if len(messages) == 1:
            quotes = [{"section_id": "art_1.1", "quote": "A definitive anti-dumping duty"}]
            return ModelResponse(parts=[ToolCallPart("check_quotes", {"quotes": quotes})])
        return ModelResponse(parts=[TextPart(answer)])

    return FunctionModel(reply)


@pytest.fixture(autouse=True)
def no_waits(monkeypatch):
    """A test must never sleep for a minute."""
    monkeypatch.setattr(extract, "RATE_LIMIT_WAIT", 0)
    monkeypatch.setattr(extract, "WRONG_MODEL_WAIT", 0)


def test_tracing_is_off_in_these_tests():
    assert tracing_on(exam=False) is False


def test_a_good_answer_is_cached_in_the_given_folder_only(tmp_path, monkeypatch):
    work = tmp_path / "cwd"
    work.mkdir()
    monkeypatch.chdir(work)  # a stray write to the default cache would land here
    cache = tmp_path / "cache"
    calls: list[int] = []

    answer, cached = extract.ask(
        CELEX, SECTIONS, scripted(calls, json.dumps(GOOD)), cache, exam=False
    )
    assert cached is False
    assert len(calls) == 2
    assert answer["reading"]["stage"]["value"] == "definitive"
    files = list(cache.iterdir())
    assert len(files) == 1
    assert files[0].name.startswith(CELEX + ".")
    assert json.loads(files[0].read_text(encoding="utf-8")) == answer
    assert list(work.iterdir()) == []

    again, cached = extract.ask(
        CELEX, SECTIONS, scripted(calls, json.dumps(GOOD)), cache, exam=False
    )
    assert cached is True
    assert again == answer
    assert len(calls) == 2  # the cache answered, the model was not asked


def test_the_recital_never_reaches_the_model(tmp_path):
    seen: list[str] = []

    def reply(messages, _info: AgentInfo) -> ModelResponse:
        seen.append(str(messages[0]))
        return ModelResponse(parts=[TextPart(json.dumps(GOOD))])

    extract.ask(CELEX, SECTIONS, FunctionModel(reply), tmp_path, exam=False)
    assert seen
    assert "[art_1.1]" in seen[0]
    assert "complaint" not in seen[0]


@pytest.mark.parametrize("bad", ["not json at all", '{"stage": {"value": "x"}}'])
def test_bad_output_twice_raises_and_caches_nothing(tmp_path, bad):
    calls: list[int] = []
    with pytest.raises(AgentRunError):
        extract.ask(CELEX, SECTIONS, scripted(calls, bad), tmp_path, exam=False)
    assert len(calls) == 3  # a quote check, a bad answer, one retry
    assert list(tmp_path.iterdir()) == []


def test_a_quote_the_act_lacks_passes_the_model_but_not_the_verifier(tmp_path):
    invented = dict(GOOD)
    invented["product_text"] = {
        "value": "steel wire",
        "quote": "imports of steel wire and cables",
        "section_id": "art_1.1",
    }
    answer, _ = extract.ask(
        CELEX, SECTIONS, scripted([], json.dumps(invented)), tmp_path, exam=False
    )
    extraction = extract.to_extraction(answer)
    assert extraction.product_text is not None

    checks = {c.field_path: c for c in verify.quote_gate(extraction, SECTIONS)}
    assert checks["stage"].status == "quote_found"
    assert checks["product_text"].status == "not_verified"
    assert "not word for word" in checks["product_text"].detail


def test_a_quote_pointing_at_a_recital_is_not_verified(tmp_path):
    pointed = dict(GOOD)
    pointed["stage"] = {
        "value": "complaint",
        "quote": "The Commission received a complaint.",
        "section_id": "rct_1",
    }
    answer, _ = extract.ask(
        CELEX, SECTIONS, scripted([], json.dumps(pointed)), tmp_path, exam=False
    )
    checks = {c.field_path: c for c in verify.quote_gate(extract.to_extraction(answer), SECTIONS)}
    assert checks["stage"].status == "not_verified"
    assert checks["stage"].section_id is None
