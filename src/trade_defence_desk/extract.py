"""
The model's reading of one act (A-03): what a table cannot say, each answer with its quote.

In our test: glm-5.3 through the team's AI Router, via PydanticAI, temperature 0. An answer from
any other model is refused there, so one run uses one model (AI rule 6). The website takes free
models instead, with the same instruction but without the tool for quotes (free_reads.py).
The model sees the title, the articles and the annexes, never the recitals (AI rule 4).
It can check its quotes with one tool, within a budget of a few calls. It also reads the
duty table, as a cross-check on the parser.

Answers are cached by model, prompt and input, so the same question is never asked
twice. Run it with the router's address and token in .env:
uv run --env-file .env tdd model read
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from decimal import Decimal
from pathlib import Path

from pydantic import Field
from pydantic_ai import (
    Agent,
    AgentRunError,
    ModelHTTPError,
    PromptedOutput,
    RunContext,
    UsageLimits,
)
from pydantic_ai.messages import ModelResponse
from pydantic_ai.models import Model
from pydantic_ai.models.openai import OpenAIChatModel
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.settings import ModelSettings

from trade_defence_desk.acts import NotOnPracticeList, open_act
from trade_defence_desk.contracts.lane_a import (
    SECTION_ID,
    ActConditions,
    ActExtraction,
    ActSection,
    DutyRow,
    Quoted,
)
from trade_defence_desk.contracts.lane_b import Contract, RateCategory
from trade_defence_desk.normalise import for_quote, normalise
from trade_defence_desk.parse_tables import rate_fields
from trade_defence_desk.traces import act_trace

PROVIDER = "ai-router"
TIER = "hetzner-pro"  # what we ask the router for
MODEL = "glm-5.3"  # the one model we accept answers from
SETTINGS = ModelSettings(temperature=0, max_tokens=32000, timeout=600)
BUDGET = UsageLimits(request_limit=6)  # quote checks, an answer, and one retry
CACHE = Path("data/model_cache")
PARTS = {"title", "article", "annex"}
RATE_LIMIT_WAIT = 60  # seconds to wait once when the provider says it is busy
# glm-5.3 is often busy, and the router then answers with another model: ask up to three
# times, a minute apart, before that act counts as a technical failure.
MODEL_TRIES = 3
WRONG_MODEL_WAIT = 60

# US dollars per million tokens in and out, for answers recorded with a provider that
# charges per token. The router runs on a flat subscription, so its answers have no cost.
# Groq: its price list [VERIFY, Dec 2026]. 0.86 EUR per USD [EST].
PRICES = {"groq": (Decimal("0.15"), Decimal("0.60"))}
EUR_PER_USD = Decimal("0.86")

INSTRUCTIONS = """\
You read one EU anti-dumping or anti-subsidy act. You see its title, articles and annexes.
Each paragraph starts with its id in square brackets, like [art_1.2].

Answer from the act's own words:
- Every value comes with a quote: words copied character for character from one paragraph,
  and that paragraph's id. The value must appear inside its quote, written as in the act.
- Check all your quotes with one call of the tool check_quotes, then answer.
- If the act does not say something, leave the field empty. Never guess and never compute:
  no date worked out from another date, no sums.

Fields:
- stage: the kind of duty, for example "provisional" or "definitive".
- origins: each country of origin, as written.
- product_text: the product, from its first word up to the first comma.
- cn_codes: one entry per CN code, as written, with "ex" only when the act writes "ex"
  in front of that code.
- applies_from_rule: the words that say when the act applies, for example
  "the day following that of its publication".
- previous_act: the number of the older act this one follows or changes, like "2026/1063".
- duty_rows: the duty table, one row per TARIC additional code. Tables are written on one
  line, cell after cell. A company cell may list several names, each after a dash: that is
  one row with all of those names. Leave out a row whose code is "See Annex": instead, the
  annex lists companies, each name followed by its TARIC additional code, and each of them
  is one row, category "cooperating_not_sampled", at the rate of the "See Annex" row, with
  the annex paragraph as section_id. Every row has a TARIC additional code except a
  country-wide rate. rate_text is the rate as written, decimal comma
  included, without "%". category is "individual" for a named company,
  "cooperating_not_sampled" for the companies of "other cooperating companies", "residual"
  for "all other imports", and "country_wide" when the act gives one rate for the whole
  country and no table. section_id is the paragraph that holds the row. Before you
  answer, check that every company listed in an annex has a row of its own.
