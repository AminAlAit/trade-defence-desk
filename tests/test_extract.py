"""
The model's reading, without a model: a scripted stand-in, and one recorded real answer.
"""

import json
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

import pytest
from pydantic_ai import ModelHTTPError
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart
from pydantic_ai.models.function import AgentInfo, FunctionModel

from trade_defence_desk import extract
from trade_defence_desk.acts import NotOnPracticeList
from trade_defence_desk.extract import act_text, ask, quote_check, read, to_extraction
from trade_defence_desk.normalise import load_sample, normalise

RECORDED = Path(__file__).parent / "fixtures" / "model_answers"
SECTIONS = normalise(load_sample("32026R2393"), "32026R2393")

ANSWER = {
    "stage": {
        "value": "definitive",
        "quote": "A definitive anti-dumping duty is imposed",
        "section_id": "art_1.1",
    },
    "duty_rows": [
        {
            "taric_additional_code": "88CB",
            "category": "individual",
            "rate_text": "39,8",
            "names": ["Hubei Unibon nonwovens Co Ltd"],
            "section_id": "art_1.2",
        },
        {
            "taric_additional_code": "8999",
            "category": "residual",
            "rate_text": "EUR 12 per tonne",
            "section_id": "art_1.2",
        },
    ],
}


def scripted(calls: list[int]):
    """A stand-in model: checks one quote first, then answers in JSON. Counts its calls."""

    def reply(messages, info: AgentInfo) -> ModelResponse:
        calls.append(1)
        if len(messages) == 1:
            quotes = [{"section_id": "art_1.1", "quote": "A definitive anti-dumping duty"}]
            return ModelResponse(parts=[ToolCallPart("check_quotes", {"quotes": quotes})])
        return ModelResponse(parts=[TextPart(json.dumps(ANSWER))])

    return FunctionModel(reply)


def test_the_model_sees_no_recitals():
    text = act_text(SECTIONS)
    assert "[tit]" in text and "[art_1.2]" in text and "[anx_1.2]" in text
    assert "[rct_" not in text and "[cit_" not in text


def test_the_quote_tool():
    assert quote_check(SECTIONS, "art_1.1", "A definitive anti-dumping duty is imposed") == "found"
    # curly or straight apostrophe, space before a comma or not: the same quote
    assert quote_check(SECTIONS, "art_1.1", "CN codes ex 5603 13 90, 5603 14 20") == "found"
    assert quote_check(SECTIONS, "art_1.1", "A provisional duty") == "not word for word in art_1.1"
    assert quote_check(SECTIONS, "rct_5", "anything").startswith("there is no paragraph")


def test_ask_checks_quotes_then_answers_and_caches(tmp_path):
    calls: list[int] = []
    answer, cached = ask("32026R2393", SECTIONS, scripted(calls), tmp_path, exam=False)
    assert (cached, len(calls), answer["requests"]) == (False, 2, 2)
    assert answer["reading"]["stage"]["value"] == "definitive"

    again, cached = ask("32026R2393", SECTIONS, scripted(calls), tmp_path, exam=False)
    assert cached and again == answer
    assert len(calls) == 2  # the cache answered, the model was not asked


def test_numbers_and_cost_come_from_python(tmp_path):
    answer, _ = ask("32026R2393", SECTIONS, scripted([]), tmp_path, exam=False)
    answer.update(tokens_in=1_000_000, tokens_out=1_000_000)
    extraction = to_extraction(answer)
    first, fallback = extraction.duty_rows
    assert first.rate_pct == Decimal("39.8")
    assert fallback.rate_pct is None and fallback.needs_review
    assert extraction.cost_eur is None  # the router: no cost per call
    assert extraction.system == "llm" and extraction.model == extract.MODEL
    answer["provider"] = "groq"  # an answer recorded with Groq is priced per token
    assert to_extraction(answer).cost_eur == Decimal("0.645000")  # (0.15 + 0.60) at 0.86


