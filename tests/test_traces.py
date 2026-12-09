"""
Traces with a fake Langfuse client, and the cost report on two made-up cached answers.
"""

import json
from contextlib import contextmanager

import langfuse
import pytest
from pydantic_ai import Agent

from trade_defence_desk.extract import PROMPT_VERSION
from trade_defence_desk.traces import act_trace, cost_and_speed, slow_end, tracing_on


class FakeClient:
    def __init__(self):
        self.traces: list[str] = []
        self.flushed = 0

    @contextmanager
    def start_as_current_observation(self, name, metadata=None):
        self.traces.append(name)
        yield

    def flush(self):
        self.flushed += 1


@pytest.fixture
def client(monkeypatch):
    fake = FakeClient()
    monkeypatch.setattr(langfuse, "get_client", lambda: fake)
    monkeypatch.setattr(Agent, "instrument_all", staticmethod(lambda *a, **k: None))
    return fake


@pytest.fixture
def keys(monkeypatch):
    monkeypatch.setenv("LANGFUSE_PUBLIC_KEY", "pk-test")
    monkeypatch.setenv("LANGFUSE_SECRET_KEY", "sk-test")


def test_off_without_keys(monkeypatch, client):
    monkeypatch.delenv("LANGFUSE_PUBLIC_KEY", raising=False)
    monkeypatch.delenv("LANGFUSE_SECRET_KEY", raising=False)
    assert not tracing_on()
    with act_trace("32026R2393"):
        pass
    assert client.traces == []


def test_one_trace_per_act(keys, client):
    with act_trace("32026R2393"):
        pass
    assert (client.traces, client.flushed) == (["act 32026R2393"], 1)


def test_never_for_the_exam(keys, client):
    assert not tracing_on(exam=True)
    with act_trace("32025R0001", exam=True):
        pass
    assert client.traces == []


def test_cost_and_speed_from_the_cache(tmp_path):
    for celex, tokens_in, ms in (("32026R2393", 6000, 50_000), ("32026R2311", 4000, 10_000)):
        answer = {
            "celex": celex,
            "provider": "groq",
            "model": "openai/gpt-oss-120b",
            "prompt_version": PROMPT_VERSION,
            "reading": {},
            "tokens_in": tokens_in,
            "tokens_out": 2000,
            "requests": 2,
            "latency_ms": ms,
        }
        (tmp_path / f"{celex}.key.json").write_text(json.dumps(answer), encoding="utf-8")
    numbers = cost_and_speed(tmp_path)
    assert numbers["acts"] == 2
    # (5000 * 0.15 + 2000 * 0.60) / 1e6 dollars at 0.86 EUR, on average
    assert numbers["cost_per_act_eur"] == pytest.approx(0.001677, abs=1e-6)
    assert numbers["seconds_max"] == 50.0


def test_no_cache_no_numbers(tmp_path):
    assert cost_and_speed(tmp_path) == {"acts": 0}


def test_a_failed_call_is_still_sent(keys, client):
    with pytest.raises(RuntimeError), act_trace("32026R2393"):
        raise RuntimeError("Groq timed out")
    assert client.flushed == 1


def test_cost_counts_only_the_current_prompt(tmp_path):

    for version, ms in ((PROMPT_VERSION, 1_000), ("v1-old", 94_000)):
        answer = {
            "celex": "32026R2393",
            "provider": "groq",
            "model": "openai/gpt-oss-120b",
            "prompt_version": version,
            "reading": {},
            "tokens_in": 1,
            "tokens_out": 1,
            "requests": 1,
            "latency_ms": ms,
        }
        (tmp_path / f"32026R2393.{version}.json").write_text(json.dumps(answer), encoding="utf-8")
    numbers = cost_and_speed(tmp_path)
    assert (numbers["acts"], numbers["seconds_max"]) == (1, 1.0)


def test_the_slow_end_stays_inside_the_times():
    assert slow_end([46.6, 59.6, 83.9, 139.9]) <= 139.9
    assert slow_end([5.0]) == 5.0