- conditions: whether a commercial invoice is required for the company rates
  (invoice_declaration_required, with its quote in invoice_declaration), what happens to
  the provisional amounts, any retroactive collection, the clause for new exporting
  producers, and the act that made imports subject to registration. Each value is the few
  words of its quote that say it.
"""


class ModelRow(Contract):
    """
    One duty row as the model reads it. Python turns the rate text into a number.
    """

    taric_additional_code: str | None = None
    category: RateCategory
    rate_text: str
    names: list[str] = []
    section_id: str = Field(pattern=SECTION_ID)


class Reading(Contract):
    """
    What the model answers: the payload of an ActExtraction.
    """

    stage: Quoted | None = None
    origins: list[Quoted] = []
    product_text: Quoted | None = None
    cn_codes: list[Quoted] = []
    applies_from_rule: Quoted | None = None
    previous_act: Quoted | None = None
    duty_rows: list[ModelRow] = []
    conditions: ActConditions | None = None


class QuoteToCheck(Contract):
    section_id: str
    quote: str


class MissingKey(Exception):
    def __init__(self) -> None:
        super().__init__(
            "no ROUTER_URL or ROUTER_TOKEN. Put them in .env and run: "
            "uv run --env-file .env tdd ..."
        )


class WrongModel(Exception):
    """Another model answered: a technical failure, to be asked again later."""

    def __init__(self, served: list[str]) -> None:
        super().__init__(f"answered by {', '.join(served)}, not {MODEL}; ask again later")


# The instructions and the answer's shape together: a change to either is a new version.
_SETUP = INSTRUCTIONS + json.dumps(Reading.model_json_schema(), sort_keys=True)
PROMPT_VERSION = "v2-" + hashlib.sha256(_SETUP.encode()).hexdigest()[:8]


def act_text(sections: list[ActSection]) -> str:
    """
    What the model sees: title, articles and annexes, each paragraph with its id.
    """
    return "\n".join(f"[{s.section_id}] {s.text}" for s in sections if s.kind in PARTS)


def quote_check(sections: list[ActSection], section_id: str, quote: str) -> str:
    """
    'found' if the quote is word for word in that section, else why not.
    """
    section = next((s for s in sections if s.section_id == section_id), None)
    if section is None or section.kind not in PARTS:
        return f"there is no paragraph {section_id} in what you were given"
    if not for_quote(quote):
        return "the quote is empty"
    if for_quote(quote) in for_quote(section.text):
        return "found"
    return f"not word for word in {section_id}"


def _agent(model: Model) -> Agent[list[ActSection], Reading]:
    agent = Agent(
        model,
        output_type=PromptedOutput(Reading),
        instructions=INSTRUCTIONS,
        deps_type=list[ActSection],
        model_settings=SETTINGS,
        retries={"output": 1, "tools": 2},
    )

    @agent.tool
    def check_quotes(ctx: RunContext[list[ActSection]], quotes: list[QuoteToCheck]) -> list[str]:
        """Are these quotes word for word in their paragraphs? One answer per quote."""
        return [quote_check(ctx.deps, q.section_id, q.quote) for q in quotes]

    return agent


def cache_key(text: str) -> str:
    setup = [PROVIDER, MODEL, PROMPT_VERSION, dict(SETTINGS), text]
    return hashlib.sha256(json.dumps(setup, sort_keys=True).encode()).hexdigest()[:16]


def cached(celex: str, sections: list[ActSection], cache: Path = CACHE) -> dict | None:
    """
    The cached answer for this act, model and prompt, or None. Never asks the model.
    """
    path = cache / f"{celex}.{cache_key(act_text(sections))}.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def ask(
    celex: str,
    sections: list[ActSection],
    model: Model | None = None,
    cache: Path = CACHE,
    *,
    exam: bool,
    pin: str | None = None,
) -> tuple[dict, bool]:
    """
    The model's answer for one act, from the cache if it was asked before. True if cached.
    One Langfuse trace per new answer, if traces are on, and never for the exam.
    Through the router, only an answer from MODEL counts (pin); tests pass their own model.
    """
    if (answer := cached(celex, sections, cache)) is not None:
        return answer, True
    text = act_text(sections)
    path = cache / f"{celex}.{cache_key(text)}.json"

    if model is None:
        url, token = os.environ.get("ROUTER_URL"), os.environ.get("ROUTER_TOKEN")
        if not url or not token:
            raise MissingKey
        model = OpenAIChatModel(TIER, provider=OpenAIProvider(base_url=url, api_key=token))
        pin = MODEL
    with act_trace(celex, exam):
        agent = _agent(model)
        for attempt in range(MODEL_TRIES):
            if attempt:
                time.sleep(WRONG_MODEL_WAIT)  # another model answered: wait, then ask again
            start = time.perf_counter()
            try:
                result = agent.run_sync(text, deps=sections, usage_limits=BUDGET)
            except ModelHTTPError as e:
                if e.status_code != 429:
                    raise
                time.sleep(RATE_LIMIT_WAIT)  # busy: wait once, then retry
                result = agent.run_sync(text, deps=sections, usage_limits=BUDGET)
            served = sorted(
                {m.model_name or "" for m in result.all_messages() if isinstance(m, ModelResponse)}
            )
            if not pin or served == [pin]:
                break
        else:
            raise WrongModel(served)
    usage = result.usage
    answer = {
        "celex": celex,
        "provider": PROVIDER,
        "model": MODEL,
        "served": served,
        "prompt_version": PROMPT_VERSION,
        "reading": result.output.model_dump(mode="json"),
        "tokens_in": usage.input_tokens,
        "tokens_out": usage.output_tokens,
        "requests": usage.requests,
        "latency_ms": round((time.perf_counter() - start) * 1000),
    }
    cache.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(answer, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return answer, False


def _model_rate(rate_text: str) -> dict:
    """
    The rate fields for a rate the model read, the same way as for the parser. Rates above
    100 % are real (2025/1151: 131,1 %), and the quote gate still checks every one.
    """
    return rate_fields(rate_text)


def to_extraction(answer: dict) -> ActExtraction:
    """
    A cached answer as an ActExtraction. Rates and cost are computed here, never by the model.
    """
    reading = Reading.model_validate(answer["reading"])
    rows = [
        DutyRow(
            taric_additional_code=row.taric_additional_code,
            category=row.category,
            names=row.names,
            section_id=row.section_id,
            **_model_rate(row.rate_text),
        )
        for row in reading.duty_rows
    ]
    price = PRICES.get(answer["provider"])
    cost = None
    if price:
        dollars = (answer["tokens_in"] * price[0] + answer["tokens_out"] * price[1]) / 1_000_000
        cost = (dollars * EUR_PER_USD).quantize(Decimal("0.000001"))
    return ActExtraction(
        extraction_id=f"{answer['celex']}-llm-{answer['prompt_version']}",
        celex=answer["celex"],
        system="llm",
        provider=answer["provider"],
        model=answer["model"],
        prompt_version=answer["prompt_version"],
        tokens_in=answer["tokens_in"],
        tokens_out=answer["tokens_out"],
        cost_eur=cost,
        latency_ms=answer["latency_ms"],
        **reading.model_dump(exclude={"duty_rows"}),
        duty_rows=rows,
    )


def read(celex: str, model: Model | None = None, cache: Path = CACHE) -> ActExtraction:
    """
    Open a practice act, ask the model (or the cache), and give back its reading.
    """
    raw = open_act(celex)
    answer, _ = ask(celex, normalise(raw, celex), model, cache, exam=False)
    return to_extraction(answer)


def run(celexes: list[str]) -> int:
    """
    Read the named acts, one after another.
    """
    problems = 0
    for celex in celexes:
        try:
            sections = normalise(open_act(celex), celex)
            answer, from_cache = ask(celex, sections, exam=False)
        except MissingKey as e:
            print(e)
            return 1
        except NotOnPracticeList as e:
            print(f"{celex}: {e}")
            problems += 1
            continue
        except WrongModel as e:
            print(f"{celex}: {e}")
            problems += 1
            continue
        except AgentRunError as e:  # budget used up, or no valid answer: a person reads it
            print(f"{celex}: no model answer, {e}")
            problems += 1
            continue
        extraction = to_extraction(answer)
        how = "cached" if from_cache else f"{answer['latency_ms'] / 1000:.1f} s"
        print(
            f"{celex}: {len(extraction.duty_rows)} rows, {answer['tokens_in']} + "
            f"{answer['tokens_out']} tokens, {answer['requests']} calls, {how}"
        )
    return 1 if problems else 0