def test_an_act_off_the_list_is_never_sent(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    calls: list[int] = []
    with pytest.raises(NotOnPracticeList):
        read("32099R9999", scripted(calls), tmp_path)
    assert calls == []


def test_the_recorded_answer_for_2393():
    answer = json.loads((RECORDED / "32026R2393.json").read_text(encoding="utf-8"))
    extraction = to_extraction(answer)
    assert len(extraction.duty_rows) == 8
    assert [r.taric_additional_code for r in extraction.duty_rows][-1] == "8999"
    assert extraction.stage is not None and extraction.stage.value == "definitive"


def test_an_empty_quote_is_not_found():
    assert quote_check(SECTIONS, "art_1.1", " ") == "the quote is empty"


def test_a_rate_above_100_goes_to_a_person(tmp_path):
    answer, _ = ask("32026R2393", SECTIONS, scripted([]), tmp_path, exam=False)
    answer["reading"]["duty_rows"][0]["rate_text"] = "150"
    row = to_extraction(answer).duty_rows[0]
    assert (row.rate_pct, row.needs_review, row.formula_text) == (None, True, "150")


def test_no_key_no_call(tmp_path, monkeypatch):
    monkeypatch.delenv("ROUTER_URL", raising=False)
    monkeypatch.delenv("ROUTER_TOKEN", raising=False)
    with pytest.raises(extract.MissingKey, match="ROUTER_TOKEN"):
        ask("32026R2393", SECTIONS, cache=tmp_path, exam=False)


def test_the_exam_flag_reaches_the_trace(tmp_path, monkeypatch):
    seen = []

    @contextmanager
    def trace(celex, exam=False):
        seen.append(exam)
        yield

    monkeypatch.setattr(extract, "act_trace", trace)
    ask("32026R2393", SECTIONS, scripted([]), tmp_path, exam=True)
    assert seen == [True]


def test_a_full_minute_is_waited_out_once(tmp_path, monkeypatch):
    monkeypatch.setattr(extract, "RATE_LIMIT_WAIT", 0)
    calls: list[int] = []
    model = scripted(calls)
    answers = model.function

    def busy_once(messages, info):
        if not calls:
            calls.append(0)
            raise ModelHTTPError(status_code=429, model_name="test")
        return answers(messages, info)

    model.function = busy_once
    answer, cached = ask("32026R2393", SECTIONS, model, tmp_path, exam=False)
    assert not cached and answer["reading"]["stage"]["value"] == "definitive"


def test_another_model_is_asked_again(tmp_path, monkeypatch):
    monkeypatch.setattr(extract, "WRONG_MODEL_WAIT", 0)
    calls: list[int] = []
    model = scripted(calls)
    model._model_name = "nemotron-3-ultra"  # glm-5.3 busy: the router answers with another
    answers = model.function

    def free_again(messages, info):
        if calls:  # from the second call on, glm-5.3 answers
            model._model_name = "glm-5.3"
        return answers(messages, info)

    model.function = free_again
    answer, _ = ask("32026R2393", SECTIONS, model, tmp_path, exam=False, pin="glm-5.3")
    assert answer["served"] == ["glm-5.3"]
    assert len(calls) == 4  # a first run with a mixed answer, then a clean one


def test_three_answers_from_another_model_are_a_technical_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(extract, "WRONG_MODEL_WAIT", 0)
    calls: list[int] = []
    model = scripted(calls)
    model._model_name = "nemotron-3-ultra"
    with pytest.raises(extract.WrongModel):
        ask("32026R2393", SECTIONS, model, tmp_path, exam=False, pin="glm-5.3")
    assert len(calls) == 6  # three runs of two calls each
    assert not list(tmp_path.glob("*.json"))  # nothing is cached


def test_only_the_pinned_model_counts(tmp_path, monkeypatch):
    monkeypatch.setattr(extract, "WRONG_MODEL_WAIT", 0)

    def named(name):
        model = scripted([])
        model._model_name = name
        return model

    answer, _ = ask("32026R2393", SECTIONS, named("glm-5.3"), tmp_path, exam=False, pin="glm-5.3")
    assert answer["served"] == ["glm-5.3"]
    with pytest.raises(extract.WrongModel, match="answered by codestral-latest, not glm-5.3"):
        ask(
            "32026R2393",
            SECTIONS,
            named("codestral-latest"),
            tmp_path / "b",
            exam=False,
            pin="glm-5.3",
        )
