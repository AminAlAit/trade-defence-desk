"""
The reads on the public page: free models only, through tdd-combo on OmniRoute.
Only a few new reads a day, two acts at a time. When no new read comes in 90 seconds, the page
shows a saved one with its date. To save new ones: uv run python -m trade_defence_desk.free_reads
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import sys
import threading
import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, date, datetime
from functools import cache
from pathlib import Path

from openai import AsyncOpenAI, Timeout
from pydantic_ai import Agent, PromptedOutput
from pydantic_ai.exceptions import ModelAPIError, ModelHTTPError
from pydantic_ai.messages import ModelResponse, PartDeltaEvent, PartStartEvent, TextPart
from pydantic_ai.models.openai import OpenAIChatModel, OpenAIChatModelSettings
from pydantic_ai.profiles.openai import OpenAIModelProfile
from pydantic_ai.providers.openai import OpenAIProvider
from pydantic_ai.usage import UsageLimits

from trade_defence_desk import extract, stage, stage_reads

COMBO = "tdd-combo"
READS_A_DAY = 5  # full reads of all five acts; the key has its own limit on the server
AT_ONCE = 2  # the free models refuse more requests at the same time
PATIENCE = 90.0  # seconds from the click until a saved read shows instead
ASK_AGAIN = 8.0  # seconds to wait when every model is busy; the key allows 15 requests a minute
KEEP = 600.0  # seconds a fetched act is used again
NO_USE = (400, 401, 403)  # asking again changes nothing
REFUSED = (401, 403)  # a wrong or disabled key
NO_WAY = ("ConnectError", "ConnectTimeout", "ProxyError")
JOINING = 25.0  # seconds to wait for the network: a page that just woke up may still join it
SAVED = Path(__file__).with_name("saved_reads")
SETTINGS = OpenAIChatModelSettings(temperature=0, max_tokens=32000, openai_reasoning_effort="low")
SLOWEST = Timeout(240, connect=5)  # seconds for one answer, and for the connection
TAIL = 180  # letters of the answer that show while the model still writes it
BUDGET = UsageLimits(request_limit=2)  # an answer, and one retry
FRESH = {"X-OmniRoute-No-Cache": "true"}  # else it repeats its last answer to the same act
# The free models trip over the quote tool. Code checks every quote after the answer anyway.
TOOL_LINE = "- Check all your quotes with one call of the tool check_quotes, then answer.\n"
INSTRUCTIONS = extract.INSTRUCTIONS.replace(TOOL_LINE, "")
PROMPT_VERSION = "free-" + hashlib.sha256(INSTRUCTIONS.encode()).hexdigest()[:8]


def _model(name: str) -> OpenAIChatModel:
    url, key = os.environ.get("OMNIROUTE_URL"), os.environ.get("OMNIROUTE_KEY")
    if not url or not key:  # never call without the key: its limits only count with it
        raise stage_reads.NotReached("no address or key for the free AI models")
    client = AsyncOpenAI(
        base_url=url, api_key=key, max_retries=0, default_headers=FRESH, timeout=SLOWEST
    )
    one_message = OpenAIModelProfile(openai_chat_supports_multiple_system_messages=False)
    return OpenAIChatModel(name, provider=OpenAIProvider(openai_client=client), profile=one_message)


def short_name(served: str) -> str:
    """
    A model's name for the page: "prime-intellect/intellect-4:free" is "intellect-4".
    """
    return served.split("/")[-1].removesuffix(":free")


def unreached(e: BaseException | None) -> bool:
    """
    True when no connection came about, so no model saw the question.
    """
    while e is not None:
        if type(e).__name__ in NO_WAY:  # by name: openai brings its own copy of httpx
            return True
        e = e.__cause__ or e.__context__
    return False


def follow(heard: Callable[[dict], object]):
    """
    Tells `heard` twice a second how far the model is: how much it has thought, or what it wrote.
    """

    async def listen(_, events) -> None:
        writing, letters, tail, last = False, 0, "", 0.0
        async for event in events:
            if isinstance(event, PartStartEvent):
                writing, letters, tail = isinstance(event.part, TextPart), 0, ""
                new = getattr(event.part, "content", "")
            elif isinstance(event, PartDeltaEvent):
                new = getattr(event.delta, "content_delta", "")
            else:
                continue
            letters += len(new or "")
            tail = (tail + (new or ""))[-TAIL:]
            if letters and time.monotonic() - last > 0.5:
                last = time.monotonic()
                heard({"writing": writing, "letters": letters, "tail": tail if writing else ""})

    return listen


def read(
    fetched: stage.Fetched,
    name: str = COMBO,
    timeout: float | None = None,
    heard: Callable[[dict], object] | None = None,
) -> dict:
    """
    A new read of one act by a free model, in the same shape as extract.ask gives it.
    With a timeout it asks again while the models are busy, and stops when the time is up.
    `heard` is told how far the model is.
    """
    start = time.perf_counter()
    text = extract.act_text(fetched.act.sections)

    async def once():
        model = _model(name)  # a new one each time: it takes the way through the network with it
        agent = Agent(
            model,
            output_type=PromptedOutput(extract.Reading),
            instructions=INSTRUCTIONS,
            model_settings=SETTINGS,
            retries={"output": 1},
        )
        try:
            listen = follow(heard) if heard else None
            return await agent.run(text, usage_limits=BUDGET, event_stream_handler=listen)
        finally:
            await model.client.close()

    async def ask():
        while True:
            try:
                return await once()
            except ModelHTTPError as e:
                if e.status_code in REFUSED:
                    raise stage_reads.NotReached("the key was refused") from e
                if timeout is None or e.status_code in NO_USE:
                    raise
            except ModelAPIError as e:
                if not unreached(e):
                    raise
                if timeout is None or time.perf_counter() - start > JOINING:
                    raise stage_reads.NotReached("no connection to the AI models") from e
            await asyncio.sleep(ASK_AGAIN)

    result = asyncio.run(asyncio.wait_for(ask(), timeout))
    served = [m.model_name or "" for m in result.all_messages() if isinstance(m, ModelResponse)]
    return {
        "celex": fetched.celex,
        "provider": "omniroute",
        "model": short_name(served[-1]) or name,
        "served": served,
        "prompt_version": PROMPT_VERSION,
        "reading": result.output.model_dump(mode="json"),
        "tokens_in": result.usage.input_tokens,
        "tokens_out": result.usage.output_tokens,
        "requests": result.usage.requests,
        "latency_ms": round((time.perf_counter() - start) * 1000),
    }


def _today() -> date:
    return datetime.now(UTC).date()


class Allowance:
    """
    How many acts may still be read today (UTC). A restart of the app starts the count again;
    the limit on the key does not.
    """

    def __init__(self, acts: int | None = None):
        self.acts = READS_A_DAY * len(stage.all_acts()) if acts is None else acts
        self._lock = threading.Lock()
        self._day = _today()
        self._used = 0

    def take(self) -> bool:
        with self._lock:
            if (today := _today()) != self._day:
                self._day, self._used = today, 0
            if self._used >= self.acts:
                return False
            self._used += 1
            return True

    def give_back(self) -> None:
        """
        A read that never reached a model does not count.
        """
        with self._lock:
            self._used = max(0, self._used - 1)


class Acts:
    """
    The texts of the acts, each kept for ten minutes: many clicks are still one download.
    """

    def __init__(self, fetch: Callable[[str], bytes] = stage.fetch):
        self.fetch = fetch
        self._kept: dict[str, tuple[float, bytes]] = {}
        self._locks = {celex: threading.Lock() for celex in stage.all_acts()}

    def get(self, celex: str) -> bytes:
        with self._locks[celex]:
            at, raw = self._kept.get(celex, (0.0, b""))
            if not raw or time.monotonic() - at > KEEP:
                raw = self.fetch(celex)
                self._kept[celex] = time.monotonic(), raw
            return raw


def saved(celex: str) -> tuple[dict, str] | None:
    """
    The saved read of one act and its date in words, or None.
    """
    path = SAVED / f"{stage.guard(celex).celex}.json"
    if not path.exists():
        return None
    kept = json.loads(path.read_text(encoding="utf-8"))
    day = date.fromisoformat(kept["read_on"])
    return kept["answer"], f"{day.day} {day:%b %Y}"


class Newest:
    """
    The newest answer for each act. It shows when no new one can be had, before the saved one.
    """

    def __init__(self, ask: Callable[..., dict]):
        self.ask = ask
        self._kept: dict[str, tuple[dict, str]] = {}

    def read(self, fetched: stage.Fetched, **how) -> dict:
        answer = self.ask(fetched, **how)
        day = _today()
        self._kept[fetched.celex] = answer, f"{day.day} {day:%b %Y}"
        return answer

    def saved(self, celex: str) -> tuple[dict, str] | None:
        return self._kept.get(celex) or saved(celex)


def board() -> stage_reads.Board:
    allowance, newest = Allowance(), Newest(read)
    return stage_reads.Board(
        newest.read,
        Acts().get,
        saved=newest.saved,
        allowed=allowance.take,
        give_back=allowance.give_back,
        at_once=AT_ONCE,
        patience=PATIENCE,
    )


@cache
def shared_board() -> stage_reads.Board:
    """
    One board for all pages and visitors, so the limits count for all of them together.
    """
    return board()


def save(celex: str, name: str) -> str:
    """
    Read one act and keep the answer with today's date. One line on how it went.
    """
    fetched = stage.fetch_and_prepare(celex)
    try:
        answer = read(fetched, name)
        verdict = stage.verdict(stage.guard(celex).company, fetched, answer)
    except Exception as e:  # the older saved read stays
        return f"{celex} NOT saved: {type(e).__name__}"
    kept = {"read_on": _today().isoformat(), "answer": answer}
    text = json.dumps(kept, indent=1, ensure_ascii=False) + "\n"
    (SAVED / f"{celex}.json").write_text(text, encoding="utf-8", newline="\n")
    return f"{celex} {verdict.status} {answer['model']} {answer['latency_ms'] / 1000:.0f} s"


def main(argv: list[str]) -> int:
    """
    Read the five acts, two at a time like the page, and save each answer.
    """
    name = argv[0] if argv else COMBO
    SAVED.mkdir(exist_ok=True)
    stage._matcher()  # loads once, before the threads
    with ThreadPoolExecutor(AT_ONCE) as pool:
        lines = list(pool.map(lambda celex: save(celex, name), stage.all_acts()))
    print("\n".join(lines))
    return int(any("NOT saved" in line for line in lines))


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
